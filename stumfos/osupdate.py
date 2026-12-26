"""The controlled half: Fedora's packages and STUMF OS's own layer.

    Fedora's repositories -> build -> validation -> deployment -> rollback

The new system is built on this PC as a copy of the running one (btrfs: a second, and only the changes take room), with Fedora's
newest signed packages and the STUMF OS files that belong to the tested pair. The running system is never touched. The new one has to
pass every check in validate(), then it is started once as a trial (boot.py). STUMF keeps working the whole time."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from . import boot, labels, pkg
from .common import RUN, VAR, Stop, must, note, put, only_one, read_json, redact, run, settings, write_json, write_text

NEW = RUN / "new"
KEEP_ETC = ["passwd", "passwd-", "group", "group-", "shadow", "shadow-", "gshadow", "gshadow-", "subuid", "subgid", "hostname", "localtime", "adjtime", "machine-id", "vconsole.conf",
            "locale.conf", "NetworkManager/system-connections", "stumf-os", "cups/printers.conf", "cups/ppd", "sudoers.d", "bluetooth/main.conf", "fstab", "hosts", "resolv.conf",
            "firewalld", "X11/xorg.conf.d", "flatpak", "ssh", "yum.repos.d", "pki/rpm-gpg"]
MUST_HAVE = ["usr/bin/stumf-os", "usr/lib/stumf-os/deployment.json", "usr/lib/systemd/systemd", "usr/bin/labwc", "usr/bin/greetd", "usr/bin/NetworkManager", "usr/bin/tailscale",
             "usr/bin/python3", "usr/bin/dnf5", "usr/lib/stumf-os/qt/PySide6/QtWidgets.abi3.so", "etc/passwd", "etc/fstab", "usr/bin/btrfs", "usr/bin/sudo"]


def updates(refresh: bool = False) -> Dict[str, Any]:
    """What Fedora has that this system doesn't. Security updates are counted on their own: they don't wait for the weekly round."""
    a = ["dnf5", "-q", "--exclude=grubby"] + (["--refresh"] if refresh else [])
    r = run(*a, "check-upgrade", timeout=900)
    if r.returncode not in (0, 100):
        off = re.search(r"Could not resolve|Couldn't connect|Failed to connect|timed out|unreachable|Curl error \((6|7|28)\)", r.stderr)
        return {"error": "Fedora's servers didn't answer. It looks again by itself." if off else redact(r.stderr.strip()[-300:]) or "Fedora's servers didn't answer."}
    names = [ln.split() for ln in r.stdout.splitlines() if len(ln.split()) == 3 and "." in ln.split()[0]]
    s = run(*a, "advisory", "list", "--security", "--available", timeout=900)
    sec = {ln.split()[-3].rsplit("-", 2)[0] for ln in s.stdout.splitlines() if re.search(r"\b(Critical|Important)\b", ln) and len(ln.split()) >= 4}
    return {"packages": [{"name": n[0].rsplit(".", 1)[0], "version": n[1]} for n in names], "count": len(names), "security": sorted(sec)}


@contextmanager
def opened(root: Path) -> Iterator[Path]:
    """The new system mounted with what its programs expect to find, and let go of again whatever happens."""
    done = []
    try:
        NEW.mkdir(parents=True, exist_ok=True)
        must("mount", "--bind", root, NEW, why="The new system couldn't be opened")
        done.append(NEW)
        for t, src, opt in (("dev", "/dev", "rbind"), ("proc", "proc", "proc"), ("sys", "sysfs", "sysfs")):
            p = NEW / t
            if opt == "rbind":
                must("mount", "--rbind", "--make-rslave", src, p, why="The new system couldn't be opened")
            else:
                must("mount", "-t", opt, "-o", "ro" if t == "sys" else "defaults", src, p, why="The new system couldn't be opened")
            done.append(p)
        must("mount", "-t", "tmpfs", "-o", "mode=755", "tmpfs", NEW / "run", why="The new system couldn't be opened")
        done.append(NEW / "run")
        (NEW / "run/systemd/resolve").mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy("/etc/resolv.conf", NEW / "run/systemd/resolve/stub-resolv.conf")
        except OSError:                              # installed from the stick, that Fedora isn't running, so its resolver's file isn't there; nothing here needs one
            write_text(NEW / "run/systemd/resolve/stub-resolv.conf", "nameserver 127.0.0.53\n")
        yield NEW
    finally:
        for p in reversed(done):
            run("umount", "-R", "-l", p)


def carry(new: Path, old: Path = Path("/")) -> None:
    """Accounts, passwords, Wi-Fi, printers, time zone and settings, as they are on the running system at this moment."""
    for x in KEEP_ETC:
        a, b = old / "etc" / x, new / "etc" / x
        if not os.path.lexists(a):
            continue
        put(a, b, "The settings couldn't be carried over", fresh=True)


def layer(new: Path, src: Path) -> str:
    """STUMF OS's own files from a checked-out copy of its repository, put in the same way the image build does it."""
    if not (src / "image/overlay").is_dir() or not (src / "stumfos/boot.py").is_file():
        raise Stop("The STUMF OS files aren't complete.")
    put(src / "image/overlay", new, "The STUMF OS files couldn't be put in", as_root=True)
    lib = new / "usr/lib/stumf-os"
    put(src / "stumfos", lib / "stumfos", "The STUMF OS files couldn't be put in", fresh=True, as_root=True)
    put(src / "installer", lib / "installer", "The STUMF OS files couldn't be put in", fresh=True, as_root=True)
    for p in [new / "usr/bin/stumf-os", *(lib / "shims").iterdir(), *(lib / "session").iterdir()]:
        os.chmod(p, 0o755)
    for p in (new / "etc/sudoers.d").iterdir():
        os.chmod(p, 0o440)
    for verb, f in (("enable", "enable.txt"), ("mask", "mask.txt")):
        units = [ln.split("#")[0].strip() for ln in (src / "image" / f).read_text().splitlines()]
        run("systemctl", f"--root={new}", verb, *[u for u in units if u])
    return (src / "VERSION").read_text().strip()


def own_fonts(root: Path) -> bool:
    """His home folder is shared with the old Fedora, and so was the list of fonts programs keep in it (~/.cache/fontconfig). Fedora has other
    fonts, and STUMF OS's font folders say 1970, which makes any list count as current: the desktop looked for Noto Serif, didn't find the
    file, said "no fonts are available" and ended, straight after the password (the Beelink, Dec 25). So STUMF OS keeps a list of its own.
    Fedora's own update of that file would undo it, so every new system gets it again."""
    f = root / "etc/fonts/fonts.conf"
    try:
        t = f.read_text()
    except OSError:
        return False
    n = re.sub(r'(<cachedir prefix="xdg">)fontconfig(</cachedir>)', r"\1stumf-os/fontconfig\2", t)
    n = re.sub(r"\n[^\n]*<cachedir>~/\.fontconfig</cachedir>[^\n]*", "", n)
    if n != t:
        write_text(f, n)
    return "stumf-os/fontconfig<" in n


BOX, WHOLE = "usr/share/stumf-os/box.cil", "usr/lib/dracut/modules.d/95stumf-os/whole.sh"


def wanted(src: Path) -> List[str]:
    return [ln.split("#")[0].strip() for ln in (src / "image/packages.txt").read_text().splitlines() if ln.split("#")[0].strip()]


def looks_first(new: Path, kernel: str) -> bool:
    """Do these startup files look whether the system can start before they go on into it (whole.sh)?"""
    return not (new / WHOLE).is_file() or "99-whole.sh" in run("chroot", new, "lsinitrd", f"/usr/lib/modules/{kernel}/initramfs.img", timeout=300).stdout


def first_files(new: Path) -> None:
    """An initramfs for every kernel that doesn't have one, then only the newest kernel stays in this system."""
    mods = sorted((p for p in (new / "usr/lib/modules").iterdir() if (p / "vmlinuz").is_file()), key=lambda p: [int(x) for x in re.findall(r"\d+", p.name)])
    for p in mods[-1:]:
        f = p / "initramfs.img"
        if not f.is_file() or f.stat().st_size < 1_000_000 or not looks_first(new, p.name):
            must("chroot", new, "dracut", "--force", "--no-hostonly", "--zstd", "--kver", p.name, "--add", "btrfs dmsquash-live",
                 "--omit", "plymouth nfs iscsi multipath lvm mdraid crypt dm-raid", f"/usr/lib/modules/{p.name}/initramfs.img", timeout=1800, why="The startup files couldn't be made")


def validate(new: Path, v3: Optional[Path] = None) -> List[str]:
    """Everything that can be known about a system without starting it on the bare PC. Returns the problems, [] when it's good."""
    bad: List[str] = []
    for f in MUST_HAVE:
        if not os.path.lexists(new / f):
            bad.append(f"/{f} is missing")
    ks = [p for p in (new / "usr/lib/modules").glob("*") if (p / "vmlinuz").is_file()]
    if not any((p / "initramfs.img").is_file() and (p / "initramfs.img").stat().st_size > 5_000_000 for p in ks):
        bad.append("there's no kernel with its startup files")
    for p in ks:
        if (p / "initramfs.img").is_file() and not looks_first(new, p.name):
            bad.append("its startup files can't tell a broken system")
    if (new / "etc/shadow").exists() and (new / "etc/shadow").stat().st_mode & 0o077:
        bad.append("the password file is readable by others")
    if (new / "etc/fonts/fonts.conf").is_file() and re.search(r'<cachedir prefix="xdg">fontconfig<', (new / "etc/fonts/fonts.conf").read_text()):
        bad.append("its list of fonts would be shared with the old Fedora")
    if (new / "etc/selinux/config").is_file() and not re.search(r"^SELINUX=enforcing", (new / "etc/selinux/config").read_text(), re.M):
        bad.append("Fedora's protection (SELinux) isn't switched on")
    c = ["chroot", str(new)]
    if (new / BOX).is_file() and not re.search(r"^400\s+box\s", run(*c, "semodule", "-lfull", timeout=120).stdout, re.M):
        bad.append("the rule for STUMF's box isn't in")
    for what, cmd in (("Python", ["python3", "-I", "-c", "import sys;sys.path.insert(0,'/usr/lib/stumf-os');import stumfos.cli,stumfos.daemon,stumfos.health"]),
                      ("the screen toolkit", ["env", "PYTHONPATH=/usr/lib/stumf-os/qt", "QT_QPA_PLATFORM=offscreen", "python3", "-c", "from PySide6.QtWidgets import QApplication;QApplication([])"]),
                      ("the window manager", ["labwc", "--version"]), ("the package list", ["rpm", "-q", "systemd", "kernel-core", "labwc", "greetd", "tailscale"]),
                      ("the sudo rules", ["visudo", "-c", "-q"]), ("the network service", ["NetworkManager", "--print-config"])):
        r = run(*c, *cmd, timeout=180)
        if r.returncode:
            bad.append(f"{what} doesn't work ({redact((r.stderr or r.stdout).strip()[-160:])})")
    r = run(*c, "systemd-analyze", "verify", "--recursive-errors=no", "stumf-osd.service", "stumf-os-check.service", "greetd.service", timeout=180)
    if r.returncode and re.search(r"(Failed to|Unit \S+ not found|bad unit)", r.stderr):
        bad.append("a service file is broken: " + r.stderr.strip()[-200:])
    if v3:
        r = run("/usr/bin/stumf-os", "v3", "try-with", str(new), timeout=1500)
        if r.returncode:
            bad.append("STUMF V3 doesn't run on it: " + redact((r.stdout + r.stderr).strip()[-300:]))
    return bad


def container_start(new: Path) -> str:
    """Start the new system in a container, with no network and nothing of the owner's in it. '' when its services come up."""
    if not shutil.which("systemd-nspawn"):
        return ""
    r = run("systemd-nspawn", "--quiet", "--directory", new, "--volatile=overlay", "--private-network", "--register=no", "--as-pid2", "/usr/bin/true", timeout=120)
    if r.returncode:
        return "It can't run in a container: " + redact(r.stderr.strip()[-200:])
    return ""


def build(src: Optional[Path] = None, os_commit: str = "", why: str = "", packages: bool = True, v3: Optional[Path] = None) -> str:
    """Make the next system and set it up as the trial for the next start. Raises Stop with everything put back when anything fails."""
    old = boot.running()
    if not old:
        raise Stop("Only a running STUMF OS can update itself.")
    with only_one("system"), boot.disk() as d:
        if d.env().get("stumf_try"):
            raise Stop("A new version is already waiting for the next start.")
        if boot.free_space(d.top) < 6 << 30:
            raise Stop(f"The update needs 6 GB of free space, and {boot.free_space(d.top) / 1e9:.1f} GB is free.")
        st = run("btrfs", "device", "stats", "-c", d.top)
        fed = read_json("/usr/lib/stumf-os/deployment.json", {}).get("fedora", old[1:3])
        v = boot.new_version(fed)
        t0 = time.time()
        note("os", f"Building STUMF OS {v} beside the running one.", None, why)
        try:
            root = d.clone(old, v)
            changed = 0
            with opened(root) as new:
                if packages:
                    before = set(run("chroot", new, "rpm", "-qa").stdout.splitlines())
                    base = ["dnf5", f"--installroot={new}", f"--releasever={fed}", "-y", "--setopt=install_weak_deps=False", "--exclude=grubby"]
                    must(*base, "upgrade", "--refresh", timeout=5400, why="Fedora's updates couldn't be installed")
                    if src:
                        must(*base, "install", *wanted(src), *pkg.extras()["add"], timeout=5400, why="The packages STUMF OS needs couldn't be installed")
                    after = set(run("chroot", new, "rpm", "-qa").stdout.splitlines())
                    changed = len(after - before)
                    unsigned = [ln for ln in run("chroot", new, "rpm", "-qa", "--qf", "%{NAME} %{SIGPGP:pgpsig}%{RSAHEADER:pgpsig}\\n").stdout.splitlines()
                                if ln.endswith("(none)(none)") and not ln.startswith("gpg-pubkey")]
                    if unsigned:
                        raise Stop("A package without a signature got in: " + unsigned[0].split()[0])
                ver = layer(new, src) if src else read_json("/usr/lib/stumf-os/deployment.json", {}).get("stumf_os", "")
                own_fonts(new)
                if (new / BOX).is_file():                    # the box for admin jobs needs its two lines in every new system (docs/SECURITY.md)
                    must("chroot", new, "semodule", "-n", "-X", "400", "-i", f"/{BOX}", timeout=600, why="The rule for STUMF's box couldn't be put in")
                first_files(new)
                kv = max((p.name for p in (new / "usr/lib/modules").iterdir() if (p / "initramfs.img").is_file()), key=lambda n: [int(x) for x in re.findall(r"\d+", n)])
                write_json(new / "usr/lib/stumf-os/deployment.json", {"version": v, "stumf_os": ver, "commit": os_commit or read_json("/usr/lib/stumf-os/deployment.json", {}).get("commit", ""),
                                                                       "fedora": fed, "kernel": kv, "built": int(time.time()), "from": old, "changed_packages": changed})
                carry(new)
                labels.label(new, "/", skip=("/proc", "/sys", "/dev", "/run"))
                bad = validate(new, v3)
                if bad:
                    raise Stop("The new system didn't pass its checks: " + "; ".join(bad[:4]))
            c = container_start(root)
            if c:
                raise Stop(c)
            # what new packages expect in /var, without touching anything that is there
            put(root / "var", d.base / "var", "The new system's folders couldn't be added", only_new=True)
            os.sync()
            if run("btrfs", "device", "stats", "-c", d.top).stdout != st.stdout:
                raise Stop("The drive reported damage while the update was written, so it isn't used.")
            d.try_next(v)
            d.mark(v, stumf_os=ver, kernel=kv, changed=changed, fedora=fed)
            d.prune(settings()["keep_systems"])
        except (Stop, OSError, ValueError) as e:
            run("umount", "-R", "-l", NEW)
            try:
                if d.path(v).exists():
                    d.remove(v)
            except Stop:
                pass
            note("os", f"The system update to {v} was stopped. Nothing changed.", False, str(e))
            raise Stop(str(e)) from None
        note("os", f"STUMF OS {v} is ready. It's used from the next start.", True, f"{changed} packages changed, kernel {kv}, {int(time.time() - t0)} s")
    return v


def comes_back(env: Dict[str, str], restarting: bool) -> bool:
    """Is a restart to come back here by itself? Yes, unless he chose the old Fedora for it, or there is no version yet that worked."""
    return restarting and not env.get("stumf_next") and env.get("stumf_default") != "1" and bool(env.get("stumf_good"))


def finish() -> int:
    """At shutdown: whatever the owner changed since the new system was built (a password, a Wi-Fi network) goes with it. And a restart out of
    STUMF OS comes back into STUMF OS (2026-12-25: he restarted because an update asked for it, and stood in the old Fedora). Switching the PC
    on later still starts what the Update Center says."""
    try:
        with boot.disk() as d:
            env = d.env()
            if comes_back(env, "reboot.target" in run("systemctl", "list-jobs", "--no-legend", timeout=10).stdout):
                d.set_env(next="stumf")
            v = env.get("stumf_try")
            if v and v != boot.running() and d.path(v).exists():
                carry(d.path(v))
    except Stop as e:
        print(e)
    return 0


def last_look() -> Dict[str, Any]:
    return read_json(VAR / "os-updates.json", {}) or {}


def look(refresh: bool = True) -> Dict[str, Any]:
    d = {"t": int(time.time()), **updates(refresh)}
    write_json(VAR / "os-updates.json", d)
    return d


if __name__ == "__main__":
    print(json.dumps(updates(), indent=1))
