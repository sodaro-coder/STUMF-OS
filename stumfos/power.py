"""What the desktop of somebody else's PC says about the power it shares, and what the icon behind the bar's arrow and the page in Settings press. The sharing
itself is lend.py, and so are the words; without it everything here still answers."""
from __future__ import annotations

from typing import Any, Dict

NONE: Dict[str, Any] = {"here": False, "paired": False, "waiting": False, "who": "", "percent": 0, "why": "off", "until": 0, "pause": "", "stopped": False, "done": {}, "short": "Not sharing", "text": "Sharing isn't set up on this PC."}


def _lend() -> Any:
    try:
        from . import lend
        return lend
    except Exception:                              # not there, or broken: the desktop is more important
        return None


def now() -> Dict[str, Any]:
    """{here, paired, waiting, who, percent, why, until, pause, stopped, done, short, text}: `short` is the icon's one line, `text` a sentence."""
    m = _lend()
    if m is None:
        return dict(NONE)
    try:
        return {**NONE, "text": "This PC shares nothing.", **m.state(), "here": True}
    except Exception:
        return {**NONE, "here": True, "text": "The part that shares this PC's power isn't answering, so nothing is shared."}


def icon(d: Dict[str, Any]) -> bool:
    """Is there anything to have an icon for?"""
    return bool(d["paired"] or d["waiting"])


def _ask(what: str, *a: Any, **kw: Any) -> Dict[str, Any]:
    m = _lend()
    try:
        d = getattr(m, what)(*a, **kw) if m else {"ok": False, "error": NONE["text"]}
        return {"ok": bool(d.get("ok")), "said": str(d.get("error") or d.get("note") or "")}
    except Exception as e:
        return {"ok": False, "said": str(e)[:200] or "That didn't work."}


def _do(what: str, *a: Any) -> str:
    """-> "" or what whoever pressed it has to know, in words."""
    d = _ask(what, *a)
    return d["said"] or ("" if d["ok"] else "That didn't work.")


def pause(how: Any = 1) -> str:
    """For a number of hours, or until the next "start"."""
    return _do("pause", how)


def resume() -> str:
    return _do("resume")


def stop() -> str:
    """Stop and remove: it never begins again by itself on this PC."""
    return _do("stop")


def link(line: str, stick: bool = False) -> Dict[str, Any]:
    """{"ok", "said"}: `said` is why not, or that the stick couldn't remember it."""
    return _ask("link", line, stick=stick)


def on_stick() -> bool:
    m = _lend()
    return bool(m and m.is_live())
