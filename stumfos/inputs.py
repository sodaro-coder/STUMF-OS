"""Touchpad, mouse and the two shortcuts to STUMF, the way the owner set them. The window manager reads one file at login, made here from
the system's own (/etc/xdg/labwc/rc.xml) and his choices (~/.config/stumf-os/input.json); a change is taken over at once.

A touchpad scrolls like on Windows and on a phone: what is on the screen follows the fingers. A mouse wheel keeps its own direction.
A three-finger tap opens STUMF's chat bar. The touchpad reports that tap as a middle click, so while no mouse is plugged in the middle
click belongs to STUMF and reaches no program; with a mouse it stays the mouse's."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import quoteattr

from .common import Stop, read_json, run, write_json

BASE = Path("/etc/xdg/labwc")
DEFAULTS: Dict[str, Any] = {"touch_natural": True, "mouse_natural": False, "tap3": True, "ask": "W-space", "talk": "W-v"}
KEY = re.compile(r"((W|C|A|S)-){1,3}([a-z0-9]|space|Return|Tab|F([1-9]|1[0-2])|grave|slash|period|comma)$")


def _mine() -> Path:
    return Path.home() / ".config/stumf-os/input.json"


def choices() -> Dict[str, Any]:
    d = read_json(_mine(), {})
    return {**DEFAULTS, **{k: v for k, v in (d if isinstance(d, dict) else {}).items() if k in DEFAULTS and type(v) is type(DEFAULTS[k])}}


def devices(udev: Path = Path("/run/udev/data"), sys: Path = Path("/sys/class/input")) -> Dict[str, bool]:
    """Is there a touchpad, and is a real mouse plugged in? (Touchpads show a mouse of their own, inside the PC: that doesn't count.)"""
    out = {"touchpad": False, "mouse": False}
    for e in sorted(sys.glob("event*")):
        try:
            t = (udev / f"c{(e / 'dev').read_text().strip()}").read_text()
            bus = (e / "device/id/bustype").read_text().strip()
            name = (e / "device/name").read_text().strip()
        except OSError:
            continue
        if "ID_INPUT_TOUCHPAD=1" in t:
            out["touchpad"] = True
        elif "ID_INPUT_MOUSE=1" in t and "ID_INPUT_KEYBOARD=1" not in t and bus in ("0003", "0005") and "ydotoold" not in name:
            out["mouse"] = True
    return out


def taken(base: str) -> List[str]:
    return re.findall(r'<keybind key="([^"]+)"', base)


def rc(base: str, c: Dict[str, Any], d: Dict[str, bool]) -> str:
    """The system's own file with his choices in it."""
    yes = lambda b: "yes" if b else "no"          # noqa: E731
    for k, cmd in (("ask", "/usr/lib/stumf-os/session/wish ask"), ("talk", "/usr/lib/stumf-os/session/wish talk")):
        base = re.sub(rf'<keybind key="[^"]+">(<action name="Execute" command="{cmd}"/></keybind>)', lambda m, k=k: f"<keybind key={quoteattr(c[k])}>{m[1]}", base)
    pads = (f'<device category="default"><naturalScroll>{yes(c["mouse_natural"])}</naturalScroll><tap>yes</tap></device>'
            f'<device category="touchpad"><naturalScroll>{yes(c["touch_natural"])}</naturalScroll><tap>yes</tap><tapButtonMap>lrm</tapButtonMap><clickMethod>clickfinger</clickMethod><disableWhileTyping>yes</disableWhileTyping></device>')
    base = re.sub(r'<device category="default">.*?</device>', lambda m: pads, base, count=1, flags=re.S)
    if c["tap3"] and d["touchpad"] and not d["mouse"]:
        ask = '<mousebind button="Middle" action="Press"><action name="Execute" command="/usr/lib/stumf-os/session/wish ask"/></mousebind>'
        base = base.replace('<mouse><default/>', f'<mouse><default/>\n    <context name="Frame">{ask}</context><context name="Root">{ask}</context>', 1)
    return base


def folder() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "stumf-labwc"


def write() -> bool:
    """Makes the window manager's folder. True when something in it changed."""
    to = folder()
    to.mkdir(mode=0o700, exist_ok=True)
    for f in BASE.iterdir():
        t = to / f.name
        if f.name != "rc.xml" and not t.is_symlink():
            t.symlink_to(f)
    new = rc((BASE / "rc.xml").read_text(encoding="utf-8"), choices(), devices())
    f = to / "rc.xml"
    if f.is_file() and f.read_text(encoding="utf-8") == new:
        return False
    f.write_text(new, encoding="utf-8")
    return True


def apply() -> int:
    if write():
        run("labwc", "--reconfigure", timeout=10)
    return 0


def main(a: List[str]) -> int:
    """stumf-os input [NAME VALUE]"""
    c = choices()
    if len(a) >= 2:
        k, v = a[0], a[1]
        if k not in DEFAULTS:
            raise Stop(f"There is no setting called {k}.")
        if isinstance(DEFAULTS[k], bool):
            c[k] = v.lower() in ("1", "true", "on", "yes")
        else:
            if not KEY.match(v):
                raise Stop("A shortcut needs the Windows key, Ctrl or Alt and one more key.")
            other = "talk" if k == "ask" else "ask"
            if v == c[other] or v in set(taken((BASE / "rc.xml").read_text(encoding="utf-8"))) - {DEFAULTS["ask"], DEFAULTS["talk"]}:
                raise Stop("That shortcut does something else already.")
            c[k] = v
        write_json(_mine(), {x: y for x, y in c.items() if y != DEFAULTS[x]})
        return apply()
    if a and a[0] == "apply":
        return apply()
    if a and a[0] == "folder":
        write()
        print(folder())
        return 0
    import json
    print(json.dumps({**c, **devices()}))
    return 0
