"""Is this start of STUMF OS good? A version on trial is kept only when every important check passes, and the reason is written down
when one doesn't. Checks look at real things: services that answer, a screen that is up, STUMF replying, his data opening."""
from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import socket
import sqlite3
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import boot
from .common import INSTALL, VAR, Stop, note, read_json, run, temperature, write_json

LAST = VAR / "health.json"
Check = Tuple[str, bool, Callable[[], str]]       # name, important, function -> "" when fine, else the plain problem


def owner() -> Optional[pwd.struct_passwd]:
    i = read_json(INSTALL, {}) or {}
    try:
        return pwd.getpwnam(i["user"]) if i.get("user") else None
    except KeyError:
        return None


def as_owner(*cmd: str, timeout: float = 60) -> Any:
    """Run something in the owner's own session (his services live there, not in the system's)."""
    o = owner()
    if o is None:
        return run("false")
    if os.geteuid() == o.pw_uid:
        return run(*cmd, timeout=timeout)
    return run("runuser", "-u", o.pw_name, "--", "env", f"XDG_RUNTIME_DIR=/run/user/{o.pw_uid}", f"HOME={o.pw_dir}", *cmd, timeout=timeout)


def failed_units() -> List[str]:
    r = run("systemctl", "list-units", "--state=failed", "--no-legend", "--plain")
    return [ln.split()[0] for ln in r.stdout.splitlines() if ln.strip()]


def stumf_port() -> int:
    o = owner()
    c = read_json(Path(o.pw_dir) / ".stumf/config.json", {}) if o else {}
    try:
        return int((c or {}).get("port") or 8888)
    except (TypeError, ValueError):
        return 8888


def stumf_says(path: str = "/api/auth/status", timeout: float = 8) -> Any:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{stumf_port()}{path}", timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


def _drive() -> str:
    """Can the drive read STUMF OS itself? Only its own folder counts: a file that was damaged long before says nothing about this version."""
    n = run("btrfs", "inspect-internal", "rootid", "/").stdout.strip()
    L = {m.group(1) for m in re.finditer(rf"csum failed root {n} ino (\d+)", run("journalctl", "-k", "-b", "--no-pager", "-o", "cat").stdout)} if n.isdigit() else set()
    return f"The drive can't read {len(L)} files of STUMF OS itself." if L else ""


def _writable() -> str:
    for d in ("/var/lib/stumf-os", "/etc/stumf-os"):
        try:
            f = Path(d) / ".write-test"
            f.write_text("x")
            f.unlink()
        except OSError as e:
            return f"Can't write to {d}: {e.strerror}."
    return ""


def _sealed() -> str:
    try:
        f = Path("/usr/.write-test")
        f.write_text("x")
        f.unlink()
        return "The system files aren't locked."
    except OSError:
        return ""


def _network() -> str:
    r = run("nmcli", "-t", "-f", "STATE", "general")
    return "" if r.returncode == 0 else "The network service isn't answering."


def _login() -> str:
    r = run("systemctl", "is-active", "greetd")
    return "" if r.stdout.strip() == "active" else "The login screen isn't running."


def _helper() -> str:
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(10)
            s.connect("/run/stumf-os/osd.sock")
            s.sendall(b'{"job":"ping"}\n')
            return "" if b'"ok": true' in s.recv(4096) else "The admin helper gives wrong answers."
    except OSError as e:
        return f"The admin helper isn't answering ({e.strerror or e})."


def _home() -> str:
    o = owner()
    if o is None:
        return "The owner's account isn't on this system."
    if not Path(o.pw_dir).is_dir() or os.stat(o.pw_dir).st_uid != o.pw_uid:
        return "The owner's home folder isn't there."
    return ""


def _data() -> str:
    """STUMF's settings and main databases open. Read only: a check never changes his data."""
    o = owner()
    d = Path(o.pw_dir) / ".stumf" if o else Path("/nonexistent")
    if not d.is_dir():
        return ""                                     # a fresh PC: STUMF makes his folder himself
    c = d / "config.json"
    if c.exists() and read_json(c) is None:
        return "STUMF's settings file can't be read."
    for n in ("facts.db", "memory_v3.db", "tasks.db"):
        f = d / n
        if f.exists() and f.stat().st_size:
            try:
                q = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=5)
                try:
                    q.execute("select count(*) from sqlite_master").fetchone()
                finally:
                    q.close()
            except sqlite3.Error as e:
                return f"STUMF's {n} doesn't open ({e})."
    return ""


def stumf_runs() -> str:
    """The process STUMF runs in, or "". One that stays the same is still starting (a slow drive, a lot of records), not falling over."""
    n = as_owner("systemctl", "--user", "show", "-p", "MainPID", "--value", "stumf.service", timeout=15).stdout.strip()
    return "" if n in ("", "0") else n


def _stumf() -> str:
    i, o = read_json(INSTALL, {}) or {}, owner()
    if not i.get("v3") or (i.get("whole") and o and (Path(o.pw_dir) / ".local/share/stumf-home/on").exists()):     # he runs on the PC at home, which may be off
        return ""
    t0, first = time.time(), stumf_runs()
    while time.time() - t0 < 900:
        if isinstance(stumf_says(), dict):
            return ""
        if time.time() - t0 > 420 and (not first or stumf_runs() != first):
            return "STUMF didn't answer within 7 minutes."
        time.sleep(5)
        first = first or stumf_runs()
    return "STUMF didn't answer within 15 minutes."


CHECKS: List[Check] = [
    ("drive", True, _drive), ("writing", True, _writable), ("locked system", True, _sealed), ("home folder", True, _home),
    ("network service", True, _network), ("login screen", True, _login), ("admin helper", True, _helper),
    ("STUMF's data", True, _data), ("STUMF", True, _stumf),
]


def look(checks: Optional[List[Check]] = None) -> Dict[str, Any]:
    out = []
    for name, important, fn in checks or CHECKS:
        t = time.time()
        try:
            why = fn()
        except Exception as e:                       # a check that breaks is a failed check, not a crash
            why = f"The check itself failed: {type(e).__name__}: {e}"
        out.append({"name": name, "ok": not why, "important": important, "why": why, "s": round(time.time() - t, 1)})
    bad = [x for x in out if not x["ok"]]
    return {"t": int(time.time()), "ok": not any(x["important"] for x in bad), "checks": out, "failed_units": failed_units(),
            "temp": temperature(), "running": boot.running()}


def not_its_fault(r: Dict[str, Any], before: Dict[str, Any], good: str) -> Dict[str, Any]:
    """What was already wrong on the version in use says nothing against a new one (2026-12-25: the owner's PC went back from every new version). Only
    the same check with the same reason, seen at the last start of exactly that version, is let through; it stays in the report."""
    if not good or before.get("running") != good:
        return r
    same = lambda t: re.sub(r"\d+", "#", str(t or ""))  # noqa: E731
    old = {(x.get("name"), same(x.get("why"))) for x in before.get("checks") or [] if not x.get("ok")}
    out = [{**x, "important": False, "known": good} if not x["ok"] and x["important"] and (x["name"], same(x["why"])) in old else x for x in r["checks"]]
    return {**r, "checks": out, "ok": not any(x["important"] and not x["ok"] for x in out)}


def somebody_works_here() -> bool:
    """Is the owner logged in at the screen? Then the PC is never restarted under his hands."""
    o = owner()
    for ln in run("loginctl", "list-sessions", "--no-legend").stdout.splitlines() if o else ():
        n = ln.split()[0] if ln.split() else ""
        x = dict(i.split("=", 1) for i in run("loginctl", "show-session", n, "-p", "User", "-p", "Class", "-p", "Seat", "-p", "State").stdout.splitlines() if "=" in i) if n else {}
        if x.get("User") == str(o.pw_uid) and x.get("Class") == "user" and x.get("Seat") and x.get("State") in ("active", "online"):
            return True
    return False


def check_start() -> int:
    """Runs once per start. A trial that passes becomes the good version; one that fails restarts into the good one."""
    v = boot.running()
    before, r = read_json(LAST, {}) or {}, look()
    try:
        with boot.disk() as d:
            e = d.env()
        if e.get("stumf_try") == v:
            r = not_its_fault(r, before, e.get("stumf_good", ""))
    except Stop:
        pass
    write_json(LAST, r)
    from . import space
    space.count_start(r["ok"])
    why = " ".join(x["why"] for x in r["checks"] if not x["ok"] and x["important"])
    with boot.disk() as d:
        e = d.env()
        trying = e.get("stumf_try", "")
        if trying and trying != v:
            # the new version didn't come up (its tries ran out) and the menu brought the good one back
            d.give_up(trying, "It didn't start, so the PC went back to the version before.")
            note("os", f"STUMF OS {trying} didn't start. The PC went back to {v} by itself.", False)
            notify("The new STUMF OS version didn't start, so the PC went back to the one before. Everything still works.")
        elif trying == v:
            if r["ok"]:
                d.confirm(v)
                note("os", f"STUMF OS {v} started and passed its checks. It's the version in use now.", True)
            else:
                d.give_up(v, why)
                note("os", f"STUMF OS {v} started but failed a check, so the PC goes back to the version before.", False, why)
                if e.get("stumf_good") and e["stumf_good"] != v:
                    d.set_env(next="stumf")                      # back into the good STUMF OS, not into the old Fedora
                    if somebody_works_here():                    # 2026-12-25: "beelink restarted and now i cant get into stumf os"
                        notify(f"This new STUMF OS version failed a check: {why} The next restart goes back to the version before. Restart when it suits you.")
                    else:
                        run("systemctl", "reboot")
                    return 1
        elif not e.get("stumf_good"):
            d.confirm(v)
        else:
            d.mark(v, last_start=int(time.time()), last_ok=r["ok"])
            if not r["ok"]:
                note("health", "This start has a problem.", False, why)
    if r["ok"] and not (read_json(INSTALL, {}) or {}).get("v3_later"):
        came_along()
    space.after_start(r["ok"])
    return 0 if r["ok"] else 1


def came_along() -> bool:
    """After a good start: everything of STUMF that was there before the install, checked one by one. True when all of it matches (or this
    PC has no list). Until it does, it's looked at again at every start and nothing is erased."""
    from . import carry
    o = owner()
    if o is None or carry.state().get("ok"):
        return True
    res = carry.after(Path(o.pw_dir))
    if res is None:
        return True
    n = len(res["differ"])
    note("carry", f"Everything of STUMF came along: {res['checked']} things checked, all the same." if res["ok"] else f"{n} of STUMF's things aren't as they were before the install.", res["ok"],
         "" if res["ok"] else "; ".join(f"{x['name']}: {x['why']}" for x in res["differ"][:12]))
    notify("Every key and all of STUMF's data came along." if res["ok"] else f"{n} of STUMF's things aren't as they were. Nothing old was erased. See What came along.")
    return bool(res["ok"])


def notify(text: str) -> None:
    """A line on the owner's screen. Missing the message is never an error."""
    if shutil.which("notify-send"):
        as_owner("env", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{getattr(owner(), 'pw_uid', 1000)}/bus", "notify-send", "-a", "STUMF OS", "STUMF OS", text, timeout=10)
