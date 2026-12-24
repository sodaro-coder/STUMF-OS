"""STUMF OS from a USB stick: a throwaway account, nothing on the PC's own drives, and a hardware report.

Two promises, kept in code:
  * the PC's own drives are never written to: at start every drive that isn't the stick is set read-only in the kernel, and nothing
    mounts them by itself. Only the owner's own "install" or "repair" step, typed with its confirmation, lifts that for one drive.
  * this is never a second STUMF on his live data: the stick has its own empty data folder and its own Tailscale name, or none."""
from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List

from .common import INSTALL, RUN, Stop, must, note, read_json, run, write_json, write_text

USER = "stumf"
STICK = Path("/run/initramfs/live")              # where the startup files left the stick mounted, read-only


def released() -> bool:
    """Did this very system pass every install test? The mark is put on the stick after them (image/seal.sh); a build for trying has none."""
    r = read_json(STICK / "LiveOS/released.json", {})
    here = read_json("/usr/lib/stumf-os/deployment.json", {}) or {}
    return bool(isinstance(r, dict) and r.get("version") and r["version"] == here.get("version"))


def is_live() -> bool:
    try:
        return "rd.live.image" in Path("/proc/cmdline").read_text()
    except OSError:
        return False


def drives() -> List[Dict[str, Any]]:
    r = run("lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,TRAN,RM,RO,MODEL,LABEL,FSTYPE,UUID,MOUNTPOINTS")
    try:
        return json.loads(r.stdout)["blockdevices"]
    except (ValueError, KeyError):
        return []


def _names(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [d] + [x for c in d.get("children") or [] for x in _names(c)]


def _disks_under(dev: str) -> List[str]:
    """The whole drives a device stands on, through partitions and mapped devices (Ventoy maps its image file)."""
    out: List[str] = []

    def down(p: Path) -> None:
        sl = sorted((p / "slaves").iterdir()) if (p / "slaves").is_dir() else []
        for x in sl:
            down(x.resolve())
        if not sl:
            d = p.parent if (p / "partition").exists() else p
            if f"/dev/{d.name}" not in out:
                out.append(f"/dev/{d.name}")
    try:
        n = os.stat(dev).st_rdev
        down(Path(f"/sys/dev/block/{os.major(n)}:{os.minor(n)}").resolve())
    except OSError:
        pass
    return out


def stick_drive() -> str:
    """The drive this system started from: asked from the kernel, not guessed from a name."""
    src = run("findmnt", "-n", "-o", "SOURCE", STICK).stdout.strip() if STICK.is_dir() else ""
    got = _disks_under(src) if src.startswith("/dev/") else []
    if got:
        return got[0]
    for d in drives():
        if any((x.get("label") or "").startswith("STUMF") for x in _names(d)):
            return d["path"]
    return ""


def is_stick(d: Dict[str, Any]) -> bool:
    """A drive nothing may ever be installed on or wiped: the one we started from, any Ventoy stick, any stick made for STUMF OS."""
    return d["path"] == stick_drive() or any((x.get("label") or "") in ("Ventoy", "VTOYEFI") or (x.get("label") or "").startswith("STUMF") for x in _names(d))


def by_ventoy() -> bool:
    """Ventoy gives its image file to the system as a mapped device with its own name, whatever path it was mounted by."""
    try:
        n = os.stat(STICK).st_dev
        return Path(f"/sys/dev/block/{os.major(n)}:{os.minor(n)}/dm/name").read_text().startswith("ventoy")
    except OSError:
        return False


@contextmanager
def stick_files(write: bool = False) -> Iterator[Path]:
    """The part of the stick Windows shows. A stick with our files copied onto it: the same place, opened for writing only for this moment.
    A Ventoy stick: its big data part, where the image files lie. The kernel holds that one, so it's reached through a second mapping."""
    if not by_ventoy():
        if write:
            must("mount", "-o", "remount,rw", STICK, why="The stick can't be written to")
        try:
            yield STICK
        finally:
            if write:
                os.sync()
                run("mount", "-o", "remount,ro", STICK)
        return
    me = next((d for d in drives() if d["path"] == stick_drive()), {})
    part = next((x for x in _names(me) if x.get("label") == "Ventoy"), None) or max((x for x in _names(me) if x.get("fstype") in ("exfat", "ntfs", "vfat", "ext4")), key=lambda x: int(x.get("size") or 0), default=None)
    if not part:
        raise Stop("The stick's own files can't be reached.")
    at, name = RUN / "stick", "stumf-stick"
    at.mkdir(parents=True, exist_ok=True)
    must("dmsetup", "create", name, *([] if write else ["--readonly"]), "--table", f"0 {int(part['size']) // 512} linear {part['path']} 0", why="The stick's own files can't be reached")
    try:
        fs = {"ntfs": "ntfs3"}.get(part.get("fstype") or "", part.get("fstype") or "exfat")
        must("mount", "-t", fs, "-o", "rw" if write else "ro", f"/dev/mapper/{name}", at, why="The stick's own files can't be opened")
        try:
            yield at
        finally:
            os.sync()
            run("umount", at)
    finally:
        run("dmsetup", "remove", "--retry", name)


def write_to_stick(name: str, text: str) -> bool:
    """A report Windows can read afterwards. One new small file; nothing else on the stick is changed."""
    try:
        with stick_files(True) as d:
            with open(d / name, "w", encoding="utf-8", newline="") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        return True
    except (OSError, Stop):
        return False


def whole() -> str:
    """'' when every file of the system on the stick is as it was built. A bad copy or a worn stick is found here, before anything is installed."""
    want = STICK / "SHA256SUMS"
    r = run("sha256sum", "--quiet", "-c", want, cwd=STICK, timeout=1800) if want.is_file() else None
    if r is None:
        return "The stick has no list of fingerprints."
    bad = [ln.split(":")[0].lstrip("./") for ln in r.stdout.splitlines() if "FAILED" in ln]
    return "" if not r.returncode else "Damaged on the stick: " + (", ".join(bad[:4]) or r.stderr.strip()[-200:])


def protect_drives() -> List[str]:
    """Every drive but the stick becomes read-only until the PC restarts."""
    done = []
    for d in drives():
        if d.get("type") != "disk" or is_stick(d) or re.match(r"/dev/(zram|loop|sr|ram)", d["path"]):
            continue
        for x in reversed(_names(d)):
            run("blockdev", "--setro", x["path"])
        done.append(d["path"])
    return done


def unpack(pack: Path, app: Path) -> bool:
    """STUMF V3 out of a zip or a tar into `app`/STUMF.v2. False when it isn't him."""
    app.mkdir(parents=True, exist_ok=True)
    to = app / "STUMF.v2"
    if pack.suffix != ".zip":
        return run("tar", "-C", app, "--no-same-owner", "-xf", pack, timeout=600).returncode == 0 and (to / "stumf.py").exists()
    try:
        with zipfile.ZipFile(pack) as z:
            top = {n.split("/")[0] for n in z.namelist()}
            if len(top) != 1 or f"{next(iter(top))}/stumf.py" not in z.namelist() or f"{next(iter(top))}/launcher.py" not in z.namelist():
                return False
            with tempfile.TemporaryDirectory(dir=app) as t:
                z.extractall(t)                       # zipfile keeps every name inside the folder it's given
                (Path(t) / next(iter(top))).rename(to)
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return False
    return True


def zone(v3: Path) -> str:
    """The clock shows the owner's own time: a stick can't know where it is, but his STUMF names his time zone."""
    for f in ("sodaro/util.py", "town.py", "stumf.py"):
        try:
            m = re.search(r"""["']((?:America|Europe|Asia|Africa|Australia|Pacific|Atlantic)/[A-Za-z_]+(?:/[A-Za-z_]+)?)["']""", (v3 / f).read_text(errors="replace"))
        except OSError:
            continue
        if m and (Path("/usr/share/zoneinfo") / m[1]).is_file():
            run("ln", "-sfn", f"../usr/share/zoneinfo/{m[1]}", "/etc/localtime")
            return m[1]
    return ""


def setup() -> int:
    locked = protect_drives()
    if run("id", USER).returncode:
        must("useradd", "-m", "-u", "1000", "-G", "wheel,video,audio,input,render,stumf-owner", "-s", "/bin/bash", USER, why="The stick's account couldn't be made")
        run("passwd", "-d", USER)
    home = Path("/home") / USER
    write_json(INSTALL, {"user": USER, "uid": 1000, "live": True, "v3": False})
    # STUMF himself may be on the stick, beside the system: the zip that GitHub's own Download button makes, copied over as it is
    app = home / "stumf"
    try:
        with stick_files() as at:
            got = any(unpack(p, app) for p in [*sorted(at.glob("*.zip")), *sorted(at.glob("stumf-v3*.tar.zst"))])
    except (Stop, OSError) as e:
        got = bool(note("live", "STUMF's own files on the stick can't be read.", False, str(e))) and False
    if got or unpack(Path("/usr/share/stumf-os/stumf-v3.tar.zst"), app):
            i = {"user": USER, "uid": 1000, "live": True, "v3": True, "v3_dir": str(app / "STUMF.v2")}
            write_json(INSTALL, i)
            zone(app / "STUMF.v2")
            write_text(home / ".config/systemd/user/stumf.service", UNIT)
            w = home / ".config/systemd/user/default.target.wants"
            w.mkdir(parents=True, exist_ok=True)
            if not (w / "stumf.service").is_symlink():
                (w / "stumf.service").symlink_to("../stumf.service")
    run("chown", "-R", f"{USER}:{USER}", home)
    run("restorecon", "-RF", home)
    write_text("/etc/greetd/config.toml", f'[terminal]\nvt = 1\n[default_session]\ncommand = "/usr/lib/stumf-os/session/greeter"\nuser = "greetd"\n'
               f'[initial_session]\ncommand = "/usr/lib/stumf-os/session/start"\nuser = "{USER}"\n')
    Path("/var/lib/systemd/linger").mkdir(parents=True, exist_ok=True)
    (Path("/var/lib/systemd/linger") / USER).touch()
    note("live", "Started from a USB stick.", True, "Drives set to read-only: " + (", ".join(locked) or "none found"))
    return 0


UNIT = """[Unit]
Description=STUMF
After=network-online.target
[Service]
WorkingDirectory=%h/stumf/STUMF.v2
ExecStart=/usr/bin/python3 launcher.py --no-browser
Restart=always
RestartSec=5
MemoryMax=80%
CPUWeight=300
[Install]
WantedBy=default.target
"""


def unlock(path: str) -> None:
    """For the owner's own install or repair step only: writing to one named drive is allowed again."""
    for d in drives():
        if d["path"] == path:
            for x in _names(d):
                run("blockdev", "--setrw", x["path"])
            return
    raise Stop(f"There is no drive {path}.")


def pc() -> List[Dict[str, Any]]:
    """STUMF OS on the drives of the PC the stick is in. Only looks: every drive is still read-only."""
    from . import boot
    out, at = [], RUN / "look"
    at.mkdir(parents=True, exist_ok=True)
    for d in drives():
        for x in _names(d) if not is_stick(d) else []:
            if x.get("fstype") != "btrfs" or run("mount", "-o", "ro,subvolid=5,rescue=nologreplay", x["path"], at).returncode:
                continue
            try:
                top = boot.Disk(at, at, x.get("uuid") or "")
                i = next((i for i in (read_json(top.path(v) / "etc/stumf-os/install.json") for v in reversed(top.systems())) if i and i.get("btrfs_uuid") == x.get("uuid")), None)
                if i:
                    out.append({**i, "drive": d["path"], "model": (d.get("model") or "").strip(), "systems": top.systems()})
            finally:
                run("umount", at)
    return out


def repair(a: List[str] = ()) -> int:
    """From the stick: put STUMF OS back on the PC's startup menu, or make an earlier version the one that starts. Asks first, then unlocks
    that one drive."""
    from . import boot
    if not is_live():
        raise Stop("This is for the USB stick. On the installed system use the startup menu's repair mode.")
    found = pc()
    if not found:
        raise Stop("There's no STUMF OS on this PC's own drive, or the drive can't be read.")
    i = found[0]
    good = [v for v in reversed(i["systems"])]
    print(f"STUMF OS is on {i['model'] or i['drive']}: " + ", ".join(good))
    print("This writes three small files in Fedora's startup folder. Fedora, STUMF and your files aren't changed.")
    v = input("Version to start (Enter: the last one that worked): ").strip()
    if input("Type YES to do it: ").strip() != "YES":
        print("Nothing was changed.")
        return 1
    unlock(i["drive"])
    boot.PC.clear()
    boot.PC.update(i)
    with boot.disk() as d:
        e, st = d.env(), d.state()["systems"]
        worked = [x for x in d.systems() if (st.get(x) or {}).get("state") == "good"]
        v = v or (e.get("stumf_good", "") if e.get("stumf_good") in d.systems() else "") or (worked[-1] if worked else "")
        if v not in d.systems():
            raise Stop(f"{v or 'A version that worked'} isn't on the drive.")
        d.go_back(v)
        d.add_line()
    note("repair", f"The startup menu starts STUMF OS {v} again.", True)
    print(f"Done. Take the stick out and restart: STUMF OS {v} is on the startup menu.")
    return 0
