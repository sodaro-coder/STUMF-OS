"""STUMF OS on a PC that never had it, from the USB stick: a laptop with Windows on it, or an empty one.

Two choices. Alone: one drive is emptied and STUMF OS is the only system on it. Beside Windows: it takes room on the drive that belongs to nobody
(made in Windows itself first), touches none of Windows' parts, and the PC asks at every start which one to use.

The owner's real STUMF can never be lost this way. A PC on which he is found, or on which something can't be looked into, is refused as a whole
(onto.py is the way for that one). The stick, other USB drives and memory cards are never on the list. Nothing is written before the owner has
picked the drive, chosen a name and a password, and typed the word himself; then the drive is looked at once more, and only if it's still exactly
the one he saw is it opened for writing. The stick itself is checked, and the system on it opened, before that moment and not after."""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

from . import boot, device, labels, live, osupdate, space
from .common import INSTALL, RUN, Stop, must, note, read_json, run, write_json, write_text

for _p in (Path(__file__).resolve().parent.parent / "installer",):
    sys.path.append(str(_p))
import install as base  # noqa: E402

MB = 1 << 20
LEAST = 24 << 30                                 # the system twice (the one in use and the next one), and room for his things
ESP_MB, BOOT_MB = 512, 1024
ESP, LINUX = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
NAME = re.compile(r"^[a-z][a-z0-9_-]{0,30}$")
SHORTEST = 4
NEVER = re.compile(r"/dev/(zram|loop|sr|ram|fd|nbd|md|dm-|mapper/)|/dev/mmcblk\d+(boot\d|rpmb)")
LINUXES = {"btrfs": "ro,rescue=nologreplay,subvolid=5", "ext4": "ro,noload", "ext3": "ro,noload", "ext2": "ro", "xfs": "ro,norecovery", "f2fs": "ro,norecovery"}
MARK = "stumfos/whole.json"                      # at the top of the drive's btrfs part, from the first moment: this drive was made here


# ---- looking -----------------------------------------------------------------------------------------------------------------------------------------
def _lab() -> bool:
    return Path("/dev/disk/by-label/LABTEST").exists()


def _card(path: str) -> bool:
    """A memory card in the PC's slot. Soldered storage uses the same names, and says MMC."""
    try:
        return Path(f"/sys/block/{Path(path).name}/device/type").read_text().strip() == "SD"
    except OSError:
        return False


def drives() -> List[Dict[str, Any]]:
    """The PC's own drives that are big enough, never the stick, another USB drive or a card."""
    return [d for d in space.blocks() if d.get("type") == "disk" and not NEVER.match(d["path"]) and not live.is_stick(d) and d.get("tran") != "usb" and not d.get("rm")
            and (not _card(d["path"]) or _lab()) and int(d.get("size") or 0) >= LEAST]


def _his(at: Path) -> bool:
    """Is there a STUMF with a memory of his own somewhere on this part? Homes lie at the top, one down or two down."""
    for deep in ("*/.stumf", "*/*/.stumf", "*/*/*/.stumf"):
        try:
            if any(p.is_dir() or p.is_symlink() for p in at.glob(deep)):
                return True
        except OSError:
            continue
    return False


def _people(at: Path) -> List[Dict[str, Any]]:
    """How much the people of a Windows have in their own folders, so nothing is a surprise."""
    out = []
    for u in sorted((at / "Users").iterdir()) if (at / "Users").is_dir() else []:
        if u.name.lower() in ("public", "default", "default user", "all users") or not u.is_dir() or u.is_symlink():
            continue
        have = [u / n for n in ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos", "OneDrive") if (u / n).is_dir() and not (u / n).is_symlink()]
        r = run("du", "-scx", "--apparent-size", "-B1", *have, timeout=90) if have else None
        n = 0 if r is None else int(r.stdout.split()[-2]) if r.stdout.split()[-1:] == ["total"] else -1          # -1: there are files, and counting them took too long
        out.append({"name": u.name, "size": n})
    return out


def on_it(d: Dict[str, Any]) -> Dict[str, Any]:
    """What is on a drive, in the owner's words. Raises Stop when his STUMF is there, or when that can't be ruled out."""
    at = RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    names: List[str] = []
    people: List[Dict[str, Any]] = []
    again = locked = False
    for x in space._flat(d)[1:] or [d]:
        fs = x.get("fstype") or ""
        if fs in ("crypto_LUKS", "LVM2_member", "linux_raid_member", "zfs_member"):
            raise Stop("A part of this PC's drive is locked or put together from pieces, so it can't be seen whether your STUMF is on it. Nothing was changed.")
        if fs == "BitLocker":
            names.append("Windows, locked with BitLocker")
            locked = True
            continue
        opt = "ro" if fs == "ntfs" else LINUXES.get(fs)
        if not opt:
            continue
        if run("mount", "-t", "ntfs3" if fs == "ntfs" else fs, "-o", opt, x["path"], at).returncode:
            if fs != "ntfs":
                raise Stop("A Linux part of this PC's drive can't be read, so it can't be seen whether your STUMF is on it. Nothing was changed.")
            if int(x["size"]) > 8 << 30:
                names.append("Windows, or its files (it can't be opened from here)")
            continue
        try:
            made_here = (read_json(at / MARK, {}) or {}).get("whole") is True
            if made_here:
                again = True
                names.append("STUMF OS, with the files and settings you have on it")
                continue
            if (at / "stumfos/sys").is_dir() and any((at / "stumfos/sys").iterdir()):
                raise Stop("STUMF OS is on this PC already. It updates itself. If it doesn't start, use Repair.")
            if _his(at):
                raise Stop("Your STUMF is on this PC, and this way would erase him. Nothing was changed.")
            tops = [at] + [p for p in sorted(at.iterdir()) if p.is_dir() and not p.is_symlink()] if fs != "ntfs" else [at]
            for n in filter(None, map(space._os_name, tops)):
                if n not in names:
                    names.append(n)
            if fs == "ntfs":
                people += _people(at)
        finally:
            run("umount", at)
    return {"names": names, "people": people, "again": again, "locked": locked}


def gap(d: Dict[str, Any]) -> Tuple[int, int]:
    """(first sector, sectors) of the biggest stretch of a drive that belongs to no part, on whole megabytes. Only on a drive with a modern (GPT) list."""
    if run("lsblk", "-dno", "PTTYPE,LOG-SEC", d["path"]).stdout.split() != ["gpt", "512"]:          # the few drives that count in bigger steps are left alone
        return 0, 0
    end = int(d["size"]) // 512 - 2048
    took = sorted((int(x["start"]), int(x["start"]) + int(x["size"]) // 512) for x in d.get("children") or [] if x.get("start") is not None and x.get("type") == "part")
    best, at = (0, 0), 2048
    for a, b in [*took, (end, end)]:
        lo, hi = -(-at // 2048) * 2048, a // 2048 * 2048
        if hi - lo > best[1]:
            best = (lo, hi - lo)
        at = max(at, b)
    return best


def sign(d: Dict[str, Any]) -> List[Any]:
    """What makes this drive this drive, as he saw it."""
    return [d["path"], int(d["size"]), (d.get("model") or "").strip(), [[x.get("partuuid"), x.get("start"), x.get("size"), x.get("uuid")] for x in d.get("children") or []]]


def places() -> List[Dict[str, Any]]:
    """Where STUMF OS can go on this PC. Every drive is looked into first: one with his STUMF on it stops everything."""
    out: List[Dict[str, Any]] = []
    # every drive in the PC, also those too small or not offered: his STUMF may be on one of them
    seen = {d["path"]: on_it(d) for d in space.blocks() if d.get("type") == "disk" and not NEVER.match(d["path"]) and not live.is_stick(d)}
    for d in drives():
        s = seen[d["path"]]
        me = {"drive": d["path"], "model": (d.get("model") or "").strip() or ("Built-in storage" if "mmcblk" in d["path"] else "Drive"), "size": int(d["size"]), "sign": sign(d), "holds": s["names"], "people": s["people"], "again": s["again"], "locked": s["locked"]}
        out.append({**me, "way": "alone"})
        lo, n = gap(d)
        if d.get("children") and not s["again"] and n * 512 >= LEAST:
            out.append({**me, "way": "beside", "start": lo, "room": n * 512})
    return out


def battery() -> str:
    for b in Path("/sys/class/power_supply").glob("BAT*"):
        try:
            if (b / "status").read_text().strip() == "Discharging" and int((b / "capacity").read_text()) < 40:
                return f"The battery is at {(b / 'capacity').read_text().strip()}%. Plug the charger in first, then start this again."
        except (OSError, ValueError):
            continue
    return ""


# ---- the drive -----------------------------------------------------------------------------------------------------------------------------------------
def _parts(drive: str) -> List[Dict[str, Any]]:
    run("udevadm", "settle", "-t", "20")
    d = next((x for x in space.blocks() if x["path"] == drive), {})
    return sorted((x for x in d.get("children") or [] if x.get("type") == "part"), key=lambda x: int(x["start"]))


def cut(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The three parts STUMF OS needs: made on an emptied drive, or in the free room of one that keeps everything else. -> startup, menu, system."""
    drive, beside = p["drive"], p["way"] == "beside"
    old = _parts(drive)
    if beside:
        a = p["start"]
        rows = [f"start={a}, size={ESP_MB * 2048}, type={ESP}, name=\"STUMF start\"", f"start={a + ESP_MB * 2048}, size={BOOT_MB * 2048}, type={LINUX}, name=\"boot\"",
                f"start={a + (ESP_MB + BOOT_MB) * 2048}, size={p['room'] // 512 - (ESP_MB + BOOT_MB) * 2048}, type={LINUX}, name=\"system\""]
        must("sfdisk", "-q", "--append", "--wipe", "never", "--wipe-partitions", "always", drive, input="\n".join(rows) + "\n", why="The free room couldn't be divided. Windows is as it was")
    else:
        for x in reversed(old):
            run("wipefs", "-aq", x["path"])
        must("wipefs", "-aq", drive, why="The drive couldn't be emptied")
        must("sfdisk", "-q", "--wipe", "always", "--wipe-partitions", "always", drive, why="The drive couldn't be divided",
             input=f"label: gpt\nsize={ESP_MB}MiB, type={ESP}, name=\"EFI\"\nsize={BOOT_MB}MiB, type={LINUX}, name=\"boot\"\ntype={LINUX}, name=\"system\"\n")
    run("partprobe", drive)
    was = {(x["start"], x["size"]) for x in old} if beside else set()
    new = [x for x in _parts(drive) if (x["start"], x["size"]) not in was]
    if len(new) != 3 or (beside and len(_parts(drive)) != len(old) + 3):
        raise Stop("The drive's new parts didn't show up. Restart from the stick and try once more.")
    for x in new:
        run("blockdev", "--setrw", x["path"])
    # the drive isn't told to forget everything first: a small laptop's built-in card can take many minutes over that, and the weekly trim does it later
    must("mkfs.vfat", "-F", "32", "-n", "STARTUP", new[0]["path"], why="The startup part couldn't be made")
    must("mkfs.ext4", "-q", "-F", "-E", "nodiscard", "-L", "boot", new[1]["path"], why="The menu's part couldn't be made", timeout=900)
    must("mkfs.btrfs", "-q", "-f", "-K", "-L", "system", new[2]["path"], why="The system's part couldn't be made", timeout=900)
    run("udevadm", "settle", "-t", "20")
    for x in new:
        x["uuid"] = must("blkid", "-p", "-s", "UUID", "-o", "value", x["path"], why="The drive's new parts can't be read").strip()
    return new


def uncut(p: Dict[str, Any]) -> None:
    """An install beside Windows that stopped: the parts it made go again, so the free room is there for the next try. Only parts that weren't there
    when he saw the drive and lie wholly inside that free room."""
    had = {x[0] for x in p["sign"][3]}
    lo, hi = p["start"], p["start"] + p["room"] // 512
    mine = [x for x in _parts(p["drive"]) if x.get("partuuid") and x["partuuid"] not in had and lo <= int(x["start"]) and int(x["start"]) + int(x["size"]) // 512 <= hi]
    if mine and all(x.get("partn") for x in mine):
        run("sfdisk", "-q", "--delete", p["drive"], *(str(x["partn"]) for x in mine))
        _parts(p["drive"])


START = """# STUMF OS: where its startup menu lies
search --no-floppy --fs-uuid --set=dev {uuid}
if [ -z "$dev" ]; then
  echo "STUMF OS's startup menu isn't on this drive any more. Start from the USB stick and use Repair."
  sleep 20
fi
set prefix=($dev)/grub2
export prefix
configfile $prefix/grub.cfg
"""
WINDOWS = """menuentry "Windows" --id windows {{
  insmod chain
  insmod fat
  search --no-floppy --fs-uuid --set=root {uuid}
  chainloader /EFI/Microsoft/Boot/bootmgfw.efi
}}
"""


def windows_start(drive: str) -> str:
    """The part Windows starts from ("" when it isn't found): for a line of its own on the menu."""
    at = RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    for x in _parts(drive):
        if (x.get("parttype") or "").upper() == ESP and not run("mount", "-t", "vfat", "-o", "ro", x["path"], at).returncode:
            try:
                if (at / "EFI/Microsoft/Boot/bootmgfw.efi").is_file():
                    return str(x.get("uuid") or "")
            finally:
                run("umount", at)
    return ""


def firmware(drive: str, part: Dict[str, Any], gone: List[str]) -> bool:
    """The PC's own list of what it can start: STUMF OS first, and what was on the emptied drive goes from it. Without a place on that list the PC
    still starts it: the drive has the file every PC looks for by itself."""
    if not shutil.which("efibootmgr"):
        return False
    dead = [g.lower() for g in gone if g]
    for m in re.finditer(r"^Boot([0-9A-F]{4})\*? (.*)$", run("efibootmgr", "-v").stdout, re.M | re.I):
        ln = m.group(2)
        if ln.startswith("STUMF OS") or any(g in ln.lower() for g in dead):
            run("efibootmgr", "-q", "-b", m.group(1), "-B")
    r = run("efibootmgr", "-q", "-c", "-d", drive, "-p", str(part.get("partn") or 1), "-L", "STUMF OS", "-l", r"\EFI\fedora\shimx64.efi")
    return not r.returncode and "STUMF OS" in run("efibootmgr").stdout


# ---- the install ---------------------------------------------------------------------------------------------------------------------------------------
def login(name: str) -> str:
    """The name he types, as an account can have it: "Aj" is aj."""
    s = re.sub(r"[^a-z0-9_-]", "", name.strip().lower().replace(" ", "-").replace(".", "-")).lstrip("-_0123456789")[:30]
    return s if NAME.match(s) else ""


class Whole(base.Install):
    """The same installer, on a drive it makes itself instead of beside a Fedora."""

    def __init__(self, image: Path, place: Dict[str, Any], who: Dict[str, str], say: Any = print):
        self.image, self.p, self.who, self.say = Path(image), place, who, say
        self.anyway, self.carried, self.carry, self.later, self.v3 = False, True, None, False, ""
        self.name = login(who["name"])
        self.u: Any = SimpleNamespace(pw_name=self.name, pw_uid=1000, pw_gid=1000, pw_dir=f"/home/{self.name}")
        self.tmp = Path(tempfile.mkdtemp(prefix="stumf-os-", dir="/run"))
        self.mounts: List[Path] = []
        self.version, self.erased, self.cut, self.errors, self.listed = "", False, False, 0, True
        self.i: Dict[str, Any] = {}

    def look(self) -> None:
        """Everything that can be known before the drive is touched."""
        self.src = self.mount("-o", "ro,loop", self.image, where="image")
        self.dep = read_json(self.src / "usr/lib/stumf-os/deployment.json") or {}
        self.version = self.dep.get("version") or ""
        if not self.version:
            raise Stop("The system on the stick can't be opened. Nothing was changed.")
        taken = {ln.split(":")[0] for f in ("passwd", "group") for ln in (self.src / "etc" / f).read_text().splitlines()}
        if not self.name or self.name in taken:
            raise Stop("That name can't be used for an account. Pick another one. Nothing was changed.")
        for f in ("BOOTX64.EFI", "grubx64.efi", "mmx64.efi"):
            if not (live.STICK / "EFI/BOOT" / f).is_file():
                raise Stop("The stick misses a startup file. Copy STUMF OS onto it again. Nothing was changed.")
        self.lock = must("openssl", "passwd", "-6", "-stdin", input=self.who["password"] + "\n", why="The password couldn't be used").strip()
        self.who["password"] = ""
        if not self.lock.startswith("$6$"):
            raise Stop("The password couldn't be used. Nothing was changed.")

    def drive(self) -> None:
        now = next((d for d in space.blocks() if d["path"] == self.p["drive"]), None)
        if now is None or sign(now) != self.p["sign"] or live.is_stick(now):
            raise Stop("The drive isn't the same as a moment ago, so nothing was changed. Start this again.")
        gone = [str(x.get("partuuid") or "") for x in now.get("children") or []]
        win = windows_start(self.p["drive"]) if self.p["way"] == "beside" else ""
        live.unlock(self.p["drive"])
        if run("blockdev", "--getro", self.p["drive"]).stdout.strip() != "0":
            raise Stop("This drive can't be written to. Nothing was changed.")
        self.erased, self.cut = self.p["way"] == "alone", True
        self.start, menu, system = cut(self.p)
        self.gone, self.win = gone if self.erased else [], win
        top = self.mount("-o", "subvolid=5,compress=zstd:1", system["path"], where="top")
        write_json(top / MARK, {"whole": True, "t": int(time.time())})
        self.at = self.mount(menu["path"], where="boot")
        (self.at / "grub2").mkdir()
        must("btrfs", "subvolume", "create", top / "home", why="The place for your files couldn't be made")
        self.d = boot.Disk(top, self.at / "grub2", system["uuid"])
        self.i = {"btrfs_uuid": system["uuid"], "boot_uuid": menu["uuid"], "grub_dir": "grub2", "boot_path": "", "root_subvol": "", "home_subvol": "home", "home_target": "/home", "var_subvol": "stumfos/var", "var_target": "/var",
                  "whole": True, "only": True, "way": self.p["way"]}

    def settle(self, new: Path) -> None:
        i, var, e = self.i, self.d.base / "var", new / "etc"
        base.write_account(new, self.name, 1000, 1000, self.name, re.sub(r"[:,\n]", " ", self.who["name"]).strip()[:60], self.u.pw_dir, "/bin/bash", f"{self.name}:{self.lock}:{int(time.time() // 86400)}:0:99999:7:::")
        for f in ("subuid", "subgid"):
            write_text(e / f, f"{self.name}:524288:65536\n")
        home = self.d.top / "home" / self.name
        home.mkdir()
        if (new / "etc/skel").is_dir():
            must("cp", "-a", f"{new}/etc/skel/.", home, why="Your home folder couldn't be made")
        self.bring_stumf(home)
        must("chown", "-R", "1000:1000", home, why="Your home folder couldn't be made")
        os.chmod(home, 0o700)
        laptop = any(Path("/sys/class/power_supply").glob("BAT*")) or _lab()
        write_text(e / "hostname", ("stumf-laptop" if laptop else "stumf-pc") + "\n")
        write_text(e / "machine-id", os.urandom(16).hex() + "\n", 0o444)
        # Windows leaves the PC's clock in local time and wants it so; alone, it's world time like everywhere else
        write_text(e / "adjtime", "0.0 0 0.0\n0\n" + ("LOCAL\n" if self.p["way"] == "beside" else "UTC\n"))
        for x in ("localtime", "vconsole.conf", "locale.conf"):
            base.copy_same(Path("/etc") / x, e / x)
        nets = e / "NetworkManager/system-connections"
        nets.mkdir(mode=0o700, parents=True, exist_ok=True)
        for f in sorted(Path("/etc/NetworkManager/system-connections").glob("*.nmconnection")):
            write_text(nets / f.name, known(f.read_text(errors="replace")), 0o600)
        base.copy_same(Path("/var/lib/bluetooth"), var / "lib/bluetooth")
        write_text(e / "fstab", base.fstab(i, {}).replace("/boot belongs to Fedora and is opened", "/boot is opened"))
        (var / "lib/systemd/linger").mkdir(parents=True, exist_ok=True)
        (var / "lib/systemd/linger" / self.name).touch()
        i.update(user=self.name, uid=1000, home_path=self.u.pw_dir, v3=bool(self.v3_at), v3_dir=f"{self.u.pw_dir}/stumf/STUMF.v2", corruption_seen=0, installed=int(time.time()), installed_version=self.version)
        write_json(e / "stumf-os/install.json", i)
        m = device.state()["mode"]                       # whose PC it is was said on the stick already. It gets a number of its own: the stick's is only for one evening
        if m:
            write_json(var / "lib/stumf-os/device.json", {"mode": m})
        if device.line():                                # and it links itself with nothing typed, as this PC has done from the stick
            write_text(var / "lib/stumf-os/link", device.line() + "\n", 0o600)
        for d in ("dev", "proc", "sys", "run", "home", "tmp", "boot"):
            (new / d).mkdir(exist_ok=True)

    def bring_stumf(self, home: Path) -> None:
        """STUMF's program, when he is loaded on the stick. Only his code: he starts with an empty memory and no accounts, so he can't write to
        anybody, and "Connect to my STUMF" shows the real one instead."""
        l = read_json(INSTALL, {}) or {}
        if device.state()["mode"] == "guest":
            return
        app = Path(str(l.get("v3_dir") or "/nowhere"))
        if not l.get("v3") or not (app / "stumf.py").is_file():
            return
        to = home / "stumf/STUMF.v2"
        to.parent.mkdir(parents=True)
        must("cp", "-a", app, to, why="STUMF's program couldn't be copied", timeout=1800)
        write_text(home / ".config/systemd/user/stumf.service", live.UNIT)
        w = home / ".config/systemd/user/default.target.wants"
        w.mkdir(parents=True, exist_ok=True)
        (w / "stumf.service").symlink_to("../stumf.service")
        self.v3_at = str(to)

    def try_v3(self, n: Path, patience: int = 420) -> List[str]:
        """A STUMF on the stick that is damaged, old or too slow for this PC must never leave it without a system: the drive is empty by now. He's left
        out then, and "Connect to my STUMF" shows the real one."""
        bad = super().try_v3(n, patience) if self.v3_at else []
        if bad:
            self.say("The STUMF on the stick doesn't start on this PC, so only STUMF OS is installed. Connect to my STUMF shows the one from your PC at home.")
            home = self.d.top / "home" / self.name
            shutil.rmtree(home / "stumf", ignore_errors=True)
            for f in ("stumf.service", "default.target.wants/stumf.service"):
                (home / ".config/systemd/user" / f).unlink(missing_ok=True)
            self.v3_at = ""
            self.i.update(v3=False, v3_left_out=bad[0][:200])
            write_json(self.d.path(self.version) / "etc/stumf-os/install.json", self.i)
        return []

    def menu(self) -> None:
        v, g = self.version, self.at / "grub2"
        write_text(g / "stumf-os.env", "")
        self.d.mark(v, stumf_os=self.dep.get("stumf_os", ""), kernel=self.dep.get("kernel", ""), fedora=self.dep.get("fedora", ""), how="install")
        self.d.write_boot(v)
        self.d.confirm(v)                        # there is nothing older to go back to, so it isn't on trial; the stick is the way back
        space.own_menu(self.d, WINDOWS.format(uuid=self.win) if self.win else "", 10 if self.win else 3)
        for f in ("stumf-os.cfg", "grub.cfg"):
            must("grub2-script-check", g / f, why="The startup menu didn't pass its check")
        esp = self.mount("-t", "vfat", self.start["path"], where="esp")
        s = live.STICK / "EFI/BOOT"
        for to, first in (("fedora", "shimx64.efi"), ("BOOT", "BOOTX64.EFI")):
            t = esp / "EFI" / to
            t.mkdir(parents=True, exist_ok=True)
            for a, b in (("BOOTX64.EFI", first), ("grubx64.efi", "grubx64.efi"), ("mmx64.efi", "mmx64.efi")):
                shutil.copyfile(s / a, t / b)
            (t / "grub.cfg").write_text(START.format(uuid=self.i["boot_uuid"]))         # (this kind of file system knows no rights, so not write_text)
        os.sync()
        for a, b in (("BOOTX64.EFI", "EFI/fedora/shimx64.efi"), ("grubx64.efi", "EFI/fedora/grubx64.efi"), ("BOOTX64.EFI", "EFI/BOOT/BOOTX64.EFI")):
            if (s / a).read_bytes() != (esp / b).read_bytes():
                raise Stop("A startup file came out wrong on the drive.")
        osupdate.NEW = self.tmp / "new"
        with osupdate.opened(self.d.path(v)) as n:
            for src, to in ((self.at, "boot"), (self.d.top / "home", "home")):
                must("mount", "--bind", src, n / to, why="The new system couldn't be opened")
            try:
                labels.label(n, "/boot", "/home")
            finally:
                run("umount", n / "boot")
                run("umount", n / "home")
        self.listed = firmware(self.p["drive"], self.start, self.gone)
        if self.p["way"] == "alone":
            run("hwclock", "--systohc", "--utc")
        os.sync()

    def go(self) -> None:
        say = self.say
        try:
            say("1/5 Opening the system on the stick.")
            self.look()
            say("2/5 " + ("Emptying the drive." if self.p["way"] == "alone" else "Dividing the free room. Windows isn't touched."))
            self.drive()
            say(f"3/5 Copying STUMF OS {self.version}. This is the longest part.")
            new = self.copy()
            self.settle(new)
            say("4/5 Testing the new system on the drive.")
            self.check(new)
            say("5/5 Putting it on the startup menu.")
            self.menu()
        finally:
            self.close()


def known(t: str) -> str:
    """A Wi-Fi network he joined on the stick, for everybody on the new system: his account there has another name."""
    return "\n".join(ln for ln in t.splitlines() if not ln.startswith("permissions=")) + "\n"


# ---- the talk --------------------------------------------------------------------------------------------------------------------------------------------
def gb(n: float) -> str:
    return f"{n / 1e9:.0f} GB" if n >= 20e9 else f"{n / 1e9:.1f} GB" if n >= 1e8 else "almost nothing"


def tell(p: Dict[str, Any]) -> List[str]:
    out = [f"On it now: {', '.join(p['holds'])}." if p["holds"] else "Nothing was recognised on it."]
    out += [f"{x['name']}'s own files there: {gb(x['size']) if x['size'] >= 0 else 'a lot'}." for x in p["people"]]
    return out


def who(w: Any) -> Dict[str, str]:
    a = w.ask("", "who", least=SHORTEST) if getattr(w, "window", False) else None
    if a is None:
        name = str(w.ask("Your name, for logging in: ")).strip()
        word = str(w.ask("A password for this PC (it isn't shown): ", "lock"))
        a = {"name": name, "password": word}
    if not isinstance(a, dict) or not str(a.get("name") or "").strip():
        raise Stop("Nothing was changed.")
    if not login(str(a["name"])):
        raise Stop("The name needs at least one letter from A to Z. Nothing was changed.")
    if len(str(a.get("password") or "")) < SHORTEST or "\n" in str(a["password"]):
        raise Stop(f"The password needs at least {SHORTEST} letters or numbers. Nothing was changed.")
    return {"name": str(a["name"]).strip(), "password": str(a["password"])}


def talk(w: Any) -> int:
    say = w.say
    if not Path("/sys/firmware/efi").is_dir():
        raise Stop("The PC started from the stick in the old BIOS way. Pick the line with UEFI on the PC's start menu, then try again. Nothing was changed.")
    low = battery()
    if low:
        raise Stop(low)
    say("Looking at this PC's drives. Nothing is changed.")
    L = places()
    if not L:
        raise Stop(f"There's no drive in this PC that STUMF OS can use: it needs one of its own with at least {LEAST >> 30} GB. Nothing was changed.")
    for n, p in enumerate(L, 1):
        say(f"  {n}. " + (f"The only system, on {p['model']} ({gb(p['size'])}). Everything on that drive is erased." if p["way"] == "alone" else f"Beside {p['holds'][0] if p['holds'] else 'what is there'}, in {gb(p['room'])} of free room on {p['model']}. Nothing is erased."))
        for t in tell(p) if p["way"] == "alone" else []:
            say("     " + t)
    a = str(w.ask("\nNumber (Enter: stop): ", "place", list=[{k: v for k, v in p.items() if k != "sign"} for p in L])).strip()
    if not a.isdigit() or not 1 <= int(a) <= len(L):
        raise Stop("Nothing was changed.")
    p = L[int(a) - 1]
    me = who(w)
    word = "ERASE" if p["way"] == "alone" else "INSTALL"
    say(f"\n{p['model']} ({gb(p['size'])}), account {login(me['name'])}.")
    if p["way"] == "alone":
        say("Everything on this drive goes for good, and STUMF OS is the only system on this PC's drive.")
        for t in tell(p):
            say("  " + t)
    if str(w.ask(f"Type {word} to go on, or press Enter to stop: ", "wipe", place={k: v for k, v in p.items() if k != "sign"}, name=login(me["name"]), word=word, tell=tell(p))).strip() != word:
        raise Stop("Nothing was changed.")
    w.show("work", t="Installing STUMF OS", s="Leave the stick in and the charger on. It takes about ten minutes.")
    x = Whole(live.STICK / "LiveOS/rootfs.img", p, me, say)
    try:
        x.go()
    except (Stop, OSError) as e:
        why = str(e) if isinstance(e, Stop) else f"{type(e).__name__}: {e}"
        if not x.erased:
            if p["way"] == "beside" and x.cut:
                uncut(p)
            live.protect_drives()
            raise Stop(why) from None
        t = f"The drive is empty, and STUMF OS isn't on it yet. {why} Leave the stick in and start Install STUMF OS again."
        say("\nSTOPPED: " + t)
        w.show("stop", t=t, title="The install didn't finish")
        return 1
    note("live", "Installed STUMF OS from the stick" + (", as the only system." if p["way"] == "alone" else ", beside what was there."), True)
    end = f"Take the stick out and restart. Then log in as {login(me['name'])} with the password you chose."
    more = " Every time the PC starts you can pick STUMF OS or Windows." if x.win else ""
    if not x.listed:
        more += " If the PC doesn't start by itself, open its start menu and pick this drive."
    say("\nDONE. " + end + more)
    w.show("done", t=end + more)
    return 0


