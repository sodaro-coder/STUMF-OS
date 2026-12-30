"""The other end of lent power (stumfos/lend_core.py): what the owner's STUMF uses to reach the PCs that help him. Standard library only and no import from
this package, because STUMF V3 carries the same file unchanged (core/lend_client.py): change it here first, run tests/test_lend.py, then copy.

    word = new_word()                                                       once; it's good for any number of PCs until there's a new one
    line(word, pipe, folder)                                                "STUMF link XXXX-XXXX-XXXX <this STUMF's public id>", for STUMF-OS-link.txt and for Windows
    dev = visit_desk(word, "Sam", "/usr/lib/stumf-os/bin/stumf-pipe", folder)     every now and then: the next PC that waits with this word, or None (nobody waits)
    state(dev)        {"ok": True, "name", "pc", "system", "ai", "share": {"percent", "why"}, ...}
    ask(dev, messages, max_tokens=600, schema=None)      {"ok": True, "text", "tokens", "secs", "model"} or {"ok": False, "why"}
    bye(dev)          ends it on the other PC too;  close() lets go of every way that's open

`dev` is a plain dict to keep in a file of its owner's (mode 600: it holds the password for that one PC). Keep it first, then ask state(dev): only when that has
come through once (within 10 minutes) the other PC counts itself as linked, else it waits at the desk again. `dev["pc"]` is the same for one PC in every system on
it and at every start from a stick: a new `dev` with a `pc` and `system` you know takes the place of the old one.
Whoever owns the other PC can read what it's asked and can answer what they like: ask only about public text, and treat every answer as something a stranger wrote.
`why` is one of: away, busy, in use, paused, battery, hot, memory, off, no ai, too long, not let in, too often, fault, or what was wrong with the question.
One program `stumf-pipe` makes all the ways. It runs only while it's used and ends by itself after 10 quiet minutes, so any number of PCs costs nothing in between.
Only one program at a time should use a `folder`: two with the same key would take each other's answers."""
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
IDLE = 600                                       # seconds without a question until the program that makes the ways ends
_ways: Dict[Tuple[str, str], "Way"] = {}         # one for each program and key: there is only one in STUMF
_desks: Dict[str, Tuple[str, bytes]] = {}        # by word, in memory: the id of its desk and its secret, which are slow to work out on purpose
_lock = threading.Lock()


class Problem(Exception):
    """In words the owner can read."""


def new_word() -> str:
    return shown("".join(secrets.choice(SIGNS) for _ in range(12)))


def clean(word: Any) -> str:
    """The 12 signs however they were typed. '' when it can't be a link word."""
    t = re.sub(r"[\s\-\u2010-\u2015\u2212._:]", "", str(word)).upper().replace("O", "0").replace("I", "1").replace("L", "1")
    return t if len(t) == 12 and set(t) <= set(SIGNS) else ""


def shown(word: Any) -> str:
    t = clean(word)
    return f"{t[:4]}-{t[4:8]}-{t[8:]}" if t else ""


def _sign(secret: bytes, *parts: str) -> str:
    return hmac.new(secret, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def _key(f: Path, key: bytes = b"") -> Path:
    """This side's own key, made once."""
    if not f.exists():
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        t = f.with_name(f".{f.name}.{secrets.token_hex(4)}")
        with os.fdopen(os.open(t, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as o:
            o.write(key or secrets.token_bytes(32))
        with _lock:                                          # two that ask at once get the same one
            t.unlink() if f.exists() else os.replace(t, f)
    return f


def _id(pipe: str, f: Path) -> str:
    try:
        t = subprocess.run([pipe, "id", "--key", str(f)], capture_output=True, text=True, errors="replace", timeout=20, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        t = ""
    if not re.fullmatch(r"[0-9a-f]{64}", t):
        raise Problem("The part that makes the connection (stumf-pipe) doesn't run on this PC.")
    return t


def own_id(pipe: str, folder: Any) -> str:
    """This STUMF's public id. It's no secret: with it in the link line a PC's desk opens for this STUMF only."""
    return _id(pipe, _key(Path(folder) / "stumf-pipe.key"))


def line(word: str, pipe: str, folder: Any) -> str:
    return f"STUMF link {shown(word)} {own_id(pipe, folder)}"


class Way:
    """One `stumf-pipe dial` for every PC there is: a connection to it says first which one it wants. It looks for that PC then, and again by itself after a break."""

    def __init__(self, pipe: str, key: str):
        self.words = [pipe, "dial", "--relay-only", "--key", key, "--at", "127.0.0.1:0"]
        self.p: Optional[subprocess.Popen[str]] = None
        self.port, self.busy, self.used, self.last, self.lock = 0, 0, 0.0, "", threading.Lock()
        self.about: Dict[str, str] = {}                       # what it said last about each PC

    def open(self) -> int:
        """-> the port. done() has to follow."""
        with self.lock:
            if self.p is None or self.p.poll() is not None:
                self._end()
                up = threading.Event()
                try:
                    # its input is a pipe from us: it ends by itself when this program is gone, however that happened
                    self.p = subprocess.Popen(self.words, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
                except OSError:
                    raise Problem("The part that makes the connection (stumf-pipe) doesn't run on this PC.") from None
                threading.Thread(target=self._read, args=(self.p, up), daemon=True).start()
                up.wait(15)
                if not self.port:
                    self._end()
                    raise Problem("No way to the other PCs could be opened: " + (self.last or "no reason was given") + ".")
                threading.Thread(target=self._rest, args=(self.p,), daemon=True).start()
            self.busy += 1
            return self.port

    def done(self) -> None:
        with self.lock:
            self.busy, self.used = self.busy - 1, time.monotonic()

    def _rest(self, p: Any) -> None:
        while p.poll() is None:
            time.sleep(min(15, IDLE / 4))
            with self.lock:
                if self.p is not p:
                    return
                if not self.busy and time.monotonic() - self.used > IDLE:
                    return self._end()

    def _read(self, p: Any, up: threading.Event) -> None:
        for ln in p.stderr:
            t = ln.strip()[:200]
            m = re.fullmatch(r"open at 127\.0\.0\.1:(\d+)", t)
            n = re.match(r"([0-9a-f]{64}): (.+)", ln.strip()[:300])
            if m and self.p is p:
                self.port = int(m[1])
                up.set()
            elif n:
                self.about[n[1]] = n[2]
            else:
                self.last = t
        p.stderr.close()
        up.set()

    def _end(self) -> None:
        p, self.p, self.port = self.p, None, 0
        self.about.clear()
        if p is not None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            if p.stdin:
                try:
                    p.stdin.close()
                except OSError:
                    pass

    def close(self) -> None:
        with self.lock:
            self._end()


def _way(pipe: str, key: str) -> Way:
    with _lock:
        return _ways.setdefault((pipe, key), Way(pipe, key))


def _talk(way: Way, there: str, method: str, path: str, body: Any, token: str, timeout: float) -> Tuple[int, Dict[str, Any]]:
    """-> (status, answer). 0 when the other PC can't be reached. What comes back is a stranger's: only JSON, never more than ANSWER."""
    c = http.client.HTTPConnection("127.0.0.1", way.open(), timeout=timeout)
    try:
        c.connect()
        c.sock.sendall(there.encode() + b"\n")
        c.request(method, path, json.dumps(body).encode() if body is not None else None, {**({"Content-Type": "application/json"} if body is not None else {}), **({"Authorization": f"Bearer {token}"} if token else {})})
        r = c.getresponse()
        end, got = time.monotonic() + timeout, b""              # the time limit above is for each piece: a PC that sends one letter every few seconds would hold us for good
        while len(got) < ANSWER:
            c.sock.settimeout(max(.05, end - time.monotonic())) if c.sock else None
            piece = r.read1(min(65536, ANSWER - len(got)))
            if not piece:
                break
            got += piece
            if time.monotonic() > end:
                return 0, {}
        d = json.loads(got or b"{}")
        return r.status, d if isinstance(d, dict) else {}
    except (OSError, http.client.HTTPException):
        return 0, {}
    except (ValueError, RecursionError):
        return 502, {}
    finally:
        c.close()
        way.done()


def visit_desk(word: str, who: str, pipe: str, folder: Any, wait: float = 40) -> Optional[Dict[str, Any]]:
    """Looks once whether a PC waits with this word: that PC as a `dev`, or None after about 25 seconds when nobody is there. `who` is the name it shows its own
    people. Look again at once after one came, there may be a next one. Raises Problem when the word is none, or a PC is there and can't be linked."""
    t = clean(word)
    if not t:
        raise Problem("A link word has 12 letters and numbers, like R8EF-CTWC-GCWS.")
    folder = Path(folder)
    own = _key(folder / "stumf-pipe.key")
    me, n = _id(pipe, own), secrets.token_hex(16)
    if t not in _desks:
        k = hashlib.scrypt(t.encode(), salt=b"stumf-link-1", n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=64)
        with tempfile.TemporaryDirectory(dir=folder) as d:       # which desk to look for follows from the word
            _desks[t] = (_id(pipe, _key(Path(d) / "k", k[:32])), k[32:])
    there, secret = _desks[t]
    body = {"v": 2, "id": me, "who": str(who)[:40], "n": n}
    body["mac"] = _sign(secret, "pair", me, body["who"], n)
    status, a = _talk(_way(str(pipe), str(own)), there, "POST", "/pair", body, "", wait)
    if status == 500:
        raise Problem("A PC waits to be linked, but it can't keep anything: its drive may be full.")
    if status != 200:
        return None                                               # nobody there, or it has just stepped away from the desk
    if not all(isinstance(a.get(x), str) for x in ("id", "token", "mac")) or not hmac.compare_digest(_sign(secret, "paired", a["id"], a["token"], n).encode(), a["mac"].encode("utf-8", "replace")) or not re.fullmatch(r"[0-9a-f]{64}", a["id"]) or not re.fullmatch(r"[0-9a-f]{64}", a["token"]):
        raise Problem("What answered isn't a PC that knows this link word. Nothing was linked.")
    name = "".join(c for c in str(a.get("name") or "") if c.isprintable())[:40] or "STUMF OS PC"
    pc = str(a.get("pc") or "")
    return {"id": a["id"], "token": a["token"], "name": name, "pc": pc if re.fullmatch(r"[0-9a-f]{16}", pc) else a["id"][:16], "system": "Windows" if a.get("system") == "Windows" else "STUMF OS",
            "key": str(own), "pipe": str(pipe), "since": int(time.time())}


def _asked(dev: Dict[str, Any], method: str, path: str, body: Any, timeout: float) -> Dict[str, Any]:
    way = _way(dev["pipe"], dev["key"])
    try:
        status, d = _talk(way, dev["id"], method, path, body, dev["token"], timeout)
    except Problem as e:
        return {"ok": False, "why": "away", "said": str(e)}
    if not status:
        return {"ok": False, "why": "away", "said": way.about.get(dev["id"], way.last)}
    if status != 200:
        return {**d, "ok": False, "why": str(d.get("why") or f"error {status}")}
    return {**d, "ok": d.get("ok", True) is not False}


def state(dev: Dict[str, Any], timeout: float = 40) -> Dict[str, Any]:
    return _asked(dev, "GET", "/state", None, timeout)


def ask(dev: Dict[str, Any], messages: List[Dict[str, str]], max_tokens: int = 600, schema: Optional[Dict[str, Any]] = None, id: str = "", timeout: float = 930) -> Dict[str, Any]:
    """One job at a time. After `away`, asking again with the same id within five minutes brings the answer that was lost on the way instead of doing it twice."""
    return _asked(dev, "POST", "/ask", {"id": id or secrets.token_hex(8), "messages": messages, "max_tokens": max_tokens, **({"schema": schema} if schema else {})}, timeout)


def bye(dev: Dict[str, Any]) -> Dict[str, Any]:
    """The other PC forgets us. When it's away it can be told later, or its own people end it there."""
    return _asked(dev, "POST", "/bye", {}, 40)


def close() -> None:
    """Lets go of every way. The next question opens it again."""
    with _lock:
        L = [_ways.pop(k) for k in list(_ways)]
    for w in L:
        w.close()


atexit.register(close)
