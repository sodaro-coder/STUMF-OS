"""Short messages to STUMF's desktop (the native app): a key press or STUMF himself asks it to come forward, open a page, listen or say
something. A socket in the owner's private runtime folder; no other account can reach it."""
from __future__ import annotations

import json
import os
import re
import socket
from pathlib import Path
from typing import Any, Dict

from .common import read_json, run


def path() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "stumf-desktop.sock"


def send(do: str, timeout: float = 5, **more: Any) -> Dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(path()))
            s.sendall((json.dumps({"do": do, **more}) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                b = s.recv(65536)
                if not b:
                    break
                buf += b
            return json.loads(buf or b"{}")
    except (OSError, ValueError) as e:
        return {"error": f"STUMF's desktop isn't answering ({e})."}


def eyes(way: str = "toggle") -> str:
    """STUMF's eyes for the screen, off or on, everywhere at once. A file does it, so it also works when STUMF is busy or his desktop is
    gone: he looks for it before every single look (STUMF V3, core/pcguard.py) and the file is gone after a restart."""
    from . import device
    if device.state()["mode"] == "guest":
        text = "Nothing on this PC looks at your screen."
        run("notify-send", "-a", "STUMF OS", text, timeout=5)
        return text
    f = path().with_name("stumf-eyes-off")
    off = not f.exists() if way == "toggle" else way == "off"
    if off:
        f.write_text("1\n")
    else:
        f.unlink(missing_ok=True)
    text = "STUMF doesn't look at your screen now." if off else "STUMF may read your screen again when you ask."
    if send("eyes", timeout=2, off=off).get("error"):
        run("notify-send", "-a", "STUMF OS", text, timeout=5)
    return text


def screens(f: Path = Path.home() / ".config/stumf-os/screens.json") -> int:
    """At login: every screen the way the owner set it in PC settings. A screen that isn't there today is skipped."""
    d = read_json(f, {})
    for name, x in (d if isinstance(d, dict) else {}).items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,31}", str(name)) or not isinstance(x, dict):
            continue
        a = ["wlr-randr", "--output", name]
        if re.fullmatch(r"\d{3,5}x\d{3,5}", str(x.get("mode") or "")):
            a += ["--mode", x["mode"]]
        if isinstance(x.get("scale"), (int, float)) and .5 <= x["scale"] <= 4:
            a += ["--scale", str(x["scale"])]
        if x.get("turn") in ("normal", "90", "180", "270", "flipped"):
            a += ["--transform", x["turn"]]
        run(*a, timeout=10)
    return 0
