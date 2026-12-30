"""Lent power, the part that is the same on every system: the link word, the keys and signatures, the desk where a PC waits to be linked, the door for the one
STUMF that was let in, one question at a time, and how much right now and why. stumfos/lend.py is the same for STUMF OS, with its units; the helper for Windows
brings its own System. Standard library only, nothing in here knows what it runs on: that's all behind the class System.

  * nothing of the owner's is on this PC, only a name to show, keys made for this and the fingerprint of a password. What it's asked is public text; questions
    and answers stay in memory for as long as they're worked on and are never written to a file or a log, only how many there were.
  * whoever sits at the PC can see it, pause it and end it, without a password. Ended there, it never links itself again on that PC until somebody types the word there.
  * 100% while nobody has been at it for 5 minutes, 30% while somebody is, 0 while it's paused, on its battery, too warm or short of memory.

docs/DEVICES.md has the words both sides speak. The other side is stumfos/lend_client.py."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import re
import secrets
import socket
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

try:
    from .common import Stop
except ImportError:                                               # not on STUMF OS
    class Stop(Exception):                                        # type: ignore[no-redef]
        """A plain reason to stop, in words anybody can read."""

SIGNS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"        # Crockford's base 32: no I, L, O or U to misread
SITS, AWAY = 90, (5, 45)                          # seconds at the desk, and seconds away from it so that the next PC gets its turn
TRIES, REST = 5, 60                               # wrong tries at the desk until it closes for so many seconds
CONFIRM = 600                                     # seconds a STUMF that was let in has to come back; else this PC goes back to the desk
LONGER = 900                                      # seconds of waiting after which the word itself is in doubt
QUIET, PART, FULL = 300, 30, 100                  # seconds without a touch until nobody is at the PC; percent while somebody is; percent while nobody is
AFTER = 1.5                                       # seconds an answer has to get away before the way it goes by is closed
HOT, COOL = 82, 70                                # degrees: rests from here on, works again below that
BODY, TEXT, TOKENS, LONGEST = 200_000, 180_000, 1500, 900      # bytes of a request, letters of all messages, words of an answer, seconds of a job
PLAIN = {"idle": "Nobody is at this PC, so it shares all of its power.", "in use": "You're using this PC, so it shares 30% of its power. The rest is yours.",
         "battery": "It rests while this PC runs on its battery.", "hot": "It rests until this PC has cooled down.", "paused": "Nothing is shared until then.", "memory": "It rests because this PC needs its memory.", "off": "This PC shares nothing."}
RESTS = {"battery": "on its battery", "hot": "too warm", "memory": "memory is needed here"}
WORD = "A link word has 12 letters and numbers, like R8EF-CTWC-GCWS."


# ---- the word --------------------------------------------------------------------------------------------------------------------------------------
def new_word() -> str:
    return shown("".join(secrets.choice(SIGNS) for _ in range(12)))


def signs(t: Any) -> str:
    """What was typed so far, as signs of a word: small letters, spaces and dashes don't matter, an O is a zero, an I or L is a one. Anything else stays, so it's seen."""
    return re.sub(r"[\s\-\u2010-\u2015\u2212._:]", "", str(t)).upper().replace("O", "0").replace("I", "1").replace("L", "1")


def clean(word: Any) -> str:
    """The 12 signs however they were typed. '' when it can't be a link word."""
    t = signs(word)
    return t if len(t) == 12 and set(t) <= set(SIGNS) else ""


def shown(word: Any) -> str:
    """The same as it's shown: XXXX-XXXX-XXXX, also while it's only half typed."""
    t = signs(word)
    return "-".join(t[i:i + 4] for i in range(0, len(t), 4))


def read_line(text: Any) -> Tuple[str, str]:
    """A link word alone, or the link line `STUMF link XXXX-XXXX-XXXX <STUMF's public id>`, also in a file with other lines. -> (word, id), "" for what isn't there."""
    for ln in str(text).lstrip("\ufeff").splitlines():
        m = re.fullmatch(r"\s*(?:stumf\s+link\s+)?(.{12,40}?)(?:\s+([0-9a-f]{64}))?\s*", ln, re.I)
        if m and clean(m[1]):
            return clean(m[1]), (m[2] or "").lower()
    return "", ""


def line(word: str, them: str = "") -> str:
    return f"STUMF link {shown(word)}" + (f" {them}" if them else "")


def derive(word: str) -> Tuple[bytes, bytes]:
    """The key of the desk, and the secret both sides show they know. Slow on purpose: 32 MB and a tenth of a second a guess."""
    k = hashlib.scrypt(clean(word).encode(), salt=b"stumf-link-1", n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=64)
    return k[:32], k[32:]


def sign(secret: bytes, *parts: str) -> str:
    return hmac.new(secret, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def board(uuid: str = "", serial: str = "") -> str:
    """What tells this PC from every other one, whatever system runs on it: the number its maker gave the board. '' when the maker left it empty or gave the same to all of them."""
    u, s = uuid.strip().lower(), serial.strip()
    if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", u) and len(set(u) - {"-"}) > 2 and u not in ("03000200-0400-0500-0006-000700080009", "12345678-1234-5678-90ab-cddeefaabbcc"):
        return u
    return s if len(set(s)) > 3 and not re.search(r"default|filled|serial|none|n/a|123456|o\.?e\.?m", s, re.I) else ""


def name_of(t: Any) -> str:
    """A name somebody else sent, safe to show: one line, no signs that turn the text around, not long."""
    return re.sub(r"\s+", " ", "".join(c for c in str(t) if c.isprintable() and c != "|" and not "\u200b" <= c <= "\u206f")).strip()[:40]


# ---- small tools -----------------------------------------------------------------------------------------------------------------------------------
def ticks() -> float:
    """Seconds that only go forward, also while the PC sleeps and whatever is done to its clock."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def load(f: Path) -> Dict[str, Any]:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(f: Path, d: Any, private: bool = False) -> None:
    """The whole file or nothing, also when the drive is full or the power goes. `d` is a dict, or bytes. Raises OSError."""
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_name(f".{f.name}.{secrets.token_hex(4)}")
    try:
        with os.fdopen(os.open(t, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600 if private else 0o644), "wb") as o:
            o.write(d if isinstance(d, bytes) else (json.dumps(d, indent=1, sort_keys=True) + "\n").encode())
            o.flush()
            os.fsync(o.fileno())
        for again in range(20):
            try:
                os.replace(t, f)
                return
            except PermissionError:                               # Windows: somebody reads the old one in this very moment
                if again == 19:
                    raise
                time.sleep(.05)
    finally:
        t.unlink(missing_ok=True)


def try_save(f: Path, d: Any, private: bool = False) -> bool:
    try:
        save(f, d, private)
        return True
    except OSError:
        return False


def gone(*files: Path) -> None:
    for f in files:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass


# ---- what a system brings --------------------------------------------------------------------------------------------------------------------------
class Cage:
    """Where the AI works: its share and its sleep can change at any moment, also in the middle of an answer. A system fills in what's below."""
    cpus, percent, asleep = os.cpu_count() or 1, FULL, False
    real = False                                                  # does the system itself keep it to its share of the processor? Else Duty does, by sleep()

    def set(self, percent: int, ram_mb: int) -> bool:
        """The new share. -> False when it holds more memory than that allows, so it has to go."""
        self.percent = percent
        return True

    def sleep(self, yes: bool) -> None:
        """Everything in it stands still, or goes on where it was."""
        self.asleep = yes

    def pids(self) -> List[int]:
        return []

    def cpu(self) -> float:
        """Seconds of processor time used in it so far."""
        return 0.0

    def end(self) -> None:
        """Ends everything in it at once, also when it sleeps."""


class System:
    """What the rest needs to know from the system it runs on, and what only that can do. Not sure always counts as: somebody is there."""
    name = "STUMF OS"                                             # as it's told to the other side: "STUMF OS" or "Windows"

    def __init__(self, folder: Path, short: Path, program: Path, cage: Optional[Cage] = None):
        self._folder, self._short, self.program, self.cage = Path(folder), Path(short), Path(program), cage or Cage()
        self.warm, self.short_until = False, 0.0

    # ---- places
    @property
    def folder(self) -> Path:
        """Lasting, and only for this: keys, who gets the power, the AI's files."""
        return self._folder

    @property
    def short(self) -> Path:
        """For what needn't last longer than this program."""
        return self._short

    # ---- how the PC is
    def idle(self) -> float:
        """Seconds since the last key, mouse or touch, 0 when nobody can say."""
        return 0.0

    def busy(self) -> bool:
        """A film, sound, a call or a full screen."""
        return False

    def somebody(self) -> bool:
        return self.idle() < QUIET or self.busy()

    def battery(self) -> bool:
        """Does it run on its battery right now?"""
        return False

    def heat(self) -> Optional[float]:
        """Degrees of the warmest part, None when it can't be known."""
        return None

    def memory(self) -> Dict[str, int]:
        """{"total", "available"} in MB."""
        return {"total": 0, "available": 1 << 30}

    def boot(self) -> str:
        """Another word after every start of the PC."""
        return "-"

    def board(self) -> str:
        """board(uuid, serial) of this PC; '' when it has none, then a number is made and kept."""
        return ""

    def hardware(self) -> Dict[str, Any]:
        """{"name", "tier", "cores", "ram_mb", "gpu"}: numbers and names of parts, nothing about whose PC it is."""
        return {"name": f"{self.name} PC", "tier": "", "cores": os.cpu_count() or 1, "ram_mb": self.memory()["total"], "gpu": ""}

    def refuse(self) -> str:
        """'' where this PC may share its power this way, else why not."""
        return "" if self.program.is_file() else "The part that makes the connection isn't on this PC."

    # ---- what it does
    def pipe(self, words: List[str]) -> None:
        """Lets stumf-pipe run with these words, from now on and again whenever it ends; [] ends it."""

    def says(self) -> str:
        """The last line stumf-pipe said."""
        return ""

    def launch(self) -> "subprocess.Popen[str]":
        """Starts the program that holds the AI, in the cage, with text pipes as its input and output (work() is what it runs)."""
        raise OSError("no AI")

    def fetch(self, yes: bool) -> None:
        """The AI's file is wanted, or not now. It goes on later where it stopped."""

    def fetching(self) -> Dict[str, Any]:
        """{"state": "getting"|"error", "percent", "name", "why"} while that goes on, else {}."""
        return {}

    def forget(self) -> None:
        """Removes the AI's files."""

    # ---- how much right now
    def share(self, now: float) -> Tuple[int, str]:
        """(percent, why). `now` is ticks()."""
        if self.battery():
            return 0, "battery"
        t = self.heat()
        self.warm = t is not None and (t >= HOT or (self.warm and t >= COOL))
        if self.warm:
            return 0, "hot"
        m = self.memory()
        if m["available"] < max(500, m["total"] * 6 // 100):
            self.short_until = now + 600                          # the memory is free again the moment the AI has let go of it; it isn't taken back right away
        if now < self.short_until:
            return 0, "memory"
        return (PART, "in use") if self.somebody() else (FULL, "idle")


class Clock:
    """For a graphics chip nobody counts for: every moment its program is awake counts as work. A system that knows better brings its own (lend.py, Graphics)."""
    on = True                                                     # does the AI use a graphics chip at all?

    def used(self, pids: List[int], now: float) -> Optional[float]:
        """Seconds of its time used so far, 0 when no chip is used, None when nobody counts."""
        return None if self.on else 0.0

    def awake(self) -> bool:
        return True


class Duty:
    """Keeps what works in the cage to its share by letting it sleep in between. Needed for the graphics chip, whose time nothing else can limit, and for the
    processor where there's no cgroup for it. It goes by what was really used, not by the clock, so a long piece is followed by a long rest."""
    STEP = .04

    def __init__(self, cage: Cage, graphics: Any = None):
        self.cage, self.graphics, self.left = cage, graphics or Clock(), 0.0
        self.last: Optional[Tuple[float, float, Optional[float]]] = None

    def step(self, now: float) -> None:
        c, p = self.cage, self.cage.percent
        if p >= FULL:
            self.last, self.left = None, 0.0
            return c.sleep(False)
        if p <= 0:
            return c.sleep(True)
        gpu = self.graphics.used(c.pids(), now)
        cpu = 0.0 if c.real else c.cpu()
        was, self.last = self.last, (now, cpu, gpu)
        if was is None:
            return
        dt = now - was[0]
        blind = gpu is None or was[2] is None
        g = (0.0 if c.asleep or not self.graphics.awake() else dt) if blind else max(0.0, gpu - was[2])      # type: ignore[operator]
        self.left = min(self.left + dt * p / 100 - max(g, (cpu - was[1]) / c.cpus), .1)
        c.sleep(self.left < (-.3 if blind and not c.asleep else 0))

    def run(self, over: threading.Event) -> None:
        self.last, self.left = None, 0.0
        while not over.wait(self.STEP):
            self.step(time.monotonic())
        if self.cage.percent:
            self.cage.sleep(False)


# ---- the AI, in its cage ---------------------------------------------------------------------------------------------------------------------------
class Worker:
    """A program of its own that holds this PC's AI, so it can be kept small, stopped and ended from outside whatever it's doing. A line of JSON in, a line out."""

    def __init__(self, cage: Cage, launch: Callable[[], Any]):
        self.cage, self.launch, self.p, self.n = cage, launch, None, 0      # type: ignore[var-annotated]
        self.wait: Dict[int, Tuple[threading.Event, Dict[str, Any], Any]] = {}
        self.lock = threading.Lock()

    def alive(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def _start(self) -> None:
        self.p = self.launch()
        threading.Thread(target=self._read, args=(self.p,), daemon=True).start()

    def _read(self, p: Any) -> None:
        for ln in p.stdout:
            try:
                d = json.loads(ln)
                e, box, _ = self.wait[d.pop("n")]
            except (ValueError, KeyError, AttributeError):
                continue
            box.update(d)
            e.set()
        p.stdout.close()
        for e, _, of in list(self.wait.values()):                 # it ended: nobody waits for an answer that won't come
            if of is p:
                e.set()

    def call(self, do: str, seconds: float, **kw: Any) -> Dict[str, Any]:
        """{} when there's no answer: it took too long, or it was ended on the way."""
        with self.lock:
            try:
                if not self.alive():
                    self._start()
                self.n += 1
                n, e, box = self.n, threading.Event(), {}         # type: ignore[var-annotated]
                self.wait[n] = (e, box, self.p)
                self.p.stdin.write(json.dumps({"n": n, "do": do, **kw}) + "\n")
                self.p.stdin.flush()
            except (OSError, ValueError):                         # ValueError: its input was closed in this moment
                self.wait.pop(self.n, None)
                return {}
        try:
            if not e.wait(seconds) and do == "ask":
                self.end()
            return box
        finally:
            self.wait.pop(n, None)

    def end(self) -> None:
        p = self.p
        self.cage.end()
        if p is not None:
            try:
                p.wait(5)
                p.stdin.close()
            except (OSError, subprocess.TimeoutExpired):
                pass


def work(ai: Any, lines: Any, out: Any) -> None:
    """What the program in the cage does: `ai` is this PC's AI (brain.py's state, ask, share, stop) or None, `lines` and `out` are its input and output. Nothing goes to the drive."""
    lock = threading.Lock()

    def do(d: Dict[str, Any]) -> None:
        try:
            if ai is None:
                r = {"state": {"state": "none", "why": "This version has no AI of its own yet."}, "fault": "no ai"}
            elif d["do"] == "state":
                r = {"state": ai.state()}
            elif d["do"] == "share":
                r = {"kept": ai.share(d["percent"])}
            else:
                r = {"answer": ai.ask(d["messages"], d["max_tokens"], d.get("schema"), d["share"]), "state": ai.state()}
        except Exception as e:
            r = {"fault": type(e).__name__, "said": str(e)[:200] if isinstance(e, Stop) else ""}      # a Stop is one of our own sentences, anything else could quote the text
        with lock:
            out.write(json.dumps({"n": d["n"], **r}) + "\n")
            out.flush()
    try:
        for ln in lines:
            threading.Thread(target=do, args=(json.loads(ln),), daemon=True).start()
    finally:
        if ai is not None:
            ai.stop()


# ---- the whole of it -------------------------------------------------------------------------------------------------------------------------------
class Lend:
    def __init__(self, system: System, stay: bool = False, graphics: Any = None):
        self.sys, self.cage, self.stay = system, system.cage, stay
        self.worker, self.duty = Worker(self.cage, system.launch), Duty(self.cage, graphics)
        self.lock, self.one = threading.RLock(), threading.Lock()
        for d in (system.folder, system.short):
            d.mkdir(parents=True, exist_ok=True)
        self.said = ""                                            # the last thing worth saying on the page
        self.pause, self.pair_, self.link_ = load(self.f("pause")), load(self.f("paired")), load(self.f("link"))
        self.pair_ = self.pair_ if all(self.pair_.get(k) for k in ("id", "who", "token")) else {}
        self.desk: Dict[str, Any] = {}                            # {"key", "secret", "allow", "sits", "until", "tries", "since"} while this PC waits for its turn
        self.done = {"jobs": 0, "secs": 0, **load(self.f("done"))}
        self.now_: Tuple[int, str] = (0, "off")
        self.ai: Dict[str, Any] = {"state": "none"}
        self.heard = False                                        # has the AI said anything about itself yet
        self.asking, self.sent_away = threading.Lock(), ""
        self.asked_ai = self.last_job = time.monotonic() - 1000
        self.job: Dict[str, Any] = {}                             # the one being worked on, or the last one with its answer, for five minutes, in memory
        self.hits: Deque[float] = deque()
        self.wrong: Deque[float] = deque()
        self.used, self.opened = time.monotonic(), ticks()
        self.hw = system.hardware()
        self.web = Web(("127.0.0.1", 0), Door)
        self.web.lend = self
        self.port = self.web.server_port
        if self.pair_:
            self._open()
        elif self.link_:
            self._sit(self.link_)

    def f(self, name: str) -> Path:
        """The lasting files: paired, link, pause, done (JSON), key, and the marks stopped and number."""
        return self.sys.folder / (name if name in ("key", "stopped", "number") else name + ".json")

    # ---- the way in: at the desk until somebody comes, then the lasting one
    def _listen(self, key: Path, allow: str) -> None:
        """The other side is reached through the public relays only, so neither PC learns the other's internet address."""
        self.sys.pipe(["listen", "--relay-only", "--key", str(key), "--to", f"127.0.0.1:{self.port}", *(["--allow", allow] if allow else [])])

    def _open(self) -> None:
        """The door for the one STUMF that was let in."""
        self.desk, self.opened = {}, ticks()
        gone(self.sys.short / "desk.key")
        self._listen(self.f("key"), self.pair_["id"])

    def _sit(self, k: Dict[str, Any]) -> None:
        try:
            self.desk = {"key": bytes.fromhex(k["key"]), "secret": bytes.fromhex(k["secret"]), "allow": str(k.get("allow") or ""), "sits": False, "until": 0.0, "tries": 0, "since": ticks()}
        except (KeyError, TypeError, ValueError):
            self.link_, self.desk = {}, {}
            return gone(self.f("link"))
        self._turn()

    def _turn(self, rest: float = 0) -> None:
        """Every PC with the same word sits at the same desk, so it steps away now and then: 90 seconds there, a random while away."""
        d = self.desk
        d["sits"] = not rest and not d["sits"]
        d["until"], d["tries"] = ticks() + (rest or (SITS if d["sits"] else random.uniform(*AWAY))), 0
        if d["sits"]:
            f = self.sys.short / "desk.key"
            try:
                save(f, d["key"], True)
            except OSError:                                       # no room at all: tried again at the next turn
                return
            self._listen(f, d["allow"])
        else:
            self.sys.pipe([])

    def link(self, text: Any, by_hand: bool = True) -> None:
        """With the link word or the whole line: from now on this PC waits for its STUMF, by itself, for as long as it takes. By hand it also ends an earlier
        "Stop and remove"; without a hand (the line on a stick, at the start) it never does. Raises Stop."""
        why = self.sys.refuse()
        if why:
            raise Stop(why)
        word, them = read_line(text)
        if not word:
            raise Stop(WORD)
        key, secret = derive(word)
        with self.lock:
            if self.f("stopped").exists() and not by_hand:
                raise Stop("Sharing was stopped on this PC. It starts again when somebody types the link word here.")
            if self.pair_ and (self.pair_.get("came") or not self.link_):
                raise Stop(f"This PC already shares its power with {self.pair_['who']}. Press Stop and remove first.")
            k = {"key": key.hex(), "secret": secret.hex(), "allow": them}
            if self.desk and k == {x: self.link_.get(x) for x in k}:
                return                                            # the same word again: it keeps its place
            try:
                save(self.f("link"), k, True)
            except OSError:
                raise Stop("This PC's drive is full, so it can't remember the link word. Make some room and try again.") from None
            gone(self.f("stopped"), self.f("paired"))
            self.link_, self.pair_, self.said = k, {}, ""
            self.look()
            self._sit(k)

    def number(self, secret: bytes) -> str:
        """The same for this PC in every system on it, and only for whoever knows the word: a fingerprint, not the number itself."""
        own = self.sys.board()
        if not own:
            f = self.f("number")
            try:
                own = f.read_text().strip()
            except (OSError, UnicodeDecodeError):
                own = ""
            if not own:
                own = secrets.token_hex(16)
                try_save(f, own.encode(), True)
        return sign(secret, "pc", own)[:16]

    def let_in(self, d: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """/pair: it's the right one when it knows what only the word tells."""
        with self.lock:
            if self.pair_ or not self.desk or not self.desk["sits"]:
                return 403, {"ok": False, "why": "not waiting"}
            i, who, n, mac = (d.get(k) for k in ("id", "who", "n", "mac"))
            ok = set(d) == {"v", "id", "who", "n", "mac"} and d["v"] == 2 and all(isinstance(x, str) for x in (i, who, n, mac)) and re.fullmatch(r"[0-9a-f]{64}", i) and re.fullmatch(r"[0-9a-f]{32,128}", n) and len(who) <= 200
            secret, allow = self.desk["secret"], self.desk["allow"]
            if not ok or allow not in ("", i) or not hmac.compare_digest(sign(secret, "pair", i, who, n).encode(), mac.encode("utf-8", "replace")):
                self.desk["tries"] += 1
                if self.desk["tries"] >= TRIES:
                    self._turn(REST)
                return 403, {"ok": False, "why": "wrong"}
            try:
                save(self.f("key"), secrets.token_bytes(32), True)      # a new one each time, so two pairings can't be connected with each other
                own = subprocess.run([str(self.sys.program), "id", "--key", str(self.f("key"))], capture_output=True, text=True, errors="replace", timeout=20, stdin=subprocess.DEVNULL,
                                     **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {})).stdout.strip()      # type: ignore[attr-defined,call-overload]
                if not re.fullmatch(r"[0-9a-f]{64}", own):
                    raise OSError("no id")
                token = secrets.token_hex(32)
                p = {"id": i, "who": name_of(who) or "Somebody", "since": int(time.time()), "token": hashlib.sha256(token.encode()).hexdigest(), "pc": self.number(secret), "came": False}
                save(self.f("paired"), p, True)
            except (OSError, subprocess.TimeoutExpired):          # a full drive: nothing has changed, and it goes on waiting
                return 500, {"ok": False, "why": "fault"}
            self.pair_, self.desk, self.said, self.opened = p, {}, "", ticks()
            t = threading.Timer(AFTER, self._after_pair, (i,))    # when the answer is on its way: the desk closes, the lasting door opens
            t.daemon = True
            t.start()
            return 200, {"id": own, "token": token, "name": self.hw["name"], "pc": p["pc"], "system": self.sys.name, "mac": sign(secret, "paired", own, token, n)}

    def _after_pair(self, i: str) -> None:
        with self.lock:
            if self.pair_.get("id") == i:
                self._open()

    def end(self, why: str = "", stopped: bool = False) -> None:
        """Ends the sharing, from either side. Its keys, its AI and the file of it go. `stopped`: by whoever is at this PC, so it never begins again by itself."""
        with self.lock:
            self.pair_, self.link_, self.desk, self.pause, self.job, self.said, self.now_, self.ai = {}, {}, {}, {}, {}, why, (0, "off"), {"state": "none"}
            self.sys.fetch(False)
            gone(self.sys.short / "desk.key", *(self.f(x) for x in ("paired", "link", "key", "pause", "done")))
            if stopped:
                try_save(self.f("stopped"), b"Stopped by whoever is at this PC.\n")
            self.done = {"jobs": 0, "secs": 0}
            self.sys.pipe([])
        self.worker.end()
        self.sys.forget()

    def knows(self, header: str) -> bool:
        """The password every request has to bring. Only its fingerprint is on this PC."""
        t = header[7:] if header.startswith("Bearer ") else ""
        ok = hmac.compare_digest(hashlib.sha256(t.encode("utf-8", "replace")).hexdigest(), str(self.pair_.get("token") or "-"))
        if ok and not self.pair_.get("came"):
            with self.lock:
                if self.pair_:
                    self.pair_["came"], self.link_ = True, {}     # from here on the word isn't needed any more
                    if try_save(self.f("paired"), self.pair_, True):
                        gone(self.f("link"))
        return ok

    def often(self, q: Deque[float], t: float, most: int) -> bool:
        with self.lock:
            while q and t - q[0] > 60:
                q.popleft()
            if len(q) <= most:
                q.append(t)
            return len(q) > most

    # ---- the share
    def paused_for(self) -> float:
        """Seconds the pause still lasts, inf until the next start or until it's switched on, 0 when there's none. A clock that was set doesn't change it."""
        p = self.pause
        if not p:
            return 0
        same = p.get("boot") == self.sys.boot()
        if p.get("for") == "hours":
            try:
                left = p["ticks"] - ticks() if same else min(p["until"] - time.time(), p["secs"])
            except (KeyError, TypeError):
                left = 0
        else:
            left = float("inf") if same or p.get("for") == "always" else 0
        if left <= 0:
            self.pause = {}
            gone(self.f("pause"))
        return max(0, left)

    def look(self) -> Tuple[int, str]:
        """How much right now, and why. What changed counts at once, for the answer being written too."""
        with self.lock:
            new = (0, "off") if not self.pair_ else (0, "paused") if self.paused_for() else self.sys.share(ticks())
            was, self.now_ = self.now_, new
            if new[0] != was[0] or self.cage.percent != new[0]:
                fits = self.cage.set(new[0], self.hw["ram_mb"])
                if not fits or new[1] in ("paused", "battery", "memory", "off"):
                    self.sent_away = new[1]
                    threading.Thread(target=self.worker.end, daemon=True).start()       # it lets go of the memory too
                elif new[1] == "hot":
                    self.cage.sleep(True)                         # goes on where it was, once it has cooled
                else:
                    if not self.one.locked():
                        self.cage.sleep(False)
                    if self.worker.alive():
                        threading.Thread(target=self._tell_ai, args=(new[0],), daemon=True).start()
                if not new[0] and new[1] != "hot":
                    self.sys.fetch(False)
            return new

    def _tell_ai(self, percent: int) -> None:
        """It may be too big for the smaller share, on the graphics card too: then it's gone at once, and the next question starts a smaller one."""
        if self.worker.call("share", 10, percent=percent).get("kept") is False and self.now_[0] == percent:
            self.sent_away = self.now_[1]
            self.worker.end()

    def ai_now(self) -> Dict[str, Any]:
        """Its own word for how it is, asked for in the background every few seconds and never while it works or rests."""
        g = self.sys.fetching()
        if g.get("state") in ("getting", "error"):
            return g
        t = time.monotonic()
        if self.now_[0] and not self.one.locked() and t - self.asked_ai > (3 if self.ai.get("state") != "ready" else 60):
            self.asked_ai = t
            threading.Thread(target=self._ask_ai, daemon=True).start()
        return self.ai

    def _ask_ai(self) -> None:
        if self.asking.acquire(blocking=False):
            try:
                self._ai(self.worker.call("state", 20))
            finally:
                self.asking.release()

    def _ai(self, d: Dict[str, Any]) -> None:
        s = d.get("state")
        if isinstance(s, dict):
            self.heard = True
            self.ai = {k: s[k] for k in ("id", "name", "state", "tok_s", "percent", "why") if isinstance(s.get(k), (str, int, float))}

    def ask(self, d: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        bad = check(d)
        if bad:
            return 400, {"ok": False, "why": bad}
        with self.lock:
            same = self.job if self.job.get("id") == d["id"] and (not self.job["over"].is_set() or time.monotonic() - self.job["t"] < 300) else None
        if self.ai_now().get("state") == "getting":
            return 200, {"ok": False, "why": "no ai"}
        if same:                                                  # the line broke on the way and it asks for the same once more
            same["over"].wait(LONGEST)
            return 200, same["out"]
        if not self.one.acquire(blocking=False):
            return 200, {"ok": False, "why": "busy"}
        job: Dict[str, Any] = {"id": d["id"], "over": threading.Event(), "out": {"ok": False, "why": "stopped"}, "t": time.monotonic()}
        over, t = threading.Event(), time.monotonic()
        try:
            self.job = job
            percent, why = self.look()
            if not percent:
                job["out"] = {"ok": False, "why": why}
                return 200, job["out"]
            self.sent_away = ""
            threading.Thread(target=self.duty.run, args=(over,), daemon=True).start()
            had = self.cage.cpu()
            r = self.worker.call("ask", LONGEST, messages=d["messages"], max_tokens=d["max_tokens"], schema=d.get("schema"), share=percent)
            secs = time.monotonic() - t
            self._ai(r)
            a = r.get("answer")
            if isinstance(a, dict) and isinstance(a.get("text"), str):
                job["out"] = {"ok": True, "text": a["text"], "tokens": int(a.get("tokens") or 0), "secs": round(secs, 2), "model": str(self.ai.get("id") or "")}
                now_s = self.cage.cpu()
                if now_s > had:                                  # a system that can't count says nothing, never "0"
                    job["out"]["used_s"] = round(now_s - had, 2)
                self.done = {"jobs": self.done["jobs"] + 1, "secs": round(self.done["secs"] + secs)}
                if self.pair_:
                    try_save(self.f("done"), self.done)
            else:
                now = self.look()
                job["out"] = {"ok": False, "why": now[1] if not now[0] else "no ai" if r.get("fault") == "no ai" or self.ai.get("state") in ("none", "getting", "error") else "too long" if secs >= LONGEST else self.sent_away or "fault", **({"said": r["said"]} if r.get("said") else {})}
            return 200, job["out"]
        finally:
            over.set()
            self.last_job = job["t"] = time.monotonic()
            job["over"].set()
            self.one.release()

    def state(self) -> Dict[str, Any]:
        """For the other side: GET /state."""
        p, why = self.look()
        h = self.hw
        return {"v": 2, "name": h["name"], "tier": h["tier"], "cores": h["cores"], "ram_mb": h["ram_mb"], "gpu": h["gpu"], "ai": self.ai_now(), "share": {"percent": p, "why": why}, "done": self.done,
                "pc": self.pair_.get("pc", ""), "system": self.sys.name}

    # ---- the side of whoever is at this PC
    def mine(self) -> Dict[str, Any]:
        """For the icon and the page. `short` is the icon's one line, `text` a sentence."""
        with self.lock:
            p, why = self.look()
            x, left = self.pair_, self.paused_for()
            d = {"on": True, "paired": bool(x), "waiting": bool(self.desk), "who": x.get("who", ""), "since": x.get("since"), "percent": p, "why": why, "until": time.time() + left if 0 < left < float("inf") else 0, "pause": self.pause.get("for", ""),
                 "said": self.said, "pipe": self.sys.says() if x or self.desk else "", "waited": round(ticks() - self.desk["since"]) if self.desk else 0, "stopped": self.f("stopped").exists(),
                 "ai": self.ai_now() if x else {"state": "none"}, "done": self.done, "came": bool(x.get("came"))}
        return {**d, "short": short(d), "text": sentence(d)}

    def rest(self, how: Any) -> None:
        now = {"boot": self.sys.boot(), "ticks": ticks()}
        if how in ("start", "always"):
            p: Dict[str, Any] = {"for": how, **now}
        else:
            try:
                h = float(how)
            except (TypeError, ValueError):
                raise Stop('Pause for a number of hours, or "start" (until the next start).') from None
            if not 0 < h <= 24 * 366:
                raise Stop("That's not a number of hours a pause can have.")
            p = {"for": "hours", **now, "ticks": now["ticks"] + h * 3600, "until": time.time() + h * 3600, "secs": h * 3600}
        self.pause = p                                            # it counts from here on, also when a full drive can't remember it
        try_save(self.f("pause"), p)
        self.look()

    def command(self, d: Dict[str, Any]) -> Dict[str, Any]:
        """What whoever is at this PC may ask for, without a password; there is no switch for anybody else to take that away. {"do": "state" | "link" (with "line") |
        "pause" (with "for") | "resume" | "stop" | "leave"} -> mine() or {"ok": False, "error"}. "leave" ends it because this PC is something else from now on, so it isn't marked as stopped."""
        do = d.get("do")
        if do not in ("state", "link", "pause", "resume", "stop", "leave"):
            return {"ok": False, "error": "There's no such thing."}
        self.used = time.monotonic()
        try:
            if do == "link":
                self.link(d.get("line"), d.get("by_hand") is not False)
            elif do == "pause":
                self.rest(d.get("for", 1))
            elif do == "resume":
                self.pause = {}
                gone(self.f("pause"))
            elif do in ("stop", "leave"):
                self.end(stopped=do == "stop")
            return {"ok": True, **self.mine()}
        except Stop as e:
            return {"ok": False, "error": str(e)}

    # ---- all the time
    def tidy(self) -> bool:
        """Every half second. -> False when there's nothing to do here any more."""
        with self.lock:
            p = self.pair_
            if p and not p.get("came") and self.link_ and ticks() - self.opened > CONFIRM:       # it was let in and never came back: this PC goes back to the desk
                self.pair_ = p = {}
                gone(self.f("paired"), self.f("key"))
                self.look()
                self._sit(self.link_)
            elif self.desk and ticks() > self.desk["until"]:
                self._turn()
            elif self.link_ and not p and not self.desk:          # whatever went wrong on the way there: who has a word waits at the desk
                self._sit(self.link_)
        if p:
            now = self.look()
            t = time.monotonic()
            if self.worker.alive() and not self.one.locked() and t - max(self.last_job, self.asked_ai) > 600:
                self.worker.end()
            if now[0] and self.ai_now().get("state") == "none" and self.heard and "no AI" not in str(self.ai.get("why")):
                self.sys.fetch(True)
            return True
        return bool(self.desk) or self.stay or time.monotonic() - self.used < 120

    def serve(self) -> None:
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        try:
            while True:
                try:
                    if not self.tidy():
                        return
                except OSError:                                   # a full drive or a file that's gone must not end it
                    pass
                time.sleep(.5)
        finally:
            self.worker.end()


def clock(t: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(t)).lstrip("0")


def short(d: Dict[str, Any]) -> str:
    """One line, for resting on the icon and for the top of its menu."""
    if d["waiting"]:
        return "Waiting for the internet" if str(d.get("pipe")).startswith("offline") else "Waiting for your STUMF"
    if not d["paired"]:
        return "Not sharing"
    if d["why"] == "paused":
        return "Paused until " + ("the next start" if d["pause"] == "start" else "you press Go on" if d["pause"] == "always" else clock(d["until"]))
    return f"Sharing {d['percent']}% with {d['who']}" if d["percent"] else f"Resting: {RESTS.get(d['why'], d['why'])}"


def sentence(d: Dict[str, Any]) -> str:
    """What short() leaves open, for the page: read after it."""
    if d["waiting"]:
        if str(d.get("pipe")).startswith("offline"):
            return "This PC isn't on the internet yet. It links itself as soon as it is."
        return "Your STUMF hasn't come yet. Look whether the link word is still the one it shows, and type it again if not." if d["waited"] > LONGER else "This can take up to 5 minutes; you can go on."
    if not d["paired"]:
        return d.get("said") or PLAIN["off"]
    return PLAIN[d["why"]]


def check(d: Dict[str, Any]) -> str:
    """'' when a question is one, else what's wrong with it."""
    m, n, s = d.get("messages"), d.get("max_tokens"), d.get("schema")
    if set(d) - {"id", "messages", "max_tokens", "schema"} or not isinstance(d.get("id"), str) or not 0 < len(d["id"]) <= 100:
        return "bad question"
    if not isinstance(m, list) or not 0 < len(m) <= 60 or not all(isinstance(x, dict) and set(x) == {"role", "content"} and x["role"] in ("system", "user", "assistant") and isinstance(x["content"], str) for x in m):
        return "bad messages"
    if sum(len(x["content"]) for x in m) > TEXT:
        return "too much text"
    if not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= TOKENS:
        return "bad max_tokens"
    return "bad schema" if s is not None and (not isinstance(s, dict) or len(json.dumps(s)) > 20_000) else ""


# ---- the door for the other side -------------------------------------------------------------------------------------------------------------------
class Web(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"                        # there it would let another program sit on the same port
    request_queue_size = 32
    lend: Lend

    def __init__(self, *a: Any):
        self.room = threading.Semaphore(12)
        super().__init__(*a)

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.room.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.room.release()

    def handle_error(self, *_a: Any) -> None:
        pass                                                      # a report of a fault could hold a piece of what was asked


class Door(BaseHTTPRequestHandler):
    """Only 127.0.0.1, only JSON, only four things. A page in this PC's browser gets nothing here: it can't bring the password, and a request that says it's from a page is refused before that."""
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "stumf-lend", ""
    timeout = 20
    server: Web

    def log_message(self, *_a: Any) -> None:
        pass

    def say(self, status: int, d: Dict[str, Any]) -> None:
        b = json.dumps(d).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(b))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True
        self.wfile.write(b)

    def body(self) -> Dict[str, Any]:
        """Raises ValueError when it isn't one plain JSON object of a sensible size."""
        n = self.headers.get("Content-Length") or ""
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"\d{1,7}", n) or int(n) > BODY:
            raise ValueError("size")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise ValueError("type")

        def never(_c: str) -> Any:
            raise ValueError("number")
        d = json.loads(self.rfile.read(int(n)).decode("utf-8"), parse_constant=never)
        if not isinstance(d, dict):
            raise ValueError("object")
        return d

    def go(self) -> None:
        L, h, t = self.server.lend, self.headers, time.monotonic()
        if h.get("Origin") or h.get("Referer") or h.get("Cookie") or h.get("Sec-Fetch-Site") or not re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", h.get("Host") or ""):
            return self.say(403, {"ok": False, "why": "not for web pages"})
        want = {"/pair": "POST", "/ask": "POST", "/bye": "POST", "/state": "GET"}.get(self.path)
        if want != self.command:
            return self.say(404, {"ok": False, "why": "nothing here"})
        if self.path != "/pair" and not L.knows(h.get("Authorization") or ""):
            return self.say(429 if L.often(L.wrong, t, 30) else 401, {"ok": False, "why": "not let in"})
        if L.often(L.hits, t, 240):                               # counted only for who knows the password, so nobody else's noise locks that one out
            return self.say(429, {"ok": False, "why": "too often"})
        try:
            d = self.body() if want == "POST" else {}
        except (ValueError, RecursionError):
            return self.say(400, {"ok": False, "why": "bad request"})
        if self.path == "/state":
            return self.say(200, L.state())
        if self.path == "/ask":
            return self.say(*L.ask(d))
        if self.path == "/pair":
            return self.say(*L.let_in(d))
        who = L.pair_.get("who", "")
        self.say(200, {"ok": True})
        self.wfile.flush()
        t2 = threading.Timer(AFTER, lambda: L.end(f"{who} doesn't use this PC any more. Nothing is shared."))
        t2.daemon = True
        t2.start()

    do_GET = do_POST = go
