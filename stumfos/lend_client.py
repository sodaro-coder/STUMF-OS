"""The other end of lent power (stumfos/lend.py): what the owner's STUMF uses to reach a PC that helps him. Standard library only and no import from
this package, because STUMF V3 carries the same file unchanged (core/lend_client.py): change it here first, run tests/test_lend.py, then copy.

    dev = pair("R8EF-CTWC-GCWS", "Aj", "/usr/lib/stumf-os/bin/stumf-pipe", folder)     once, with the code the other PC shows
    state(dev)        {"ok": True, "name", "ai", "share": {"percent", "why"}, ...}
    ask(dev, messages, max_tokens=600, schema=None)      {"ok": True, "text", "tokens", "secs", "model"} or {"ok": False, "why"}
    bye(dev)          ends it on the other PC too;  close(dev) or close() only lets go of the way there

`dev` is a plain dict to keep in a file of its owner's (mode 600: it holds the password for that one PC). Whoever owns the other PC can read what it's asked and can
answer what they like: ask only about public text, and treat every answer as something a stranger wrote.
`why` is one of: away, busy, in use, paused, battery, hot, memory, off, no ai, too long, not let in, too often, fault, or what was wrong with the question."""
from __future__ import annotations

import atexit
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SIGNS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ANSWER = 2_000_000                               # bytes; an answer is never longer
_ways: Dict[str, "Way"] = {}
_lock = threading.Lock()


class Problem(Exception):
    """In words the owner can read."""


def clean(code: Any) -> str:
    t = re.sub(r"[\s-]", "", str(code)).upper().replace("O", "0").replace("I", "1").replace("L", "1")
    return t if len(t) == 12 and set(t) <= set(SIGNS) else ""


def _sign(secret: bytes, *parts: str) -> str:
    return hmac.new(secret, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def _key(f: Path, key: bytes = b"") -> Path:
    """This side's own key, made once."""
    if not f.exists():
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as o:
            o.write(key or secrets.token_bytes(32))
    return f


def _id(pipe: str, f: Path) -> str:
    try:
        t = subprocess.run([pipe, "id", "--key", str(f)], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        t = ""
    if not re.fullmatch(r"[0-9a-f]{64}", t):
        raise Problem("The part that makes the connection (stumf-pipe) doesn't run on this PC.")
    return t


class Way:
    """One `stumf-pipe dial` that runs for as long as this program does. It connects at the first question and again by itself after a break."""

    def __init__(self, pipe: str, key: str, to: str):
        self.words = [pipe, "dial", "--key", key, "--id", to, "--at", "127.0.0.1:0"]
        self.p: Optional[subprocess.Popen[str]] = None
        self.port, self.said, self.lock = 0, "", threading.Lock()

    def open(self) -> int:
        with self.lock:
            if self.p is None or self.p.poll() is not None:
                self.port, up = 0, threading.Event()
                try:
                    # its input is a pipe from us: it ends by itself when this program is gone, however that happened
                    self.p = subprocess.Popen(self.words, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
                except OSError:
                    raise Problem("The part that makes the connection (stumf-pipe) doesn't run on this PC.") from None
                threading.Thread(target=self._read, args=(self.p, up), daemon=True).start()
                up.wait(15)
                if not self.port:
                    self._end()
                    raise Problem("The way to the other PC couldn't be opened: " + (self.said or "no reason was given") + ".")
            return self.port

    def _read(self, p: Any, up: threading.Event) -> None:
        for ln in p.stderr:
            self.said = ln.strip()[:200]
            m = re.fullmatch(r"open at 127\.0\.0\.1:(\d+)", self.said)
            if m:
                self.port = int(m[1])
                up.set()
        p.stderr.close()
        up.set()

    def _end(self) -> None:
        p, self.p, self.port = self.p, None, 0
        if p is not None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            if p.stdin:
                p.stdin.close()

    def close(self) -> None:
        with self.lock:
            self._end()


def _talk(way: Way, method: str, path: str, body: Any, token: str, timeout: float) -> Tuple[int, Dict[str, Any]]:
    """-> (status, answer). 0 when the other PC can't be reached. What comes back is a stranger's: only JSON, never more than ANSWER."""
    c = http.client.HTTPConnection("127.0.0.1", way.open(), timeout=timeout)
    try:
        c.request(method, path, json.dumps(body).encode() if body is not None else None, {**({"Content-Type": "application/json"} if body is not None else {}), **({"Authorization": f"Bearer {token}"} if token else {})})
        r = c.getresponse()
        d = json.loads(r.read(ANSWER) or b"{}")
        return r.status, d if isinstance(d, dict) else {}
    except (OSError, http.client.HTTPException):
        return 0, {}
    except (ValueError, RecursionError):
        return 502, {}
    finally:
        c.close()


def pair(code: str, who: str, pipe: str, folder: Any, wait: float = 90) -> Dict[str, Any]:
    """With the code the other PC shows. `who` is the name it shows its own people. Raises Problem."""
    t = clean(code)
    if not t:
        raise Problem("A code has 12 letters and numbers, like R8EF-CTWC-GCWS.")
    folder = Path(folder)
    own = _key(folder / "stumf-pipe.key")
    k = hashlib.scrypt(t.encode(), salt=b"stumf-lend-1", n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=64)
    secret, me, n = k[32:], _id(pipe, own), secrets.token_hex(16)
    with tempfile.TemporaryDirectory(dir=folder) as d:           # which PC to look for follows from the code
        there = _id(pipe, _key(Path(d) / "k", k[:32]))
    body = {"v": 1, "id": me, "who": str(who)[:40], "n": n}
    body["mac"] = _sign(secret, "pair", me, body["who"], n)
    way, end = Way(pipe, str(own), there), time.monotonic() + wait
    try:
        while True:
            status, a = _talk(way, "POST", "/pair", body, "", 40)
            if status or time.monotonic() > end:
                break
            time.sleep(1.5)
        if not status:
            raise Problem("No PC with this code answers. Is it switched on, on the internet, and does it still show the code?")
        if status == 403:
            raise Problem("The other PC doesn't take this code. It may have run out: let it show a new one.")
        if status != 200 or not all(isinstance(a.get(x), str) for x in ("id", "token", "mac")):
            raise Problem("The other PC answered with an error. Try once more with a new code.")
        if not hmac.compare_digest(_sign(secret, "paired", a["id"], a["token"], n).encode(), a["mac"].encode("utf-8", "replace")) or not re.fullmatch(r"[0-9a-f]{64}", a["id"]) or not re.fullmatch(r"[0-9a-f]{64}", a["token"]):
            raise Problem("What answered isn't the PC that shows this code. Nothing was connected.")
    finally:
        way.close()
    name = "".join(c for c in str(a.get("name") or "") if c.isprintable())[:40] or "STUMF OS PC"
    dev = {"id": a["id"], "token": a["token"], "name": name, "key": str(own), "pipe": str(pipe), "since": int(time.time())}
    end = time.monotonic() + wait
    while not state(dev, 30).get("ok"):                           # the first word over the lasting way: only then the other PC counts it as done
        if time.monotonic() > end:
            break
        time.sleep(.4)
    return dev


def _way(dev: Dict[str, Any]) -> Way:
    with _lock:
        w = _ways.get(dev["id"])
        if w is None:
            w = _ways[dev["id"]] = Way(dev["pipe"], dev["key"], dev["id"])
        return w


def _asked(dev: Dict[str, Any], method: str, path: str, body: Any, timeout: float) -> Dict[str, Any]:
    try:
        status, d = _talk(_way(dev), method, path, body, dev["token"], timeout)
    except Problem as e:
        return {"ok": False, "why": "away", "said": str(e)}
    if not status:
        return {"ok": False, "why": "away", "said": _way(dev).said}
    if status != 200:
        return {**d, "ok": False, "why": str(d.get("why") or f"error {status}")}
    return {"ok": True, **d}


def state(dev: Dict[str, Any], timeout: float = 40) -> Dict[str, Any]:
    return _asked(dev, "GET", "/state", None, timeout)


def ask(dev: Dict[str, Any], messages: List[Dict[str, str]], max_tokens: int = 600, schema: Optional[Dict[str, Any]] = None, id: str = "", timeout: float = 930) -> Dict[str, Any]:
    """One job at a time. After `away`, asking again with the same id within five minutes brings the answer that was lost on the way instead of doing it twice."""
    return _asked(dev, "POST", "/ask", {"id": id or secrets.token_hex(8), "messages": messages, "max_tokens": max_tokens, **({"schema": schema} if schema else {})}, timeout)


def bye(dev: Dict[str, Any]) -> Dict[str, Any]:
    """The other PC forgets us. When it's away it can be told later, or its own people end it there."""
    d = _asked(dev, "POST", "/bye", {}, 40)
    close(dev)
    return d


def close(dev: Optional[Dict[str, Any]] = None) -> None:
    with _lock:
        L = [_ways.pop(dev["id"])] if dev and dev["id"] in _ways else [] if dev else [_ways.pop(k) for k in list(_ways)]
    for w in L:
        w.close()


atexit.register(close)
