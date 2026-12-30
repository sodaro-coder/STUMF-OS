"""What the shared parts expect of stumfos/common.py, for Windows. Same names, same behaviour; what only a PC with STUMF OS has isn't here."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from power import win

HOME = Path(os.environ.get("STUMF_POWER_HOME") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "STUMF Power")
VAR = RUN = HOME / "data"
INSTALL = VAR / "nothing.json"
memory, charger = win.memory, win.charger


class Stop(Exception):
    """A plain reason to stop, in words the owner can read."""


def run(*cmd: Any, timeout: float = 600, env: Optional[Dict[str, str]] = None, cwd: Any = None, **_kw: Any) -> "subprocess.CompletedProcess[str]":
    """Runs a program without a window and never raises: a missing one is code 127, one that hangs is 124."""
    c = [str(x) for x in cmd]
    try:
        return subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})},
                              creationflags=win.NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(c, 124, "", f"it took longer than {int(timeout)} seconds")
    except OSError as e:
        return subprocess.CompletedProcess(c, 127, "", str(e))


def read_json(f: Any, default: Any = None) -> Any:
    try:
        return json.loads(Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_text(f: Any, text: str, mode: int = 0o644) -> None:
    from .lend_core import save
    save(Path(f), text.encode(), mode == 0o600)


def write_json(f: Any, data: Any, mode: int = 0o644) -> None:
    from .lend_core import save
    save(Path(f), data, mode == 0o600)


def note(*_a: Any, **_k: Any) -> None:
    pass
