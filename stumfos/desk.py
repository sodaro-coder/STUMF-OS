"""Short messages to STUMF's desktop (the native app): a key press or STUMF himself asks it to come forward, open a page, listen or say
something. A socket in the owner's private runtime folder; no other account can reach it."""
from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Any, Dict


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
