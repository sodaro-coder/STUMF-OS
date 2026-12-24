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
from pathlib import Path
from typing import Any, Dict, List

from .common import INSTALL, Stop, must, note, run, write_json, write_text

USER = "stumf"
STICK = Path("/run/initramfs/live")              # where the startup files left the stick mounted, read-only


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


def stick_drive() -> str:
    """The drive this system started from."""
    for d in drives():
        if any((x.get("label") or "").startswith("STUMF") for x in _names(d)):
            return d["path"]
    return ""


def write_to_stick(name: str, text: str) -> bool:
    """A report Windows can read afterwards. The stick is writable only for this moment."""
    if run("mount", "-o", "remount,rw", STICK).returncode:
        return False
    try:
        write_text(STICK / name, text)
        return True
    except OSError:
        return False
    finally:
        os.sync()
        run("mount", "-o", "remount,ro", STICK)


def protect_drives() -> List[str]:
    """Every drive but the stick becomes read-only until the PC restarts."""
    mine, done = stick_drive(), []
    for d in drives():
        if d.get("type") != "disk" or d["path"] == mine or re.match(r"/dev/(zram|loop|sr|ram)", d["path"]):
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


def setup() -> int:
    locked = protect_drives()
    if run("id", USER).returncode:
        must("useradd", "-m", "-u", "1000", "-G", "wheel,video,audio,input,render,stumf-owner", "-s", "/bin/bash", USER, why="The stick's account couldn't be made")
        run("passwd", "-d", USER)
    home = Path("/home") / USER
    write_json(INSTALL, {"user": USER, "uid": 1000, "live": True, "v3": False})
    # STUMF himself may be on the stick, beside the system: the zip that GitHub's own Download button makes, copied over as it is
    app = home / "stumf"
    packs = [*(sorted(STICK.glob("*.zip")) if STICK.is_dir() else []), *(sorted(STICK.glob("stumf-v3*.tar.zst")) if STICK.is_dir() else []), Path("/usr/share/stumf-os/stumf-v3.tar.zst")]
    if any(unpack(p, app) for p in packs if p.exists()):
            i = {"user": USER, "uid": 1000, "live": True, "v3": True, "v3_dir": str(app / "STUMF.v2")}
            write_json(INSTALL, i)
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
