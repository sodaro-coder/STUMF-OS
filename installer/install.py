#!/usr/bin/env python3
"""Puts STUMF OS beside the Fedora this PC runs now. Run by deploy/stumf_os.py in STUMF V3, or by hand:

    sudo python3 -I install.py --image rootfs.img [--user NAME] [--yes]        install
    sudo python3 -I install.py --remove                                        take STUMF OS off again, leaving Fedora and the home folder

What it does to the drive: one new folder `stumfos` at the top of the btrfs file system Fedora is on, and in /boot/grub2 the files
stumf-os.cfg and stumf-os.env plus one line in custom.cfg. Nothing is formatted, resized, moved or overwritten, and Fedora stays what the
PC starts unless STUMF OS is picked. The menu line is the very last step: stop it anywhere before that, even by pulling the plug, and the
PC starts exactly as before; running it again cleans up and goes on.

Accounts, Wi-Fi and Tailscale's name are taken from this Fedora and stay on this PC. Nothing here prints or sends a password or a key."""
from __future__ import annotations

import argparse
import grp
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stumfos import boot  # noqa: E402
from stumfos.common import Stop, cannot_read, drop, must, read_json, run, write_json, write_text  # noqa: E402

NEED = 9 << 30                # room: the system (about 4 GB unpacked), one more for the first update, and air
GROUPS = ("wheel", "video", "audio", "input", "render", "stumf-owner", "gamemode", "dialout", "lp")
ETC_COPY = ("hostname", "localtime", "vconsole.conf", "locale.conf", "machine-id", "NetworkManager/system-connections", "cups/printers.conf", "cups/ppd", "firewalld/zones", "hosts")
VAR_COPY = ("lib/bluetooth", "lib/cups", "lib/flatpak")


def say(t: str) -> None:
    print(t, flush=True)
    try:
        with open("/var/log/stumf-os-install.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')} {t}\n")
    except OSError:
        pass


def mount_of(p: str) -> Dict[str, str]:
    """Where a path lives: {"source","fstype","uuid","fsroot","target","options"}."""
    r = run("findmnt", "-J", "-T", p, "-o", "SOURCE,FSTYPE,UUID,FSROOT,TARGET,OPTIONS")
    try:
        return {k: v or "" for k, v in json.loads(r.stdout)["filesystems"][0].items()}
    except (ValueError, KeyError, IndexError):
        raise Stop(f"Can't tell which drive {p} is on.") from None


def layout() -> Dict[str, Any]:
    """This Fedora's drive as it is. Everything the plan needs, checked, before anything is written."""
    if os.path.exists("/run/ostree-booted"):
        raise Stop("This is an image-based Fedora (Silverblue or similar). STUMF OS installs beside a normal Fedora only.")
    if boot.running():
        raise Stop("This is STUMF OS already. It keeps itself up to date.")
    root, home, bt, var = mount_of("/"), mount_of("/home"), mount_of("/boot"), mount_of("/var")
    if root["fstype"] != "btrfs" or home["fstype"] != "btrfs" or root["uuid"] != home["uuid"]:
        raise Stop(f"Fedora is on {root['fstype']} here. STUMF OS shares the drive without changing its parts only when Fedora and the home folder are on one btrfs file system.")
    if not os.path.isdir("/sys/firmware/efi"):
        raise Stop("This PC starts in the old BIOS way. STUMF OS needs UEFI.")
    if bt["fstype"] != "ext4" or bt["target"] != "/boot":
        raise Stop("Fedora's startup files aren't on their own ext4 part, so the startup menu couldn't count a new version's tries. Nothing was changed.")
    g = Path("/boot/grub2")
    try:
        cfg = (g / "grub.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise Stop("Fedora's startup menu isn't where it's expected (/boot/grub2/grub.cfg).") from None
    if "custom.cfg" not in cfg:
        raise Stop("This Fedora's startup menu doesn't read custom.cfg, so STUMF OS can't be added without changing Fedora's own menu.")
    if "[" in home["fsroot"] or home["fsroot"] == "/":
        raise Stop("The home folder isn't on its own btrfs part.")
    return {"btrfs_uuid": root["uuid"], "boot_uuid": bt["uuid"], "grub_dir": "grub2", "boot_path": "", "root_subvol": root["fsroot"].strip("/"), "home_subvol": home["fsroot"].strip("/"),
            "home_target": home["target"], "var_subvol": var["fsroot"].strip("/"), "var_target": var["target"], "device": root["source"].split("[")[0]}


def drive_report(dev: str) -> Tuple[int, str]:
    """(corruption errors counted so far, a warning or ''). A drive with old errors is fine; one that adds errors while we write isn't."""
    r = run("btrfs", "device", "stats", "/")
    n = sum(int(x) for x in re.findall(r"corruption_errs\s+(\d+)", r.stdout))
    disk = run("lsblk", "-dnpo", "PKNAME", dev).stdout.strip() or dev
    h = run("smartctl", "-H", disk) if shutil.which("smartctl") else None
    bad = h is not None and re.search(r"result: FAILED|FAILING_NOW", h.stdout)
    return n, "The drive's own health test says it's failing. Copy what matters to another place first." if bad else ""


def account(name: str) -> pwd.struct_passwd:
    if not name:
        name = os.environ.get("SUDO_USER") or ""
    try:
        u = pwd.getpwnam(name)
    except KeyError:
        raise Stop("Which account is yours? Add --user NAME.") from None
    if not 1000 <= u.pw_uid < 60000 or u.pw_shell.endswith(("nologin", "false")):
        raise Stop(f"{name} is a system account. Add --user with yours.")
    return u


def _line(f: Path, name: str) -> str:
    return next((ln for ln in f.read_text().splitlines() if ln.split(":")[0] == name), "")


def put_account(new: Path, u: pwd.struct_passwd, etc: Path = Path("/etc")) -> None:
    """The owner's account as it is here: same number, same password (its hash is copied from file to file, never shown), same groups by name."""
    shell = u.pw_shell if (new / u.pw_shell.lstrip("/")).exists() else "/bin/bash"
    sh = _line(etc / "shadow", u.pw_name)
    if not sh or sh.split(":")[1] in ("", "!", "!!", "*"):
        raise Stop("Your account has no password on this Fedora, so nobody could log in to STUMF OS. Set one first with: passwd")
    write_account(new, u.pw_name, u.pw_uid, u.pw_gid, grp.getgrgid(u.pw_gid).gr_name, u.pw_gecos, u.pw_dir, shell, sh)
    for f in ("subuid", "subgid"):
        ln = _line(etc / f, u.pw_name) if (etc / f).exists() else ""
        if ln:
            write_text(new / "etc" / f, ln + "\n")


def write_account(new: Path, name: str, uid: int, gid: int, gname: str, gecos: str, home: str, shell: str, shadow: str) -> None:
    """One person's account in the new system's own files. root stays locked: the owner uses his own password for everything."""
    e = new / "etc"
    for f, line in (("passwd", f"{name}:x:{uid}:{gid}:{gecos}:{home}:{shell}"), ("group", f"{gname}:x:{gid}:"), ("gshadow", f"{gname}:!::"), ("shadow", shadow)):
        t = (e / f).read_text() if (e / f).exists() else ""
        key, num = line.split(":")[0], line.split(":")[2] if f in ("passwd", "group") else ""
        keep = [ln for ln in t.splitlines() if ln.split(":")[0] != key and not (num and ln.split(":")[2] == num)]
        write_text(e / f, "\n".join(keep + [line]) + "\n", 0o644 if f in ("passwd", "group") else 0o000)
    G = (e / "group").read_text().splitlines()
    mine = set(GROUPS) & {x.split(":")[0] for x in G}
    out = []
    for ln in G:
        p = ln.split(":")
        if p[0] in mine and name not in p[3].split(","):
            p[3] = ",".join([x for x in p[3].split(",") if x] + [name])
        out.append(":".join(p))
    write_text(e / "group", "\n".join(out) + "\n")
    write_text(e / "shadow", "\n".join(re.sub(r"^root:[^:]*:", "root:!:", x) for x in (e / "shadow").read_text().splitlines()) + "\n", 0o000)


def copy_same(src: Path, dst: Path) -> None:
    if not os.path.lexists(src):
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    folder = src.is_dir() and not src.is_symlink()
    must("cp", "-a", "--remove-destination", *([f"{src}/.", dst] if folder and dst.is_dir() else [src, dst]), timeout=3600, why=f"{src} couldn't be copied")


def old_name(etc: Path = Path("/etc")) -> str:
    """What the old Fedora called this PC. A Fedora nobody named has no name saved and answers to the one its maker gave it ("fedora"), and that's
    what Tailscale calls it too: with another name here, the address his phone saved would be gone (the Beelink, Dec 25)."""
    def text(f: Path) -> str:
        try:
            return f.read_text(errors="replace")
        except OSError:
            return ""
    t = next((x.strip() for x in text(etc / "hostname").splitlines() if x.strip() and not x.startswith("#")), "")
    m = re.search(r"^DEFAULT_HOSTNAME=[\"']?([A-Za-z0-9.-]+)", text(etc / "os-release"), re.M)
    return t or (m.group(1) if m else "fedora")


def fstab(i: Dict[str, Any], efi: Dict[str, str]) -> str:
    u = i["btrfs_uuid"]
    L = [f"UUID={u} / btrfs rw,noatime,compress=zstd:1 0 0",                       # which version is / comes from the startup menu
         f"UUID={u} /var btrfs subvol=stumfos/var,noatime,compress=zstd:1 0 0", f"UUID={u} {i['home_target']} btrfs subvol={i['home_subvol']},noatime,compress=zstd:1 0 0"]
    if i.get("tailscale"):
        # one Tailscale name for both systems on this PC (only one runs at a time), so the phone keeps the same address whichever is started
        L.append(f"UUID={u} /var/lib/tailscale btrfs subvol={i['var_subvol']},X-mount.subdir={i['tailscale']},noatime,x-systemd.requires-mounts-for=/var 0 0")
    return "# STUMF OS. /boot belongs to Fedora and is opened only while the startup menu is changed.\n" + "\n".join(L) + "\n"


class Install:
    v3_at = ""                    # where STUMF's code lies right now, when that isn't where it will be (stumfos/whole.py)

    def __init__(self, image: Path, user: str, v3_dir: str = "", later: bool = False, anyway: bool = False, carried: bool = False):
        self.anyway, self.carried, self.carry = anyway, carried, None                 # carried: the USB stick made and showed the list of what comes along
        self.image, self.u, self.v3, self.later = Path(image), account(user), v3_dir, later      # later: from the USB stick, where STUMF himself is brought up to date in the first start
        self.i = layout()
        self.tmp = Path(tempfile.mkdtemp(prefix="stumf-os-", dir="/run"))
        self.mounts: List[Path] = []
        self.version = ""

    def mount(self, *a: Any, where: str) -> Path:
        p = self.tmp / where
        p.mkdir(exist_ok=True)
        must("mount", *a, p, why="The drive couldn't be opened")
        self.mounts.append(p)
        return p

    def close(self) -> None:
        os.sync()
        for p in reversed(self.mounts):
            run("umount", "-R", "-l", p)
        shutil.rmtree(self.tmp, ignore_errors=True) if not any(os.path.ismount(p) for p in self.mounts) else None

    def look(self) -> None:
        if not self.image.is_file():
            raise Stop("The STUMF OS image isn't there.")
        free = shutil.disk_usage("/").free
        if free < NEED:
            raise Stop(f"STUMF OS needs {NEED >> 30} GB of free space and {free / 1e9:.0f} GB is free. Nothing was changed.")
        self.errors, warn = drive_report(self.i["device"])
        if warn:
            raise Stop(warn + " Nothing was changed.")
        self.src = self.mount("-o", "ro,loop", self.image, where="image")
        self.dep = read_json(self.src / "usr/lib/stumf-os/deployment.json") or {}
        if not self.dep.get("version"):
            raise Stop("That image isn't a STUMF OS.")
        self.version = self.dep["version"]
        top = self.mount("-o", "subvolid=5", f"UUID={self.i['btrfs_uuid']}", where="top")
        self.d = boot.Disk(top, Path("/boot/grub2"), self.i["btrfs_uuid"])
        e = self.d.env()
        if e.get("stumf_good"):
            raise Stop(f"STUMF OS {e['stumf_good']} is installed already. It updates itself. To start over, remove it first (--remove).")

    def list_carried(self) -> None:
        """Every key and everything else of STUMF, read and written down before anything is changed."""
        from stumfos import carry
        home = Path(self.u.pw_dir)
        if self.carried or not (home / ".stumf").is_dir():
            return
        app = self.v3 or v3_folder(home)
        self.carry = carry.before(home, Path(app) if app else None, pythons=[["chroot", str(self.src), "/usr/bin/python3"]], say=say, anyway=self.anyway, ask=input if sys.stdin.isatty() else None)

    def clean(self) -> None:
        """What an earlier, interrupted run left behind. Only our own folder, and only when no STUMF OS ever worked from it."""
        for v in self.d.systems():
            drop(self.d.path(v), "An earlier try couldn't be cleaned up")
        if (self.d.base / "var").exists():
            drop(self.d.base / "var", "An earlier try couldn't be cleaned up")
        (self.d.base / "state.json").unlink(missing_ok=True)

    def copy(self) -> Path:
        b = self.d.base
        b.mkdir(mode=0o755, exist_ok=True)
        (b / "sys").mkdir(exist_ok=True)
        self.clean()
        new = self.d.path(self.version)
        must("btrfs", "subvolume", "create", new, why="The new system's place couldn't be made")
        run("btrfs", "property", "set", new, "compression", "zstd")
        must("cp", "-a", "--reflink=auto", f"{self.src}/.", new, timeout=3600, why="The system couldn't be copied")
        must("btrfs", "subvolume", "create", b / "var", why="The new system's place couldn't be made")
        must("cp", "-a", f"{new}/var/.", b / "var", why="The system couldn't be copied")
        return new

    def settle(self, new: Path) -> None:
        """This PC's owner, name, network and Tailscale, put into the new system."""
        i, u, var = self.i, self.u, self.d.base / "var"
        put_account(new, u)
        for x in ETC_COPY:
            copy_same(Path("/etc") / x, new / "etc" / x)
        write_text(new / "etc/hostname", old_name() + "\n")
        for x in VAR_COPY:
            copy_same(Path("/var") / x, var / x)
        ts = Path("/var/lib/tailscale")
        if (ts / "tailscaled.state").exists():
            i["tailscale"] = str(ts.relative_to(i["var_target"]))
            (var / "lib/tailscale").mkdir(parents=True, exist_ok=True)
            os.chmod(var / "lib/tailscale", 0o700)
            copy_same(Path("/etc/default/tailscaled"), new / "etc/default/tailscaled")
        write_text(new / "etc/fstab", fstab(i, {}))
        (var / "lib/systemd/linger").mkdir(parents=True, exist_ok=True)
        (var / "lib/systemd/linger" / u.pw_name).touch()          # STUMF starts with the PC, before anybody logs in
        home = Path(u.pw_dir)
        v3 = self.v3 or v3_folder(home)
        i.update(user=u.pw_name, uid=u.pw_uid, home_path=u.pw_dir, v3=bool(v3) and not self.later, **({"v3_later": True} if self.later and v3 else {}), v3_dir=v3, corruption_seen=self.errors, installed=int(time.time()), installed_version=self.version)
        if self.carry:
            from stumfos import carry
            (var / "lib/stumf-os").mkdir(parents=True, exist_ok=True)
            write_json(var / "lib/stumf-os" / carry.RECORD, self.carry, 0o600)
        write_json(new / "etc/stumf-os/install.json", {k: v for k, v in i.items() if k != "device"})
        for d in ("dev", "proc", "sys", "run", "home", "tmp", "boot"):
            (new / d).mkdir(exist_ok=True)

    def outside(self, new: Path) -> None:
        """What STUMF uses outside the home folder (a voice in /opt, for one). Nothing is taken away from the old Fedora."""
        from stumfos import keep
        home = Path(self.u.pw_dir)
        L = keep.Keep(home, self.u.pw_dir, say=lambda t: say("3/5 " + t)).away()
        bad = keep.bring_away(L, Path("/"), home, self.u.pw_dir, new, self.u.pw_uid)
        if L:
            say(f"{len(L) - len(bad)} of STUMF's files outside the home folder come along.")
        if bad:
            raise Stop(f"{bad[0]}, which STUMF uses, couldn't be copied. The PC starts as before.")

    def check(self, new: Path) -> None:
        """The new system's own checks, run with its own programs, and STUMF himself on it, before the PC can start it."""
        from stumfos import labels, osupdate
        osupdate.NEW = self.tmp / "new"
        with osupdate.opened(new) as n:
            labels.label(n, "/", skip=("/proc", "/sys", "/dev", "/run", "/home"))
            must("mount", "--bind", self.d.base / "var", n / "var", why="The new system couldn't be opened")
            try:
                labels.label(n, "/var", timeout=900)
                osupdate.own_fonts(n)
                bad = osupdate.validate(n)
                bad += self.try_v3(n)
            finally:
                run("umount", n / "var")
            lost = cannot_read(self.d.path(self.version)) if not bad else []
        if bad:
            raise Stop("The new system didn't pass its checks: " + "; ".join(bad[:4]))
        if lost:
            raise Stop(f"The drive can't give back {len(lost)} files of the new system it just wrote, so it isn't used: " + ", ".join(lost[:4]))

    def try_v3(self, n: Path, patience: int = 900) -> List[str]:
        """His own start test and his desktop's, inside the new system, with an empty data folder and no network."""
        app = self.v3_at or self.i.get("v3_dir")
        if not app or self.later or not (Path(app) / "stumf.py").is_file():
            return []
        at = n / "run/v3"
        at.mkdir(parents=True)
        must("mount", "--bind", "-o", "ro", app, at, why="STUMF couldn't be tried in the new system")
        bad = []
        try:
            c = ["unshare", "--net", "chroot", f"--userspec={self.u.pw_uid}:{self.u.pw_gid}", n, "env", "-i", "PATH=/usr/bin:/bin", "HOME=/tmp/stumf-try", "STUMF_HOME=/tmp/stumf-try/d", "LANG=C.UTF-8",
                 "STUMF_NO_OSS=1", "STUMF_NO_SUDO=1", "STUMF_NO_UPDATE=1", "STUMF_TRIAL=1", "PYTHONDONTWRITEBYTECODE=1", "PYTHONPATH=/usr/lib/stumf-os/qt", "QT_QPA_PLATFORM=offscreen"]
            run("chroot", n, "install", "-d", "-o", str(self.u.pw_uid), "/tmp/stumf-try")
            r = run(*c, "bash", "-c", "cd /run/v3 && exec python3 stumf.py --selftest", timeout=patience)
            if r.returncode or "SELFTEST OK" not in r.stdout + r.stderr:
                bad.append("STUMF V3 doesn't start on it: " + (r.stdout + r.stderr).strip()[-300:])
            if (Path(app) / "native").is_dir():
                r = run(*c, "bash", "-c", "cd /run/v3 && exec python3 -m native --check", timeout=300)
                if r.returncode:
                    bad.append("STUMF's desktop doesn't start on it: " + (r.stdout + r.stderr).strip()[-300:])
        finally:
            run("umount", at)
            shutil.rmtree(n / "tmp/stumf-try", ignore_errors=True)
        return bad

    def menu(self) -> None:
        """The last step, and the only one that Fedora's startup menu can see."""
        v, bk = self.version, Path("/boot/grub2/custom.cfg")
        if bk.exists() and not Path(str(bk) + ".before-stumf-os").exists():
            shutil.copy2(bk, str(bk) + ".before-stumf-os")
        write_text(Path("/boot/grub2/stumf-os.env"), "")            # a clean slate, also after a failed earlier try
        self.d.mark(v, stumf_os=self.dep.get("stumf_os", ""), kernel=self.dep.get("kernel", ""), fedora=self.dep.get("fedora", ""), how="install")
        self.d.try_next(v)
        self.d.add_line()
        if shutil.which("grub2-script-check"):
            for f in ("stumf-os.cfg", "custom.cfg"):
                r = run("grub2-script-check", f"/boot/grub2/{f}")
                if r.returncode:
                    unmenu(Path("/boot/grub2"))
                    raise Stop("The startup menu's new lines didn't pass Fedora's own check, so they were taken out again.")
        run("restorecon", "-F", "/boot/grub2/stumf-os.cfg", "/boot/grub2/stumf-os.env", "/boot/grub2/custom.cfg")
        os.sync()

    def go(self) -> None:
        try:
            say("1/5 Looking at this PC's drive and startup menu.")
            self.look()
            self.list_carried()
            say(f"2/5 Copying STUMF OS {self.version} into its own folder. Nothing of Fedora changes.")
            new = self.copy()
            say("3/5 Taking your account, Wi-Fi, printers and Tailscale along.")
            self.settle(new)
            self.outside(new)
            say("4/5 Testing the new system and STUMF on it.")
            self.check(new)
            say("5/5 Adding it to the startup menu.")
            self.menu()
        finally:
            self.close()


def v3_folder(home: Path) -> str:
    try:
        m = re.search(r"^WorkingDirectory=(.+)$", (home / ".config/systemd/user/stumf.service").read_text(), re.M)
        p = Path(m.group(1).strip().replace("%h", str(home))) if m else home / "stumf/STUMF.v2"
    except OSError:
        p = home / "stumf/STUMF.v2"
    return str(p) if (p / "stumf.py").is_file() else ""


def unmenu(g: Path) -> None:
    f = g / "custom.cfg"
    if f.exists():
        t = boot.custom_without(f.read_text(encoding="utf-8", errors="replace"))
        write_text(f, t) if t else f.unlink()
    for x in ("stumf-os.cfg", "stumf-os.env", "custom.cfg.before-stumf-os"):
        (g / x).unlink(missing_ok=True)
    os.sync()


def remove() -> None:
    """Off the startup menu first, then the folder. The home folder, STUMF and Fedora are not touched."""
    i = layout()
    unmenu(Path("/boot/grub2"))
    with tempfile.TemporaryDirectory(prefix="stumf-os-", dir="/run") as t:
        must("mount", "-o", "subvolid=5", f"UUID={i['btrfs_uuid']}", t, why="The drive couldn't be opened")
        try:
            b = Path(t) / "stumfos"
            subs = [x for d in ("sys", "home-undo") if (b / d).is_dir() for x in sorted((b / d).iterdir())] + ([b / "var"] if (b / "var").exists() else [])
            for x in subs:
                if x.is_symlink() or not x.is_dir():
                    continue
                drop(x, f"{x.name} couldn't be removed")
            if b.is_dir():
                shutil.rmtree(b)
        finally:
            os.sync()
            run("umount", t)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Put STUMF OS beside this Fedora, or take it off.")
    ap.add_argument("--image")
    ap.add_argument("--user", default="")
    ap.add_argument("--v3-dir", default="")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--later", action="store_true", help="STUMF himself is brought up to date in STUMF OS's first start")
    ap.add_argument("--anyway", action="store_true", help="go on although something of STUMF can't be read (it stays where it is)")
    ap.add_argument("--carried", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--look", action="store_true", help="only say whether this PC fits")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    if os.geteuid():
        print("Put sudo in front of it.")
        return 1
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        if a.look:
            i = layout()
            print(json.dumps({**i, "free_gb": shutil.disk_usage("/").free >> 30, "drive_errors": drive_report(i["device"])[0]}, indent=1))
            return 0
        if a.remove:
            if not a.yes and input("Take STUMF OS off this PC? Fedora, your files and STUMF stay. Type yes: ").strip().lower() != "yes":
                print("Nothing was changed.")
                return 1
            remove()
            say("STUMF OS is off this PC. Fedora, your files and STUMF are as they were.")
            return 0
        if not a.image:
            ap.error("--image is needed")
        x = Install(Path(a.image), a.user, a.v3_dir, a.later, a.anyway, a.carried)
        x.go()
        if not a.carried:                     # started from the stick, that one says what comes next (Fedora may be about to go)
            say(f"\nDONE. STUMF OS {x.version} is installed beside Fedora.")
            say("Restart to try it. The first start is a test: if anything is wrong, the PC goes back to Fedora by itself.")
            say("After that, pick STUMF OS or Fedora on the startup menu.")
        return 0
    except (Stop, OSError, subprocess.SubprocessError, KeyboardInterrupt) as e:
        say("\nSTOPPED: " + ("You stopped it." if isinstance(e, KeyboardInterrupt) else str(e)))
        say("Fedora and STUMF are as they were. It's safe to run it again.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
