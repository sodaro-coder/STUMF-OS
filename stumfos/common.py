"""Paths, small tools, the history log. Everything else in this package builds on this file."""
from __future__ import annotations

import fcntl
import json
import os
import re
import stat
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

ROOT = Path(os.environ.get("STUMFOS_ROOT", "/"))                  # tests point this at a folder
LIB = Path(os.environ.get("STUMFOS_LIB", "/usr/lib/stumf-os"))
ETC = ROOT / "etc/stumf-os"
VAR = Path(os.environ.get("STUMFOS_VAR", str(ROOT / "var/lib/stumf-os")))
RUN = Path(os.environ.get("STUMFOS_RUN", "/run/stumf-os"))
INSTALL = ETC / "install.json"            # written once by the installer: the disk, the user, where Fedora's startup folder is
SETTINGS = ETC / "settings.json"
DEPLOYMENT = LIB / "deployment.json"      # which build this is; part of the system itself, never edited while it runs
HISTORY = VAR / "history.jsonl"

DEFAULTS: Dict[str, Any] = {
    "auto_v3": True,             # STUMF V3 updates install by themselves
    "auto_os": True,             # Fedora updates are prepared by themselves and used from the next start
    "channel": "stable",         # "stable" or "experimental"
    "quiet_from": 1, "quiet_to": 6,       # the hours for heavy work (tests, building the next system)
    "max_temp": 78,              # no heavy work above this many degrees
    "keep_systems": 3,           # systems kept to go back to (the running one, the last good one, the next one)
    "home_snapshots": True,      # hourly copies of the home folder that cost almost no room, to undo a delete
    "tailscale_server": "",      # only for an owner who runs his own sign-in server for Tailscale; empty is Tailscale's own
    "fedora_default": True,      # the PC starts the old Fedora unless STUMF OS is picked
}


class Stop(Exception):
    """A plain reason to stop, in words the owner can read. Whoever catches it has already put things back or does so first."""


def redact(t: Any) -> str:
    """Nothing that looks like a key, a password in an address or a token ever reaches a log or a screen."""
    t = re.sub(r"//[^/@\s]+@", "//", str(t))
    return re.sub(r"\b(gh[pousr]_|github_pat_|gsk_|sk-|AIza|hf_|nvapi-|tskey-)[A-Za-z0-9_-]{6,}", r"\1…", t)


def run(*cmd: Any, timeout: float = 600, env: Optional[Dict[str, str]] = None, cwd: Any = None, stdin: Any = subprocess.DEVNULL,
        input: Optional[str] = None) -> "subprocess.CompletedProcess[str]":
    """Run a command and never raise: a missing program is code 127, one that hangs is 124."""
    c = [str(x) for x in cmd]
    kw: Dict[str, Any] = {"input": input} if input is not None else {"stdin": stdin}
    try:
        return subprocess.run(c, capture_output=True, text=True, errors="replace", timeout=timeout, cwd=cwd, env={**os.environ, **(env or {})}, **kw)
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return subprocess.CompletedProcess(c, 124, out, f"it took longer than {int(timeout)} seconds")
    except OSError as e:
        return subprocess.CompletedProcess(c, 127, "", str(e))


def must(*cmd: Any, why: str, **kw: Any) -> str:
    """Run a command that has to work; `why` is what the owner reads when it doesn't."""
    r = run(*cmd, **kw)
    if r.returncode:
        raise Stop(f"{why} ({redact((r.stderr or r.stdout).strip()[-400:]) or 'code ' + str(r.returncode)})")
    return r.stdout


def drop(p: Path, why: str) -> None:
    """Delete a btrfs folder (subvolume) with the ones inside it: systemd makes some of its own in /var. The drive is open at its top."""
    top = next((q for q in p.parents if os.path.ismount(q)), None)
    inner: List[str] = []
    if top:
        rel = str(p.relative_to(top)) + "/"
        inner = [x for x in (ln.split(" path ", 1)[1] for ln in run("btrfs", "subvolume", "list", top).stdout.splitlines() if " path " in ln) if x.startswith(rel)]
    for q in [*(top / x for x in sorted(inner, key=len, reverse=True) if top), p]:
        run("btrfs", "property", "set", "-ts", q, "ro", "false")
        must("btrfs", "subvolume", "delete", q, why=why)


def cannot_read(root: Path) -> List[str]:
    """Every file of one system read from the drive itself, not from memory. -> the ones it can't give back. (The drive's own count of errors
    can't tell this: it also grows when something else on it, damaged long ago, is read again.)"""
    os.sync()
    try:
        Path("/proc/sys/vm/drop_caches").write_text("1")
    except OSError:
        pass
    bad, dev = [], os.lstat(root).st_dev

    def lost(e: OSError) -> None:
        bad.append(str(e.filename))
    for d, dirs, names in os.walk(root, onerror=lost):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x)) and os.lstat(os.path.join(d, x)).st_dev == dev]
        for f in names:
            p = os.path.join(d, f)
            try:
                if stat.S_ISREG(os.lstat(p).st_mode):
                    with open(p, "rb", buffering=0) as o:
                        while o.read(1 << 20):
                            pass
            except OSError as e:
                if e.errno == 5:
                    bad.append(p)
    return [os.path.relpath(x, root) for x in bad]


def put(src: Any, dst: Any, why: str, fresh: bool = False, as_root: bool = False, only_new: bool = False) -> None:
    """Copy a file or a whole folder onto another place with everything it carries. `fresh`: what is there now goes first. `as_root`: the files
    belong to the system, whoever they belonged to, and a folder that is there already keeps its own owner and rights. `only_new`: nothing that
    exists is touched. (Not rsync: SELinux gives that program a corner of its own, where it may not read the accounts.)"""
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if fresh and os.path.lexists(dst):
        must("rm", "-rf", "--", dst, why=why)
    if as_root:
        dst.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["bash", "-c", 'set -o pipefail; tar -C "$1" --owner=0 --group=0 --exclude=__pycache__ -cf - . | tar -C "$2" --no-overwrite-dir -xpf -', "put", str(src), str(dst)], capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise Stop(f"{why} ({r.stderr.strip()[-300:]})")
        return
    must("cp", "-a", *(["--update=none"] if only_new else ["--remove-destination"]), "-T", src, dst, why=why, timeout=3600)


def read_json(f: Any, default: Any = None) -> Any:
    try:
        return json.loads(Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_text(f: Any, text: str, mode: int = 0o644) -> None:
    """Whole file or nothing: written beside, flushed to the drive, then renamed over the old one."""
    f = Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_name(f".{f.name}.{os.getpid()}.new")
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as o:
        o.write(text)
        o.flush()
        os.fsync(o.fileno())
    os.chmod(t, mode)
    os.replace(t, f)
    d = os.open(f.parent, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


def write_json(f: Any, data: Any, mode: int = 0o644) -> None:
    write_text(f, json.dumps(data, indent=1, sort_keys=True) + "\n", mode)


def settings() -> Dict[str, Any]:
    got = read_json(SETTINGS, {})
    return {**DEFAULTS, **{k: v for k, v in (got if isinstance(got, dict) else {}).items() if k in DEFAULTS and type(v) is type(DEFAULTS[k])}}


def set_setting(key: str, value: Any) -> Dict[str, Any]:
    if key not in DEFAULTS:
        raise Stop(f"There is no setting called {key}.")
    d = DEFAULTS[key]
    if isinstance(d, bool):
        value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "on", "yes")
    elif isinstance(d, int):
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise Stop(f"{key} has to be a number.") from None
        lo, hi = {"quiet_from": (0, 23), "quiet_to": (0, 23), "max_temp": (60, 95), "keep_systems": (2, 6)}[key]
        value = max(lo, min(hi, value))
    if key == "channel" and value not in ("stable", "experimental"):
        raise Stop("The channel is stable or experimental.")
    s = {**(read_json(SETTINGS, {}) or {}), key: value}
    write_json(SETTINGS, s)
    return settings()


def note(kind: str, title: str, ok: Optional[bool] = True, detail: str = "", **more: Any) -> Dict[str, Any]:
    """One line in the history the Update Center and the Engineering Center show. ok=None means it was only started or seen."""
    e = {"t": int(time.time()), "kind": kind, "title": redact(title)[:300], "ok": ok, "detail": redact(detail)[:4000], **more}
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with open(HISTORY, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(e) + "\n")
    try:
        if HISTORY.stat().st_size > 4_000_000:
            keep = HISTORY.read_text(encoding="utf-8").splitlines()[-4000:]
            write_text(HISTORY, "\n".join(keep) + "\n")
    except OSError:
        pass
    return e


def history(n: int = 100, kinds: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Newest first. A line a power cut tore in half is skipped, not fatal."""
    out: List[Dict[str, Any]] = []
    try:
        lines = HISTORY.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for ln in reversed(lines):
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and (not kinds or e.get("kind") in kinds):
            out.append(e)
            if len(out) >= n:
                break
    return out


@contextmanager
def only_one(name: str) -> Iterator[None]:
    """One update, install or clean-up at a time. The lock goes away with the process, so a crash never leaves it stuck."""
    RUN.mkdir(parents=True, exist_ok=True)
    f = open(RUN / f"{name}.lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise Stop("Another update is already running.") from None
    try:
        yield
    finally:
        f.close()


def temperature() -> Optional[float]:
    """The hottest processor sensor, or None where there is none (a virtual machine)."""
    best: Optional[float] = None
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            name = (h / "name").read_text().strip()
        except OSError:
            continue
        if name not in ("coretemp", "k10temp", "zenpower", "acpitz", "cpu_thermal"):
            continue
        for t in h.glob("temp*_input"):
            try:
                v = int(t.read_text()) / 1000
            except (OSError, ValueError):
                continue
            if 0 < v < 130 and (best is None or v > best):
                best = v
    return best


def memory() -> Dict[str, int]:
    d = {}
    for ln in Path("/proc/meminfo").read_text().splitlines():
        k, _, v = ln.partition(":")
        d[k] = int(v.split()[0]) // 1024
    return {"total": d.get("MemTotal", 0), "available": d.get("MemAvailable", 0), "used": d.get("MemTotal", 0) - d.get("MemAvailable", 0)}


def charger(at: Path = Path("/sys/class/power_supply")) -> Optional[bool]:
    """Is the charger in? None on a PC without a battery."""
    try:
        bat = [(b / "status").read_text().strip() for b in at.glob("BAT*")]
    except OSError:
        bat = []
    return None if not bat else "Discharging" not in bat


def visitor() -> bool:
    """A PC STUMF OS was put on alone (whole.py): it isn't the one STUMF lives on, and may be off most of the day."""
    return bool((read_json(INSTALL, {}) or {}).get("whole"))


def good_time_for_heavy_work(s: Optional[Dict[str, Any]] = None, now: Optional[time.struct_time] = None, temp: Any = "read") -> str:
    """'' when tests and builds may run, else the plain reason they wait."""
    s = s or settings()
    h = (now or time.localtime()).tm_hour
    a, b = s["quiet_from"], s["quiet_to"]
    inside = a <= h < b if a < b else (h >= a or h < b)
    t = temperature() if temp == "read" else temp
    if t is not None and t >= s["max_temp"]:
        return f"The PC is at {t:.0f}°, so heavy work waits until it's under {s['max_temp']}°."
    if not inside and visitor():             # a laptop is off at night: for it, a quiet moment with the charger in is the time
        plug = charger()
        if plug is not None:
            return "" if plug and os.getloadavg()[1] < 1.5 else "The system update waits for a quiet moment with the charger in."
    if not inside:
        return f"Heavy work waits for the quiet hours ({a}:00 to {b}:00)."
    return ""
