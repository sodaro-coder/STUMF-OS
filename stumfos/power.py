"""What the desktop of somebody else's PC says about the power it shares. The sharing itself is lend.py; without it everything here still answers."""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

WHYS = {"battery": "it's running on its battery", "hot": "it's too warm", "memory": "the memory is needed here", "off": "sharing is switched off", "paused": "you paused it"}


def _lend() -> Any:
    try:
        from . import lend  # type: ignore
        return lend
    except Exception:                              # not there, or broken: the desktop is more important
        return None


def now() -> Dict[str, Any]:
    """{here, paired, who, percent, why, until, code, jobs, secs, ai}: `until` is when a pause ends (0: with the next start or never)."""
    out: Dict[str, Any] = {"here": False, "paired": False, "who": "", "percent": 0, "why": "off", "until": 0, "code": "", "jobs": 0, "secs": 0, "ai": ""}
    m = _lend()
    if m is None:
        return out
    try:
        d = m.state()
        d = d if isinstance(d, dict) else {}
    except Exception as e:
        return {**out, "here": True, "why": "error", "error": str(e)[:160]}
    s = d.get("share") if isinstance(d.get("share"), dict) else d
    done = d.get("done") if isinstance(d.get("done"), dict) else {}
    ai = d.get("ai") if isinstance(d.get("ai"), dict) else {}
    who = str(d.get("who") or "")
    out.update(here=True, paired=bool(d.get("paired", bool(who))), who=who[:60], percent=max(0, min(100, int(s.get("percent") or 0))), why=str(s.get("why") or ""), code=str(d.get("code") or ""),
               jobs=int(done.get("jobs") or 0), secs=int(done.get("secs") or 0), ai=str(ai.get("name") or ""))
    try:
        out["until"] = float(s.get("until") or d.get("until") or 0)
    except (TypeError, ValueError):
        pass
    return out


def clock(t: float) -> str:
    return time.strftime("%-I:%M %p", time.localtime(t))


def words(d: Dict[str, Any]) -> str:
    """One sentence for the bar's window and Settings."""
    if not d["here"]:
        return "Sharing isn't set up on this PC."
    if d["why"] == "error":
        return "The sharing service isn't answering right now, so nothing is shared."
    if d["why"] == "paused":
        return f"Paused until {clock(d['until'])}." if d["until"] > time.time() else "Paused until you turn it on again."
    if not d["paired"]:
        return "Nobody gets power from this PC yet."
    if d["percent"] >= 100:
        return "Nobody is using this PC, so all of its power is shared."
    if d["percent"] > 0:
        return f"You're using this PC, so {d['percent']}% of its power is shared. The rest is yours."
    return "Nothing is shared right now" + (f": {WHYS[d['why']]}." if d["why"] in WHYS else ".")


def short(d: Dict[str, Any]) -> str:
    """For the bar."""
    return "Paused" if d["why"] == "paused" else f"Sharing {d['percent']}%" if d["paired"] else "Not sharing"


def pause(how: Any) -> str:
    """An hour (a number of hours), "start" (until the PC starts again) or "always". Says in words what happened."""
    m = _lend()
    if m is None:
        return "Sharing isn't set up on this PC."
    try:
        m.pause(how)
    except Exception as e:
        return f"It couldn't be paused: {str(e)[:160]}"
    return {"start": "Paused until this PC starts again.", "always": "Paused until you turn it on again."}.get(how, f"Paused until {clock(time.time() + float(how) * 3600)}." if isinstance(how, (int, float)) else "Paused.")


def resume() -> str:
    m = _lend()
    if m is None:
        return "Sharing isn't set up on this PC."
    try:
        m.resume()
    except Exception as e:
        return f"It couldn't be turned on: {str(e)[:160]}"
    return "Sharing is on again."


def code(new: bool = False) -> Dict[str, Any]:
    """The code the owner types into his STUMF: {"code": "XXXX-XXXX-XXXX", "until": when it ends, "why": why there is none}."""
    m = _lend()
    if m is None:
        return {"code": "", "until": 0, "why": "Sharing isn't on this version of STUMF OS yet."}
    try:
        f = getattr(m, "code", None)
        c: Optional[Any] = f(new=True) if new and callable(f) else f() if callable(f) else m.state().get("code")
    except TypeError:
        c = m.code()
    except Exception as e:
        return {"code": "", "until": 0, "why": str(e)[:200] or "No code could be made."}
    d = c if isinstance(c, dict) else {"code": c}
    return {"code": str(d.get("code") or ""), "until": float(d.get("until") or 0), "why": str(d.get("why") or "")}
