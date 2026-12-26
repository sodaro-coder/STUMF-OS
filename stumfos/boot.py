"""How STUMF OS starts beside the Fedora that is already on the PC, and how a bad update turns into a good start.

On the drive nothing is formatted, resized or moved. STUMF OS is a folder called `stumfos` at the top of the btrfs file system Fedora
already uses:

    stumfos/sys/<version>   one complete system each (a btrfs subvolume). Updating makes a new one; the old one stays as it is
    stumfos/var             what the system remembers between versions
    stumfos/boot/<v>.cfg    how to start that version
    stumfos/state.json      which versions exist and how each one did

In Fedora's startup folder (/boot/grub2) three small files are added and none is changed: stumf-os.cfg (the menu entries), stumf-os.env
(which version to start, and how many tries a new one has left) and one line in custom.cfg, a file Fedora's own menu reads on purpose.
A new version is started as a trial. Only when it proves itself (health.py) it becomes the good one. If it doesn't start, freezes or
fails the check, the startup menu counts its tries down to 0 and starts the good one again, without anybody touching the PC.
"""
from __future__ import annotations

import fcntl
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .common import INSTALL, RUN, Stop, drop, must, read_json, run, write_json, write_text

TRIES = 2
ENV_SIZE = 1024
ENV_HEAD = "# GRUB Environment Block\n"
KEYS = ("stumf_good", "stumf_prev", "stumf_try", "stumf_left", "stumf_default", "stumf_next")
VERSION = re.compile(r"^f\d{2}-\d{8}-\d{4,6}(?:-[a-z0-9]{1,12})?$")
MARK = "# STUMF OS (remove this line and stumf-os.* to take it off the startup menu)"
LINE = 'if [ -f "${config_directory}/stumf-os.cfg" ]; then source "${config_directory}/stumf-os.cfg"; fi ' + MARK


# ---- the small file the startup menu and the running system share -------------------------------------------------------------
def env_read(f: Path) -> Dict[str, str]:
    try:
        t = f.read_text(encoding="ascii", errors="ignore")
    except OSError:
        return {}
    out = {}
    for ln in t.splitlines():
        k, eq, v = ln.partition("=")
        if eq and k in KEYS:
            out[k] = v.strip()
    return out


def env_write(f: Path, d: Dict[str, Any]) -> None:
    """The startup menu can only overwrite this file in place, so it is always exactly 1024 bytes, padded with #."""
    body = ENV_HEAD + "".join(f"{k}={d[k]}\n" for k in KEYS if d.get(k) not in (None, ""))
    if len(body) > ENV_SIZE:
        raise Stop("The startup settings don't fit in their file.")
    raw = body.encode("ascii").ljust(ENV_SIZE, b"#")
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_name(f.name + ".new")
    with open(t, "wb") as o:
        o.write(raw)
        o.flush()
        os.fsync(o.fileno())
    os.replace(t, f)
    os.sync()


# ---- the menu -----------------------------------------------------------------------------------------------------------------------
def version_cfg(version: str, kernel: str, uuid: str, extra: str = "") -> str:
    """How to start one version. `$1` is what the menu adds (safe mode)."""
    base = f"(${{stumf_root}})/stumfos/sys/{version}/usr/lib/modules/{kernel}"
    args = (f"root=UUID={uuid} rootfstype=btrfs rootflags=subvol=stumfos/sys/{version} rw quiet loglevel=3 panic=20 "
            f"systemd.gpt_auto=0 rd.shell=0 rd.emergency=reboot stumfos={version} {extra}").strip()
    return f"linux {base}/vmlinuz {args} ${{stumf_args}}\ninitrd {base}/initramfs.img\n"


def menu_cfg(uuid: str, others: List[str]) -> str:
    """stumf-os.cfg. It is sourced at the end of Fedora's own menu, so Fedora's entries, order and default stay as they are."""
    back = "\n".join(f'  menuentry "STUMF OS {v}" --id stumf-os-{v} {{\n    set stumf_ver={v}\n    stumf_go\n  }}' for v in others)
    return f'''# STUMF OS on the startup menu. Written by STUMF OS; Fedora's own files are not changed.
insmod part_gpt
insmod ext2
insmod btrfs
set stumf_env="${{config_directory}}/stumf-os.env"
search --no-floppy --fs-uuid --set=stumf_root {uuid}
if [ -s "${{stumf_env}}" ]; then load_env --file "${{stumf_env}}" stumf_good stumf_prev stumf_try stumf_left stumf_default stumf_next; fi
export stumf_root stumf_env stumf_good stumf_prev stumf_try stumf_left stumf_args stumf_ver
set stumf_args=""

function stumf_go {{
  if [ -f "(${{stumf_root}})/stumfos/boot/${{stumf_ver}}.cfg" ]; then
    source "(${{stumf_root}})/stumfos/boot/${{stumf_ver}}.cfg"
  else
    echo "STUMF OS ${{stumf_ver}} isn't on the drive any more. Pick another version."
    sleep 5
  fi
}}

function stumf_pick {{
  set stumf_ver="${{stumf_good}}"
  if [ -n "${{stumf_try}}" ]; then
    if [ "${{stumf_left}}" = "2" ]; then
      set stumf_left=1
      set stumf_ver="${{stumf_try}}"
    elif [ "${{stumf_left}}" = "1" ]; then
      set stumf_left=0
      set stumf_ver="${{stumf_try}}"
    fi
    save_env --file "${{stumf_env}}" stumf_left
  fi
}}

menuentry "STUMF OS" --id stumf-os --class stumf {{
  stumf_pick
  stumf_go
}}
submenu "STUMF OS: go back or repair" --id stumf-os-more --class stumf {{
  menuentry "STUMF OS, last version that worked" --id stumf-os-good {{
    set stumf_ver="${{stumf_good}}"
    stumf_go
  }}
  menuentry "STUMF OS, the version before that" --id stumf-os-prev {{
    set stumf_ver="${{stumf_prev}}"
    stumf_go
  }}
  menuentry "STUMF OS repair mode (text only)" --id stumf-os-safe {{
    set stumf_ver="${{stumf_good}}"
    set stumf_args="systemd.unit=stumf-os-rescue.target stumfos.safe=1"
    stumf_go
  }}
{back}
}}

# the menu shows for a few seconds, so a system can be picked
set timeout_style=menu
if [ -z "${{timeout}}" -o "${{timeout}}" = "0" -o "${{timeout}}" = "1" ]; then set timeout=6; fi
if [ "${{stumf_default}}" = "1" ]; then set default=stumf-os; fi
# a trial that is under way goes on by itself; when its tries are used up, the last good STUMF OS starts, or Fedora when there is none yet
if [ -n "${{stumf_try}}" ]; then
  if [ "${{stumf_left}}" = "0" -a -z "${{stumf_good}}" ]; then set default=0; else set default=stumf-os; fi
fi
# "restart into ..." is used once
if [ -n "${{stumf_next}}" ]; then
  if [ "${{stumf_next}}" = "stumf" ]; then set default=stumf-os; fi
  if [ "${{stumf_next}}" = "fedora" ]; then set default=0; fi
  set stumf_next=""
  save_env --file "${{stumf_env}}" stumf_next
fi
'''


def custom_cfg(old: str) -> str:
    """Fedora's custom.cfg with our one line. Whatever the owner already has in there stays."""
    keep = [ln for ln in old.splitlines() if MARK not in ln]
    return "\n".join(keep + [LINE]) + "\n"


def custom_without(old: str) -> str:
    keep = [ln for ln in old.splitlines() if MARK not in ln]
    return "\n".join(keep) + "\n" if any(x.strip() for x in keep) else ""


# ---- the drive ------------------------------------------------------------------------------------------------------------------------
class Disk:
    """The top of the btrfs file system and Fedora's startup folder, mounted only while something is being done."""

    def __init__(self, top: Path, grub: Path, uuid: str):
        self.top, self.grub, self.uuid = Path(top), Path(grub), uuid
        self.base = self.top / "stumfos"

    # what is there
    def state(self) -> Dict[str, Any]:
        s = read_json(self.base / "state.json", {}) or {}
        s.setdefault("systems", {})
        return s

    def save(self, s: Dict[str, Any]) -> None:
        write_json(self.base / "state.json", s)

    def systems(self) -> List[str]:
        d = self.base / "sys"
        return sorted(x.name for x in d.iterdir() if VERSION.match(x.name) and x.is_dir()) if d.is_dir() else []

    def path(self, v: str) -> Path:
        if not VERSION.match(v):
            raise Stop(f"{v[:40]!r} isn't a STUMF OS version.")
        return self.base / "sys" / v

    def env(self) -> Dict[str, str]:
        return env_read(self.grub / "stumf-os.env")

    def set_env(self, **kw: Any) -> Dict[str, str]:
        with alone():
            d = {**self.env(), **{k if k.startswith("stumf_") else "stumf_" + k: v for k, v in kw.items()}}
            env_write(self.grub / "stumf-os.env", d)
        return self.env()

    def mark(self, v: str, **kw: Any) -> None:
        with alone():
            s = self.state()
            s["systems"].setdefault(v, {}).update(kw)
            self.save(s)

    # making and removing a system
    def kernel(self, v: str) -> str:
        """The newest kernel in that system that has everything it needs to start."""
        def key(p: Path) -> List[Any]:
            return [int(x) if x.isdigit() else x for x in re.findall(r"\d+|[a-z]+", p.name)]
        have = [p for p in (self.path(v) / "usr/lib/modules").glob("*") if (p / "vmlinuz").is_file() and (p / "initramfs.img").is_file()
                and (p / "initramfs.img").stat().st_size > 1_000_000]
        if not have:
            raise Stop(f"System {v} has no kernel that can start.")
        try:
            return max(have, key=key).name
        except TypeError:
            return max(have, key=lambda p: p.name).name

    def write_boot(self, v: str, extra: str = "") -> None:
        write_text(self.base / "boot" / f"{v}.cfg", version_cfg(v, self.kernel(v), self.uuid, extra))
        self.write_menu()

    def write_menu(self) -> None:
        e = self.env()
        named = {e.get("stumf_good"), e.get("stumf_prev")}
        more = [v for v in reversed(self.systems()) if v not in named and (self.base / "boot" / f"{v}.cfg").exists()]
        write_text(self.grub / "stumf-os.cfg", menu_cfg(self.uuid, more[:6]))

    def add_line(self) -> None:
        f = self.grub / "custom.cfg"
        old = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
        write_text(f, custom_cfg(old))

    def clone(self, src: str, dst: str) -> Path:
        a, b = self.path(src), self.path(dst)
        if b.exists():
            raise Stop(f"System {dst} already exists.")
        must("btrfs", "subvolume", "snapshot", a, b, why="A copy of the system couldn't be made")
        return b

    def remove(self, v: str) -> None:
        """Delete one of our own systems, never the running one, the good one or the one being tried."""
        e = self.env()
        if v in (e.get("stumf_good"), e.get("stumf_try"), running()):
            raise Stop(f"System {v} is in use, so it stays.")
        p = self.path(v)
        if p.exists():
            drop(p, f"The old system {v} couldn't be removed")
        (self.base / "boot" / f"{v}.cfg").unlink(missing_ok=True)
        with alone():
            s = self.state()
            s["systems"].pop(v, None)
            self.save(s)
        self.write_menu()

    def prune(self, keep: int) -> List[str]:
        """Old systems go, oldest first. Never the running, good, previous, tried, pinned or newest one."""
        e, s = self.env(), self.state()["systems"]
        must_stay = {running(), e.get("stumf_good"), e.get("stumf_prev"), e.get("stumf_try")} | {v for v, x in s.items() if x.get("pinned")}
        L, gone = self.systems(), []
        for v in list(L):
            if len(L) - len(gone) <= max(2, keep):
                break
            if v not in must_stay and v != L[-1]:
                self.remove(v)
                gone.append(v)
        return gone

    # trials
    def try_next(self, v: str) -> None:
        """Use v from the next start on, as a trial with two tries."""
        self.write_boot(v)
        self.mark(v, state="trial", since=int(time.time()))
        self.set_env(**{"try": v, "left": str(TRIES)})
        self.write_menu()

    def confirm(self, v: str) -> None:
        """v has proven itself: it is the good one now, and the old good one is the one to go back to."""
        e = self.env()
        old = e.get("stumf_good", "")
        self.set_env(good=v, prev=old if old and old != v else e.get("stumf_prev", ""), **{"try": "", "left": ""})
        self.mark(v, state="good", good_since=int(time.time()))
        self.write_menu()

    def give_up(self, v: str, why: str) -> None:
        self.set_env(**{"try": "", "left": ""})
        d = read_json(self.path(v) / "usr/lib/stumf-os/deployment.json", {}) or {}
        self.mark(v, state="failed", why=why[:500], failed=int(time.time()), layer=str(d.get("commit") or ""))
        self.write_menu()

    def go_back(self, v: str = "") -> str:
        """Start an earlier system from now on. It worked before, so it needs no trial."""
        e = self.env()
        v = v or e.get("stumf_prev", "")
        if not v or not self.path(v).exists():
            raise Stop("There's no earlier version to go back to.")
        if (self.state()["systems"].get(v) or {}).get("state") == "failed":
            raise Stop(f"System {v} failed its check, so it isn't a version to go back to.")
        self.write_boot(v)
        now = e.get("stumf_good", "")
        self.set_env(good=v, prev=now if now != v else e.get("stumf_prev", ""), **{"try": "", "left": ""})
        self.mark(v, state="good")
        self.write_menu()
        return v


def running() -> str:
    """The version this PC is running right now, or '' on anything that isn't STUMF OS."""
    try:
        m = re.search(r"(?:^|\s)stumfos=(\S+)", Path("/proc/cmdline").read_text())
    except OSError:
        m = None
    return m.group(1) if m else os.environ.get("STUMFOS_RUNNING", "")


PC: Dict[str, Any] = {}              # set only by the USB stick's repair step (live.pc): the installed system it was asked to repair


OPEN: Dict[str, int] = {}            # what this process has mounted, and how many of its jobs are using it
_door = threading.RLock()


@contextmanager
def alone() -> Iterator[None]:
    """Read, change and write back with nobody in between: the start check, an update and a button can all be at it at once."""
    RUN.mkdir(parents=True, exist_ok=True)
    with _door, open(RUN / "boot.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _open(where: Path, uuid: str, opts: str) -> None:
    """Every process has its own mounts, and lets go of them after the last job in it. With shared ones, whoever finished first
    took the drive away from the others: they saw a PC with no systems on it."""
    with _door:
        if not OPEN.get(str(where)):
            where.mkdir(parents=True, exist_ok=True)
            if not os.path.ismount(where):
                r = run("mount", "-o", opts, f"UUID={uuid}", where)
                if r.returncode and "noload" in opts and "rw" in run("findmnt", "-rno", "OPTIONS", "-S", f"UUID={uuid}").stdout.replace("\n", ",").split(","):
                    opts = "rw"      # only to look, but another job is already writing to it: the same drive can't be open both ways
                if r.returncode:
                    must("mount", "-o", opts, f"UUID={uuid}", where, why="The drive couldn't be opened")
        OPEN[str(where)] = OPEN.get(str(where), 0) + 1


def _close(where: Path) -> None:
    with _door:
        OPEN[str(where)] -= 1
        if not OPEN[str(where)]:
            del OPEN[str(where)]
            if not run("umount", where).returncode:
                where.rmdir()


@contextmanager
def disk(look: bool = False) -> Iterator[Disk]:
    """Mount what is needed, privately, and let go of it again. `look`: only to read, also from a drive that is locked (on the USB stick)."""
    i = PC or read_json(INSTALL)
    if not i or not i.get("btrfs_uuid"):
        raise Stop("This isn't an installed STUMF OS.")
    me = f"{os.getpid()}-{i['btrfs_uuid'][:8]}"
    top, bootp = RUN / f"top-{me}", RUN / f"boot-{me}"
    mounted = []
    try:
        locked = look and "rd.live.image" in Path("/proc/cmdline").read_text()
        for where, dev, opts in ((top, i["btrfs_uuid"], "subvolid=5" + (",ro,rescue=nologreplay" if locked else "")), (bootp, i.get("boot_uuid") or "", "ro,noload" if locked else "rw")):
            if dev:
                _open(where, dev, opts)
                mounted.append(where)
        grub = (bootp if i.get("boot_uuid") else top / i.get("boot_path", "root/boot")) / i.get("grub_dir", "grub2")
        if not grub.is_dir():
            raise Stop("Fedora's startup folder isn't where it was when STUMF OS was installed.")
        yield Disk(top, grub, i["btrfs_uuid"])
    finally:
        os.sync()
        for where in reversed(mounted):
            _close(where)


def free_space(p: Any) -> int:
    return shutil.disk_usage(p).free


def new_version(fedora: str, tag: str = "", now: Optional[float] = None) -> str:
    return f"f{fedora}-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime(now)) + (f"-{tag}" if tag else "")
