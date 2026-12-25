"""Where the PC's sound comes out and which microphone is heard: every socket, also the ones that are off, and a test of each.

A PC has one sound chip with several ways out (two HDMI sockets, headphones), and the sound service keeps only one of them on at a time. A
list of what's on shows one speaker, and on a PC with two displays it's often the display that has none. So this lists the sockets, and
picking one switches the chip over to it. The sound service (WirePlumber) remembers the pick.

    look(sh)                     {"out": volume, "in": volume, "speakers": [...], "mics": [...]}
    pick(sh, "speaker", id)      use it
    test(sh, "speaker", id)      use it and play two notes there; test(sh, "mic", id) listens for four seconds, keeps nothing
`sh` runs one program and raises when it fails. The same file is in STUMF V3 (core/pcsound.py)."""
from __future__ import annotations

import array
import json
import math
import os
import re
import struct
import subprocess
import tempfile
import time
import wave
from typing import Any, Callable, Dict, List, Optional

Sh = Callable[..., str]
AT = {"speaker": "@DEFAULT_AUDIO_SINK@", "mic": "@DEFAULT_AUDIO_SOURCE@"}
QUIET = 60                    # below this (of 32768) nobody spoke: an open socket hums at 5 to 30


class Gone(ValueError):
    """It isn't there (any more)."""


def _json(sh: Sh, *a: str) -> Any:
    return json.loads(sh("pactl", "-f", "json", *a) or "null")


def volume(sh: Sh, kind: str) -> Dict[str, Any]:
    t = sh("wpctl", "get-volume", AT[kind])
    return {"volume": round(float((re.search(r"[\d.]+", t) or ["0"])[0]) * 100), "muted": "MUTED" in t}


def _way(port: str, p: Dict[str, Any]) -> str:
    """Is this socket for sound out or in? The list doesn't say, its names do."""
    t = f"{port} {' '.join(p.get('profiles') or [])}".lower()
    if re.search(r"output|\[out\]|speaker|headphone|lineout|hdmi", port.lower()):
        return "speaker"
    if re.search(r"input|\[in\]|\bmic|linein", port.lower()):
        return "mic"
    return "speaker" if "output:" in t and "input:" not in t else "mic" if "input:" in t and "output:" not in t else ""


def _name(card: str, p: Dict[str, Any], port: str) -> str:
    what = str(p.get("description") or port)
    shown = str((p.get("properties") or {}).get("device.product.name") or "").strip()
    if "hdmi" in port.lower() or "hdmi" in what.lower():
        return f"{shown} (HDMI)" if shown else what.replace("HDMI / DisplayPort", "HDMI").strip()
    return f"{what}, {card}" if card and card.lower() not in what.lower() else what


def sockets(sh: Sh, kind: str) -> List[Dict[str, Any]]:
    """Every way out (or in). `there`: something is plugged in, as far as the PC can tell; None when it can't tell."""
    word = "sinks" if kind == "speaker" else "sources"
    now = _json(sh, "info")["default_sink_name" if kind == "speaker" else "default_source_name"]
    nodes = [x for x in _json(sh, "list", word) or [] if not str(x.get("name")).endswith(".monitor")]
    try:
        cards = _json(sh, "list", "cards") or []
    except Exception:
        cards = []
    out: List[Dict[str, Any]] = []
    used = set()
    for c in cards:
        props = c.get("properties") or {}
        label = "Bluetooth" if str(c.get("name")).startswith("bluez") else re.sub(r"\s*(Built-in Audio|Analog Stereo)\s*", "", str(props.get("device.description") or props.get("device.nick") or ""))
        mine = [x for x in nodes if (x.get("properties") or {}).get("device.name") == c.get("name") or str((x.get("properties") or {}).get("device.id")) == str(props.get("object.id") or "-")]
        for n, p in (c.get("ports") or {}).items():
            if _way(n, p) != kind:
                continue
            node = next((x for x in mine if x.get("active_port") == n or any(y.get("name") == n for y in x.get("ports") or [])), None)
            used.update(x["name"] for x in mine)
            a = str(p.get("availability") or "")
            out.append({"id": f"{c['name']}|{n}", "name": _name(label, p, n), "on": bool(node and node["name"] == now and node.get("active_port") in (n, None)),
                        "there": False if a == "not available" else True if a == "available" else None, "rare": str(p.get("type")) == "SPDIF" or n.startswith("iec958")})
    for x in nodes:
        if x["name"] not in used:
            out.append({"id": x["name"], "name": x.get("description") or x["name"], "on": x["name"] == now, "there": True})
    names = [x["name"] for x in out]
    for i, x in enumerate(out):
        if names.count(x["name"]) > 1:
            x["name"] += f" {names[:i + 1].count(names[i])}"
    return [{k: v for k, v in x.items() if k != "rare"} for x in sorted(out, key=lambda x: (not x["on"], bool(x.get("rare")), x["there"] is False))]


def look(sh: Sh, maybe: Callable[..., Any]) -> Dict[str, Any]:
    return {"out": volume(sh, "speaker"), "speakers": sockets(sh, "speaker"), "in": maybe(volume, sh, "mic"), "mics": sockets(sh, "mic")}


def _find(sh: Sh, kind: str, what: Any) -> Dict[str, Any]:
    L, t = sockets(sh, kind), str(what or "")
    x = next((x for x in L if x["id"] == t), None)
    if x is None and t.strip():                              # by its name, the way it's said: "the Haier", "headphones"
        words = [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in ("the", "my", "on", "to", "sound")]
        hits = [x for x in L if words and all(w in x["name"].lower() for w in words)]
        x = hits[0] if len(hits) == 1 else next((h for h in hits if h["there"]), None)
    if x is None:
        raise Gone("That one isn't connected.")
    return x


def pick(sh: Sh, kind: str, what: Any, wait: float = 4.0) -> Dict[str, Any]:
    """Use this one. When it hangs on a part of the chip that's off, the chip is switched over first, keeping the other direction as it is."""
    x = _find(sh, kind, what)
    word = "sink" if kind == "speaker" else "source"
    if "|" not in x["id"]:
        sh("pactl", f"set-default-{word}", x["id"])
        _settled(sh, kind, wait)
        return x
    card, port = x["id"].split("|", 1)
    c = next(c for c in _json(sh, "list", "cards") if c["name"] == card)
    fits = [p for p in c["ports"][port].get("profiles") or [] if p in (c.get("profiles") or {}) and p != "off"]
    now = str(c.get("active_profile") or "")
    if now not in fits:
        def keeps(p: str) -> int:
            """The microphone stays on while the speaker changes, and the other way round."""
            other = "input:" if kind == "speaker" else "output:"
            return sum(1 for q in now.split("+") if q.startswith(other) and q in p.split("+"))
        best = max(fits, key=lambda p: (keeps(p), "stereo" in p, int(c["profiles"][p].get("priority") or 0)), default=None)
        if best is None:
            raise Gone("The PC has no way to use that one.")
        sh("pactl", "set-card-profile", card, best)
    end = time.monotonic() + wait
    while True:
        node = next((n for n in _json(sh, "list", word + "s") if any(y.get("name") == port for y in n.get("ports") or []) and _of(n, c)), None)
        if node or time.monotonic() > end:
            break
        time.sleep(.2)
    if node is None:
        raise Gone("The PC didn't switch over to it.")
    sh("pactl", f"set-default-{word}", node["name"])
    if node.get("active_port") != port:
        sh("pactl", f"set-{word}-port", node["name"], port)
    _settled(sh, kind, wait)
    return {**x, "node": node["name"]}


def _settled(sh: Sh, kind: str, wait: float) -> None:
    """A slow PC needs a moment before the one just picked is the one that answers for "the speaker" (seen with one processor)."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            volume(sh, kind)
            return
        except Exception:
            time.sleep(.2)


def _of(node: Dict[str, Any], card: Dict[str, Any]) -> bool:
    p, c = node.get("properties") or {}, card.get("properties") or {}
    return p.get("device.name") == card.get("name") or str(p.get("device.id")) == str(c.get("object.id") or "-")


def notes(rate: int = 48000) -> bytes:
    """Two soft notes after half a second of nothing: a TV needs that long to wake up."""
    n, start = rate, rate // 2
    return b"\0\0" * start + b"".join(struct.pack("<h", int(16000 * math.sin(2 * math.pi * f * i / rate) * min(1, i / 1500, (n - i) / 1500))) for f in (440, 660) for i in range(n))


def loud(raw: bytes) -> float:
    """The loudest quarter of a second. A word is short, and the rest of four seconds is quiet."""
    a = array.array("h", raw[:len(raw) // 2 * 2])
    return max((math.sqrt(sum(x * x for x in a[i:i + 4000]) / 4000) for i in range(0, len(a) - 3999, 4000)), default=0.0)


def test(sh: Sh, kind: str, what: Any, env: Optional[Dict[str, str]] = None, seconds: float = 4) -> Dict[str, Any]:
    x = pick(sh, kind, what)
    sh("wpctl", "set-mute", AT[kind], "0")
    if volume(sh, kind)["volume"] < 60:                      # a new speaker starts at 40%, which is hard to hear on a TV
        sh("wpctl", "set-volume", AT[kind], "60%" if kind == "speaker" else "100%")
    if kind == "speaker":
        with tempfile.TemporaryDirectory(prefix="stumf-") as t:
            f = os.path.join(t, "notes.wav")
            with wave.open(f, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes(notes())
            sh("pw-play", f, timeout=15)
        return {**x, "text": f"Two notes played on {x['name']}. No sound? Try the next one."}
    try:
        r = subprocess.Popen(["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    except OSError:
        raise Gone("This PC has no recorder (pw-record).") from None
    try:
        time.sleep(seconds)
    finally:
        r.terminate()
    raw = r.communicate(timeout=5)[0]
    n = loud(raw)
    return {**x, "heard": n > QUIET, "text": f"{x['name']} heard you." if n > QUIET else f"{x['name']} heard only silence. Is something plugged in there, and is its own switch on?"}
