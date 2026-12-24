"""Run a command as a service of its own (a box, a limit, other folders) and pass its words on as they come.

`systemd-run --pipe` hands its caller's pipes to systemd over the system bus, and Fedora's SELinux rules refuse that to every caller that is
a service itself. So the words go through three named pipes in systemd's own folder instead: systemd opens them, and nothing is loosened."""
from __future__ import annotations

import os
import select
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .common import ROOT

AT = ROOT / "run/systemd"


def _pour(src: int, to: Path, over: threading.Event) -> None:
    """The asker's input, until it ends or the job does."""
    out = -1
    try:
        while out < 0 and not over.is_set():
            try:
                out = os.open(to, os.O_WRONLY | os.O_NONBLOCK)       # works once the job has opened its side
            except OSError:
                time.sleep(.01)
        if out < 0:
            return
        os.set_blocking(out, True)
        while not over.is_set():
            if select.select([src], [], [], .2)[0]:
                b = os.read(src, 65536)
                if not b:
                    return
                while b:
                    b = b[os.write(out, b):]
    except OSError:
        pass                                                         # the job has read enough
    finally:
        if out >= 0:
            os.close(out)


def _drain(src: int, to: Any, over: threading.Event) -> None:
    ok = True
    while True:
        done = over.is_set()                                         # asked before reading: whatever is still in the pipe comes along
        try:
            b = os.read(src, 65536)
        except BlockingIOError:
            b = b""
        if not b:
            if done:
                return
            select.select([], [], [], .01)
            continue
        if isinstance(to, bytearray):
            to += b
            continue
        while b and ok:
            try:
                b = b[os.write(to, b):]
            except OSError:
                ok = False                                           # nobody listens any more; the job still ends properly


def service(props: Sequence[str], argv: Sequence[str], fds: Optional[Sequence[int]] = None, input: Optional[bytes] = None, timeout: float = 600,
            env: Optional[Dict[str, str]] = None, program: str = "systemd-run") -> "subprocess.CompletedProcess[str]":
    """Run argv in a service with these systemd-run words. With `fds` (in, out, err) the words go there; without, they come back."""
    AT.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="stumf-os-", dir=AT))
    over, got, ts, opened = threading.Event(), (bytearray(), bytearray()), [], []
    try:
        for n in ("in", "out", "err"):
            os.mkfifo(d / n, 0o600)
        src = -1
        if fds is not None:
            m = os.fstat(fds[0])
            src = fds[0] if not (stat.S_ISCHR(m.st_mode)) else -1                # a terminal or /dev/null: nothing to pour
        elif input is not None:
            src, w = os.pipe()
            opened.append(src)
            ts.append(threading.Thread(target=lambda: (os.write(w, input), os.close(w)), daemon=True))
        for n, to in (("out", fds[1] if fds is not None else got[0]), ("err", fds[2] if fds is not None else got[1])):
            f = os.open(d / n, os.O_RDONLY | os.O_NONBLOCK)
            opened.append(f)
            ts.append(threading.Thread(target=_drain, args=(f, to, over), daemon=True))
        if src >= 0:
            ts.append(threading.Thread(target=_pour, args=(src, d / "in", over), daemon=True))
        for t in ts:
            t.start()
        cmd: List[str] = [program, "--quiet", "--wait", "--collect", f"--unit=run-{d.name}", "-p", f"StandardInput={'file:' + str(d / 'in') if src >= 0 else 'null'}",
                          "-p", f"StandardOutput=file:{d / 'out'}", "-p", f"StandardError=file:{d / 'err'}", *props, "--", *argv]
        try:
            r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=timeout, env=env, cwd="/")
            code, said = r.returncode, (r.stdout + r.stderr).encode()
        except subprocess.TimeoutExpired:
            subprocess.run([shutil.which("systemctl") or "true", "stop", f"run-{d.name}.service"], capture_output=True)
            code, said = 124, b"It took too long and was stopped.\n"
        except OSError as e:
            code, said = 127, f"{program}: {e.strerror}\n".encode()
        over.set()
        for t in ts:
            t.join(5)
        if code == 226 and not said:
            said = b"The box around it couldn't be set up.\n"
        if said and code:                                             # why it couldn't start at all
            if fds is not None:
                try:
                    os.write(fds[2], said)
                except OSError:
                    pass
            else:
                got[1].extend(said)
        return subprocess.CompletedProcess(list(argv), code, got[0].decode("utf-8", "replace"), got[1].decode("utf-8", "replace"))
    finally:
        over.set()
        for f in opened:
            try:
                os.close(f)
            except OSError:
                pass
        shutil.rmtree(d, ignore_errors=True)
