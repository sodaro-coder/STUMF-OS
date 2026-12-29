"""stumf-osd: the one part of STUMF OS that runs as administrator for STUMF. It listens on a socket only the owner's account can open,
does the jobs in JOBS and nothing else, keeps a log of every one, and works without any AI.

One line of JSON in, one line out. `run` also takes the caller's three streams, so a command's output goes straight back to him."""
from __future__ import annotations

import grp
import json
import os
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from . import policy
from .unit import service
from .common import INSTALL, RUN, VAR, Stop, memory, read_json, redact, run, settings, temperature

SOCK = RUN / "osd.sock"
AUDIT = VAR / "audit.jsonl"
STOP_FLAG = RUN / "stumf-stopped"          # the emergency stop: while it exists nothing here runs for STUMF
_lock, _looking = threading.Lock(), threading.Lock()


def owner_uid() -> int:
    return int((read_json(INSTALL, {}) or {}).get("uid") or 1000)


def audit(uid: int, job: str, what: str, verdict: str, code: Any = None) -> None:
    e = {"t": round(time.time(), 1), "uid": uid, "job": job, "what": redact(what)[:600], "verdict": verdict, "code": code}
    with _lock:
        AUDIT.parent.mkdir(parents=True, exist_ok=True)
        with open(AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps(e) + "\n")
        os.chmod(AUDIT, 0o644)
        if AUDIT.stat().st_size > 8_000_000:
            AUDIT.replace(AUDIT.with_suffix(".old"))
    print(f"{job}: {redact(what)[:200]} -> {verdict}{'' if code is None else f' ({code})'}", flush=True)


def job_ping(_uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    return {"ok": True}


def job_status(_uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    from .manager import status
    return {"ok": True, **status(), "memory": memory(), "temp": temperature(), "stopped": STOP_FLAG.exists(), "settings": settings()}


def job_judge(_uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    v, why = policy.judge([str(x) for x in d.get("argv") or []])
    return {"ok": True, "verdict": v, "why": why}


def job_run(uid: int, d: Dict[str, Any], fds: List[int]) -> Dict[str, Any]:
    argv = [str(x) for x in d.get("argv") or []]
    verdict, why = policy.judge(argv)
    what = " ".join(argv)
    if verdict == "ask":
        audit(uid, "run", what, "needs the owner")
        return {"ok": False, "ask": why}
    if STOP_FLAG.exists() and d.get("who") != "owner":
        audit(uid, "run", what, "refused: STUMF is stopped")
        return {"ok": False, "error": "STUMF is stopped. The owner starts him again from the desktop."}
    import pwd
    home = pwd.getpwuid(owner_uid()).pw_dir
    cwd = str(d.get("cwd") or "/")
    box: List[str] = []
    cmd = argv
    if verdict == "free":
        prog = os.path.basename(argv[0])
        cmd = ["/usr/bin/stumf-os", "dnf", *argv[1:]] if prog in ("dnf", "dnf5", "yum") else argv
        env = {"PATH": "/usr/local/sbin:/usr/sbin:/usr/bin", "HOME": "/root", "LANG": "C.UTF-8", "SYSTEMD_PAGER": "cat", "TERM": "dumb"}
    else:
        from . import snapshots
        try:
            snapshots.before_change()
        except Stop as e:
            return {"ok": False, "error": f"No undo point could be made, so it wasn't run. {e}"}
        box = ["--service-type=exec", *policy.box(home, cwd)]
        env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin", "LANG": "C.UTF-8"}
    cap = len(fds) < 3
    long = float(d.get("timeout") or (1800 if cap else 3600))
    try:
        if box:
            from .unit import service
            r = service(box, argv, None if cap else fds, timeout=long, env=env)
        elif cap:
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", env=env, timeout=long, cwd="/")
        else:
            r = subprocess.CompletedProcess(cmd, subprocess.Popen(cmd, stdin=fds[0], stdout=fds[1], stderr=fds[2], env=env, cwd="/").wait(timeout=long))
        out = {"code": r.returncode, **({"out": r.stdout[-20000:], "err": r.stderr[-6000:]} if cap else {})}
    except subprocess.TimeoutExpired:
        out = {"code": 124, "err": "It took too long and was stopped."}
    except OSError as e:
        out = {"code": 127, "err": f"{argv[0]}: {e.strerror}"}
    audit(uid, "run", what, verdict, out["code"])
    return {"ok": out["code"] == 0, "verdict": verdict, **out}


def job_stop(uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """The emergency stop's root half: STUMF's admin jobs end now, and no new one starts until the owner lets him go on."""
    STOP_FLAG.touch()
    r = run("systemctl", "list-units", "run-*.service", "--no-legend", "--plain")
    for ln in r.stdout.splitlines():
        if ln.split():
            run("systemctl", "stop", ln.split()[0], timeout=20)
    audit(uid, "stop", "emergency stop", "done")
    return {"ok": True, "stopped": True}


def job_go(uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    STOP_FLAG.unlink(missing_ok=True)
    audit(uid, "go", "STUMF may work again", "done")
    return {"ok": True, "stopped": False}


def _cli(*words: str) -> Callable[[int, Dict[str, Any], List[int]], Dict[str, Any]]:
    """A job that is one of our own fixed commands, run in the background so the screen never waits for it."""
    def go(uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
        r = run("systemd-run", "--quiet", "--collect", "--no-block", f"--unit=stumf-os-{words[0]}-now", "/usr/bin/stumf-os", *words)
        audit(uid, " ".join(words), "", "started" if r.returncode == 0 else "already running")
        return {"ok": r.returncode == 0, "started": r.returncode == 0, "error": "" if r.returncode == 0 else "That is already running."}
    return go


def job_setting(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    from .common import set_setting
    if d.get("key") == "fedora_default" and (read_json(INSTALL, {}) or {}).get("only"):
        return {"ok": False, "error": "STUMF OS is the only system on this PC, so it's always the one that starts."}
    s = set_setting(str(d.get("key")), d.get("value"))
    if d.get("key") == "fedora_default":
        from . import boot
        with boot.disk() as k:
            k.set_env(default="" if s["fedora_default"] else "1")
    audit(uid, "setting", f"{d.get('key')}={d.get('value')}", "done")
    return {"ok": True, "settings": s}


def job_back(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    from . import boot
    from .common import note
    with boot.disk() as k:
        v = k.go_back(str(d.get("version") or ""))
    note("os", f"From the next start the PC uses STUMF OS {v} again.", True)
    audit(uid, "back", v, "done")
    return {"ok": True, "version": v, "restart": True}


def job_next(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """Restart into the old Fedora (or back into STUMF OS) once."""
    from . import boot
    if d.get("to") == "fedora" and (read_json(INSTALL, {}) or {}).get("only"):
        return {"ok": False, "error": "The old Fedora isn't on this PC any more."}
    to = "fedora" if d.get("to") == "fedora" else "stumf"
    with boot.disk() as k:
        k.set_env(next=to)
    audit(uid, "next start", to, "done")
    run("systemctl", "reboot")
    return {"ok": True}


def job_older(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """Older versions of one of the owner's own files, from the undo points."""
    from . import snapshots
    return {"ok": True, "items": snapshots.find(str(d.get("path") or ""))}


def job_bring(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    from . import snapshots
    out = snapshots.restore(str(d.get("id") or ""), str(d.get("path") or ""), uid)
    audit(uid, "bring back", out, "done")
    return {"ok": True, "path": out}


def job_space(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """What could be removed, and how a clean-up is going. Looking only: starting one needs the owner's password for this PC, so it isn't a
    job here at all (`sudo stumf-os space confirm`, from STUMF's desktop on the PC itself)."""
    from . import space
    out: Dict[str, Any] = {"ok": True, "gate": space.gate(), "state": {k: v for k, v in (read_json(space.STATE, {}) or {}).items() if k not in ("systems", "extra", "accept")}}
    if d.get("look"):
        extra = [str(x)[:1000] for x in d.get("extra") or []][:200]
        with _looking:
            r = service(["-p", "Nice=10", "-p", "CPUWeight=40"], ["/usr/bin/stumf-os", "space", "look", *extra], timeout=1800)
        try:
            out["look"] = json.loads(r.stdout)
        except ValueError:
            return {"ok": False, "error": "The drive couldn't be looked at: " + (r.stderr.strip()[-300:] or "no answer")}
        audit(uid, "space", "look", "done")
    elif d.get("last"):
        out["look"] = read_json(space.LOOK, None)
    return out


def job_load(uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """On a stick only: look again for STUMF V3's zip and load him."""
    from . import live
    why = live.load()
    audit(uid, "load", "", why or "loaded")
    return {"ok": not why, "error": why}


def job_carry(_uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """What came along at the install, line by line: names and numbers only."""
    from . import carry
    return {"ok": True, "carry": carry.state()}


def job_tailscale(uid: int, _d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """On a laptop that shows the owner's STUMF at home: Tailscale runs, and he signs in and out of it himself."""
    from . import home
    if not home.may():
        return {"ok": False, "error": "This is for a laptop that shows your STUMF at home."}
    r = home.ready()
    audit(uid, "tailscale", "ready for his sign-in", "done" if not r else "failed", r)
    return {"ok": not r, "error": "" if not r else "Its service didn't start."}


def job_tune(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """PC Doctor's presets (tune.py): only the settings it knows, only to values it knows, and always the way back."""
    from . import tune
    if d.get("do") == "apply":
        own = d.get("own") if isinstance(d.get("own"), dict) else {}
        with _looking:
            r = tune.apply(str(d.get("preset") or ""), own)
        audit(uid, "tune", r["preset"], "done")
        return {"ok": True, **r}
    return {"ok": True, **tune.state()}


def job_device(uid: int, d: Dict[str, Any], _fds: List[int]) -> Dict[str, Any]:
    """What this PC is for, and that its first start is done (device.py)."""
    from . import device
    r = device.job(uid, d)
    audit(uid, "device", " ".join(f"{k}={d[k]}" for k in ("mode", "said") if k in d) or "its own number", "done" if r["ok"] else "refused")
    return r


JOBS: Dict[str, Callable[[int, Dict[str, Any], List[int]], Dict[str, Any]]] = {
    "ping": job_ping, "status": job_status, "judge": job_judge, "run": job_run, "stop": job_stop, "go": job_go, "setting": job_setting, "back": job_back,
    "next": job_next, "space": job_space, "older": job_older, "bring": job_bring, "update": _cli("update", "--now"), "check": _cli("update", "--look"), "look": _cli("update", "--look"), "update-os": _cli("update", "--now", "--os-only"),
    "update-v3": _cli("update", "--now", "--v3-only"), "v3-undo": _cli("v3", "undo"), "load": job_load, "carry": job_carry, "tailscale": job_tailscale, "tune": job_tune, "device": job_device, "snapshot": _cli("snapshot"), "bench": _cli("bench"), "audit": _cli("security"),
}


def handle(c: socket.socket) -> None:
    fds: List[int] = []
    try:
        _pid, uid, _gid = struct.unpack("3i", c.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid not in (0, owner_uid()):
            c.sendall(b'{"error": "not allowed"}\n')
            return
        c.settimeout(30)
        buf, got, _f, _a = socket.recv_fds(c, 65536, 3)
        fds = list(got)
        while buf and not buf.endswith(b"\n") and len(buf) < 262144:
            x = c.recv(65536)
            if not x:
                break
            buf += x
        c.settimeout(None)
        try:
            d = json.loads(buf)
            fn = JOBS[str(d["job"])]
        except (ValueError, KeyError, TypeError):
            c.sendall(b'{"error": "no such job"}\n')
            return
        try:
            out = fn(uid, d, fds)
        except Stop as e:
            out = {"ok": False, "error": str(e)}
        except Exception as e:
            print(f"{d.get('job')}: {type(e).__name__}: {e}", flush=True)
            out = {"ok": False, "error": f"The admin helper hit a fault ({type(e).__name__})."}
        c.sendall((json.dumps(out) + "\n").encode())
    except OSError:
        pass
    finally:
        for f in fds:
            os.close(f)
        c.close()


def ready() -> None:
    n = os.environ.get("NOTIFY_SOCKET")
    if n:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect("\0" + n[1:] if n[0] == "@" else n)
            s.sendall(b"READY=1")


def main() -> int:
    RUN.mkdir(parents=True, exist_ok=True)
    Path(SOCK).unlink(missing_ok=True)
    s = socket.socket(socket.AF_UNIX)
    old = os.umask(0o117)
    s.bind(str(SOCK))
    os.umask(old)
    try:
        os.chown(SOCK, 0, grp.getgrnam("stumf-owner").gr_gid)
    except (KeyError, PermissionError):
        pass
    s.listen(16)
    ready()
    from . import tune
    threading.Thread(target=tune.again, daemon=True).start()
    while True:
        c, _ = s.accept()
        threading.Thread(target=handle, args=(c,), daemon=True).start()


def ask(job: str, timeout: float = 60, fds: Any = None, **d: Any) -> Dict[str, Any]:
    """The other end: used by the command line, the sudo stand-in and STUMF's desktop."""
    try:
        with socket.socket(socket.AF_UNIX) as c:
            c.settimeout(timeout)
            c.connect(str(SOCK))
            raw = (json.dumps({"job": job, **d}) + "\n").encode()
            if fds:
                socket.send_fds(c, [raw], list(fds))
            else:
                c.sendall(raw)
            buf = b""
            while not buf.endswith(b"\n"):
                x = c.recv(65536)
                if not x:
                    break
                buf += x
            return json.loads(buf or b'{"error": "no answer"}')
    except (OSError, ValueError) as e:
        return {"error": f"The admin helper isn't answering ({e}).", "offline": True}
