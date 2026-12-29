"""The programs' windows, straight from the window manager (labwc, any wlroots desktop): which are open, which one is in front, and "come forward",
"step aside", "close". One quiet connection that only wakes up when something changed. Standard library only.

    w = Windows(); w.fileno(); w.pump()      -> True when something changed; then w.list
    w.do(window, "front" | "small" | "close")"""
from __future__ import annotations

import os
import socket
import struct
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

OURS = ("STUMF desktop", "STUMF bar", "STUMF popup")          # the desktop's own surfaces (rc.xml)
MANAGER = "zwlr_foreign_toplevel_manager_v1"
SMALL, FRONT, FULL = 1, 2, 3


def _str(b: bytes, at: int) -> Tuple[str, int]:
    n = struct.unpack_from("<I", b, at)[0]
    return b[at + 4:at + 3 + n].decode("utf-8", "replace") if n else "", at + 4 + (n + 3) // 4 * 4


def mine(d: Dict[str, Any]) -> bool:
    return d["app"] == "stumf-desktop" and d["title"].startswith(OURS)


def screen() -> str:
    """Where the window manager listens."""
    d, n = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
    return n if n.startswith("/") else str(Path(d) / n)


class Windows:
    def __init__(self, at: str = "", timeout: float = 4):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.s.settimeout(timeout)
        self.buf, self.next, self.changed = b"", 2, False
        self.on: Dict[int, Callable[[int, bytes], None]] = {1: self._screen}
        self.open: Dict[int, Dict[str, Any]] = {}
        self.names: Dict[str, Tuple[int, int]] = {}
        try:
            self.s.connect(at or screen())
            self.reg = self._new(self._name)
            self._say(1, 1, struct.pack("<I", self.reg))
            self._wait(timeout)
            if MANAGER not in self.names or "wl_seat" not in self.names:
                raise ConnectionError("this screen doesn't tell which windows are open")
            self.seat = self._bind("wl_seat", 1, lambda *_a: None)
            self._bind(MANAGER, 3, self._window)
            self._wait(timeout)
            self._wait(timeout)                               # the windows' names come after the windows
        except BaseException:
            self.s.close()
            raise
        self.s.setblocking(False)

    def fileno(self) -> int:
        return self.s.fileno()

    def close(self) -> None:
        self.s.close()

    # ---- the talk
    def _new(self, f: Callable[[int, bytes], None]) -> int:
        i, self.next = self.next, self.next + 1
        self.on[i] = f
        return i

    def _say(self, obj: int, op: int, body: bytes = b"") -> None:
        self.s.sendall(struct.pack("<IHH", obj, op, 8 + len(body)) + body)

    def _bind(self, name: str, most: int, f: Callable[[int, bytes], None]) -> int:
        n, v = self.names[name]
        i, t = self._new(f), name.encode() + b"\0"
        self._say(self.reg, 0, struct.pack("<II", n, len(t)) + t.ljust((len(t) + 3) // 4 * 4, b"\0") + struct.pack("<II", min(v, most), i))
        return i

    def _wait(self, timeout: float) -> None:
        """Until the screen has answered everything said so far."""
        done: List[int] = []
        i, end = self._new(lambda *_a: done.append(1)), time.monotonic() + timeout
        self._say(1, 0, struct.pack("<I", i))
        while not done:
            if time.monotonic() > end:
                raise TimeoutError("the screen doesn't answer")
            self._take(self.s.recv(65536))

    def _take(self, b: bytes) -> None:
        if not b:
            raise ConnectionError("the screen went away")
        self.buf += b
        while len(self.buf) >= 8:
            obj, op, n = struct.unpack_from("<IHH", self.buf)
            if n < 8:
                raise ConnectionError("the screen said something strange")
            if len(self.buf) < n:
                return
            body, self.buf = self.buf[8:n], self.buf[n:]
            f = self.on.get(obj)
            if f:
                f(op, body)

    def _screen(self, op: int, b: bytes) -> None:
        if op == 0:
            raise ConnectionError(_str(b, 8)[0])
        if op == 1:
            self.on.pop(struct.unpack("<I", b)[0], None)

    def _name(self, op: int, b: bytes) -> None:
        if op == 0:
            t, at = _str(b, 4)
            self.names[t] = (struct.unpack_from("<I", b)[0], struct.unpack_from("<I", b, at)[0])

    def _window(self, op: int, b: bytes) -> None:
        if op:
            return
        i = struct.unpack("<I", b)[0]
        d: Dict[str, Any] = {"id": i, "title": "", "app": "", "state": ()}

        def event(op: int, x: bytes) -> None:
            if op == 0:
                d["title"] = _str(x, 0)[0]
            elif op == 1:
                d["app"] = _str(x, 0)[0]
            elif op == 4:
                n = struct.unpack_from("<I", x)[0] // 4
                d["state"] = struct.unpack_from(f"<{n}I", x, 4)
            elif op == 5:                                      # a whole change was told
                self.open[i] = d
                self.changed = True
            elif op == 6:
                self.open.pop(i, None)
                self.changed = True
                self._say(i, 7)
        self.on[i] = event

    # ---- for the bar
    def pump(self) -> bool:
        """Takes what came, never waits. ConnectionError when the screen is gone."""
        while True:
            try:
                self._take(self.s.recv(65536))
            except (BlockingIOError, InterruptedError):
                break
        was, self.changed = self.changed, False
        return was

    @property
    def list(self) -> List[Dict[str, Any]]:
        """In the order they were opened, without the desktop's own."""
        return [{"id": d["id"], "title": d["title"], "app": d["app"], "front": FRONT in d["state"], "small": SMALL in d["state"], "full": FULL in d["state"]}
                for d in self.open.values() if not mine(d)]

    def ours(self) -> str:
        """Which of the desktop's own surfaces has the keyboard now, "" when a program has it."""
        return next((d["title"] for d in self.open.values() if FRONT in d["state"] and mine(d)), "")

    def do(self, i: int, what: str) -> None:
        d = self.open.get(i)
        if d is None:
            return
        if what == "front":
            if SMALL in d["state"]:
                self._say(i, 3)
            self._say(i, 4, struct.pack("<I", self.seat))
        else:
            self._say(i, {"small": 2, "close": 5}[what])
