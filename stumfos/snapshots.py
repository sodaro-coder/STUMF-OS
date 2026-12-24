"""Undo points. A btrfs snapshot of the home folder takes a moment and almost no room, so there is one every hour and one before each
bigger step. STUMF can delete a file by mistake; with these it comes back. The settings in /etc are copied before an admin command.

Kept: every hour for a day, every day for a week, and what is marked. When the drive runs short, the oldest go first."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List

from . import boot
from .common import INSTALL, VAR, Stop, must, read_json, run, settings

ETC_UNDO = VAR / "etc-undo"
MIN_FREE = 0.10


def _dir(d: "boot.Disk") -> Path:
    return d.base / "home-undo"


def _home(d: "boot.Disk") -> Path:
    return d.top / ((read_json(INSTALL, {}) or {}).get("home_subvol") or "home")


def listing(d: "boot.Disk") -> List[Dict[str, Any]]:
    out = []
    p = _dir(d)
    for x in sorted(p.iterdir()) if p.is_dir() else []:
        n, _, why = x.name.partition("_")
        try:
            out.append({"id": x.name, "t": int(time.mktime(time.strptime(n, "%Y%m%d-%H%M%S"))), "why": why or "hourly"})
        except ValueError:
            continue
    return out


def make(why: str = "hourly") -> str:
    why = "".join(c for c in why if c.isalnum() or c in "-.")[:40] or "hourly"
    with boot.disk() as d:
        src = _home(d)
        if not src.is_dir() or run("btrfs", "subvolume", "show", src).returncode:
            raise Stop("The home folder isn't on its own btrfs part, so it has no undo points.")
        _dir(d).mkdir(mode=0o700, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S") + "_" + why
        if (_dir(d) / name).exists():
            return name
        must("btrfs", "subvolume", "snapshot", "-r", src, _dir(d) / name, why="The undo point couldn't be made")
        prune(d)
    return name


def keepers(L: List[Dict[str, Any]], now: float) -> List[str]:
    """Which ones stay: under a day old all of them, then one a day for a week, and "before-..." ones for a week."""
    keep, days = [], set()
    for x in sorted(L, key=lambda s: -s["t"]):
        age, day = now - x["t"], time.strftime("%Y%m%d", time.localtime(x["t"]))
        if age < 86400 or (age < 7 * 86400 and (x["why"].startswith("before") or day not in days)):
            keep.append(x["id"])
        days.add(day)
    return keep


def prune(d: "boot.Disk") -> List[str]:
    L = listing(d)
    keep = set(keepers(L, time.time()))
    gone = []
    u = shutil.disk_usage(d.top)
    for x in L:
        short = u.free / u.total < MIN_FREE and x["id"] != L[-1]["id"]
        if x["id"] not in keep or short:
            if run("btrfs", "subvolume", "delete", _dir(d) / x["id"]).returncode == 0:
                gone.append(x["id"])
                u = shutil.disk_usage(d.top)
    return gone


def before_change() -> None:
    """Before an admin command STUMF runs in the box: an undo point no older than 10 minutes."""
    mark = VAR / "last-undo"
    try:
        if time.time() - mark.stat().st_mtime < 600:
            return
    except OSError:
        pass
    if settings()["home_snapshots"] and not (read_json(INSTALL, {}) or {}).get("live"):
        make("before-admin")
    ETC_UNDO.mkdir(parents=True, mode=0o700, exist_ok=True)
    must("tar", "-C", "/", "--one-file-system", "-czf", ETC_UNDO / (time.strftime("%Y%m%d-%H%M%S") + ".tar.gz"), "etc", why="The settings couldn't be copied")
    for old in sorted(ETC_UNDO.glob("*.tar.gz"))[:-24]:
        old.unlink()
    mark.touch()


def find(name: str, limit: int = 60) -> List[Dict[str, Any]]:
    """Versions of a file or folder in the undo points, newest first, only where it differs from the one after it."""
    home = Path(name).expanduser()
    root = Path("/home")
    try:
        rel = home.resolve(strict=False).relative_to(root)
    except ValueError:
        raise Stop("Undo points cover the home folder.") from None
    out: List[Dict[str, Any]] = []
    with boot.disk() as d:
        last: Any = object()
        for x in reversed(listing(d)):
            f = _dir(d) / x["id"] / rel
            try:
                st = os.lstat(f)
                sig: Any = (st.st_size, int(st.st_mtime))
            except OSError:
                sig = None
            if sig is not None and sig != last:
                out.append({"id": x["id"], "t": x["t"], "size": sig[0], "changed": sig[1], "folder": f.is_dir()})
            last = sig
            if len(out) >= limit:
                break
    return out


def restore(snap: str, name: str, uid: int) -> str:
    """Bring one file or folder back beside what is there now. Nothing that exists is overwritten."""
    rel = Path(name).expanduser().resolve(strict=False).relative_to("/home")
    if "/" in snap or snap.startswith("."):
        raise Stop("That isn't an undo point.")
    with boot.disk() as d:
        src = _dir(d) / snap / rel
        if not os.path.lexists(src):
            raise Stop("It isn't in that undo point.")
        st = os.lstat(src)
        if uid not in (0, st.st_uid):
            raise Stop("That file belongs to another account.")
        dst = Path("/home") / rel
        if os.path.lexists(dst):
            dst = dst.with_name(f"{dst.stem} (from {snap[:4]}-{snap[4:6]}-{snap[6:8]} {snap[9:11]}.{snap[11:13]}){dst.suffix}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        must("cp", "-a", "--reflink=auto", "--no-clobber", src, dst, why="It couldn't be brought back")
    return str(dst)
