"""Lent power: somebody else's PC, set up by the owner of a STUMF, helps that STUMF with its processor and graphics chip, openly.

  * nothing of the owner's is on this PC, only a name to show and the fingerprint of a password. What it's asked is public text; questions and answers
    stay in memory for as long as they're worked on and are never written to a file or a log, only how many there were.
  * whoever sits at the PC sees it and can pause or end it, without a password: state(), pause(), resume(), stop() here, `stumf-os lend` in a terminal.
  * 100% while nobody has been at it for 5 minutes, 30% while somebody is, 0 while it's paused, on its battery, too warm or short of memory.

How it runs (docs/DEVICES.md): an account of its own, stumf-lend, that isn't a person's and can't see anybody's home folder. Three units:
  stumf-lend.service        this file's Lend: answers the desktop on a small socket and the other PC on 127.0.0.1; has no network of its own
  stumf-lend-pipe.service   stumf-pipe, the only one with a network: from the one PC that was let in to that one port, encrypted end to end
  stumf-lend-get.service    fetches the AI's file, once, then ends
The AI works in a cage of its own inside the first one (a cgroup), where its share can change at any moment, also in the middle of an answer."""
from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from .common import INSTALL, LIB, Stop, charger, memory, read_json, run, temperature, write_json, write_text
from .live import is_live

VAR = Path(os.environ.get("STUMFOS_LEND_VAR", "/var/lib/stumf-lend"))      # lasting: who gets the power, this PC's key, the AI's file
RUN = Path(os.environ.get("STUMFOS_LEND_RUN", "/run/stumf-lend"))          # in memory only
SOCK = Path(os.environ.get("STUMFOS_LEND_SOCK", "/run/stumf-lend.sock"))
PIPE = LIB / "bin/stumf-pipe"
SIGNS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"        # Crockford's base 32: no I, L, O or U to misread
GOOD_FOR, TRIES, CONFIRM = 1800, 5, 900           # seconds a code is good, wrong tries before it's used up, seconds until the other PC has to have come back
QUIET, PART, FULL = 300, 30, 100                  # seconds without a touch until nobody is at the PC; percent while somebody is; percent while nobody is
AFTER = 1.5                                       # seconds an answer has to get away before the way it goes by is closed
HOT, COOL = 82, 70                                # degrees: rests from here on, works again below that
BODY, TEXT, TOKENS, LONGEST = 200_000, 180_000, 1500, 900      # bytes of a request, letters of all messages, words of an answer, seconds of a job
PLAIN = {"idle": "Nobody is at the PC, so it helps with all it has.", "in use": "Somebody is at the PC, so it helps with 30%.", "paused": "Paused.", "battery": "It rests while the PC runs on its battery.",
         "hot": "It rests until the PC has cooled down.", "memory": "It rests because the PC needs its memory.", "off": "This PC lends nothing."}


# ---- the code --------------------------------------------------------------------------------------------------------------------------------------
def new_code() -> str:
    c = "".join(secrets.choice(SIGNS) for _ in range(12))
    return f"{c[:4]}-{c[4:8]}-{c[8:]}"


def clean(code: Any) -> str:
    """The 12 signs however they were typed: small letters, spaces, an O for a zero. '' when it can't be a code."""
    t = re.sub(r"[\s-]", "", str(code)).upper().replace("O", "0").replace("I", "1").replace("L", "1")
    return t if len(t) == 12 and set(t) <= set(SIGNS) else ""


def derive(code: str) -> Tuple[bytes, bytes]:
    """The key this PC listens with until it's paired, and the secret both sides show they know. Slow on purpose: 32 MB and a tenth of a second a guess."""
    k = hashlib.scrypt(clean(code).encode(), salt=b"stumf-lend-1", n=2 ** 15, r=8, p=1, maxmem=64 << 20, dklen=64)
    return k[:32], k[32:]


def sign(secret: bytes, *parts: str) -> str:
    return hmac.new(secret, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def name_of(t: Any) -> str:
    """A name somebody else sent, safe to show: one line, no signs that turn the text around, not long."""
    return re.sub(r"\s+", " ", "".join(c for c in str(t) if c.isprintable() and c != "|" and not "\u200b" <= c <= "\u206f")).strip()[:40]


# ---- how much right now ----------------------------------------------------------------------------------------------------------------------------
class Eyes:
    """What says whether somebody is at this PC, and whether it can work at all. Everything it reads hangs under `root`, so tests use made-up PCs."""

    def __init__(self, root: Path = Path("/"), temp: Callable[[], Optional[float]] = temperature, mem: Callable[[], Dict[str, int]] = memory):
        self.root, self.temp, self.mem = root, temp, mem
        self.told: Dict[int, Tuple[int, float, bool]] = {}       # a session's own word, by its open line: whose it is, since when nobody touched it, is a film or a full screen on
        self.hot, self.short_until = False, 0.0

    def sessions(self) -> List[Dict[str, str]]:
        """Who is signed in at the PC's own screen or a console, from logind's list. The sign-in screen itself is nobody."""
        out = []
        for f in (self.root / "run/systemd/sessions").glob("*"):
            try:
                d = dict(x.split("=", 1) for x in f.read_text().splitlines() if "=" in x) if f.suffix != ".ref" else {}
            except OSError:
                continue
            if d.get("CLASS", "").startswith("user") and d.get("STATE") != "closing" and d.get("SEAT"):
                out.append(d)
        return out

    def sound(self) -> bool:
        for f in self.root.glob("proc/asound/card*/pcm*p/sub*/status"):
            try:
                if "RUNNING" in f.read_text():
                    return True
            except OSError:
                pass
        return False

    def somebody(self, now: float) -> bool:
        """Not sure counts as yes: a desktop that says nothing about itself has somebody at it."""
        for s in self.sessions():
            uid = int(s.get("UID") or -1)
            words = [w for w in self.told.values() if w[0] == uid]
            if words:
                if any(busy or now - since < QUIET for _, since, busy in words):
                    return True
            elif s.get("TYPE") == "tty":
                try:
                    if now - os.stat(self.root / "dev" / (s.get("TTY") or f"tty{s.get('VTNR')}")).st_atime < QUIET:
                        return True
                except OSError:
                    return True
            else:
                return True
        return self.sound()

    def share(self, now: float) -> Tuple[int, str]:
        if charger(self.root / "sys/class/power_supply") is False:
            return 0, "battery"
        t = self.temp()
        self.hot = t is not None and (t >= HOT or (self.hot and t >= COOL))
        if self.hot:
            return 0, "hot"
        m = self.mem()
        if m["available"] < max(500, m["total"] * 6 // 100):
            self.short_until = now + 600                          # the memory is free again the moment the AI has let go of it; it isn't taken back right away
        if now < self.short_until:
            return 0, "memory"
        return (PART, "in use") if self.somebody(now) else (FULL, "idle")


class Cage:
    """The corner of the PC the AI works in: a cgroup of this service's own (Delegate=yes in its unit), so the share needs no administrator. It's changed
    in a few milliseconds for everything inside. On a system without that, stopping and starting its programs does the same, a little less smoothly."""

    def __init__(self, own: Optional[Path] = None, cpus: int = 0):
        self.cpus, self.leader, self.percent, self.asleep = cpus or os.cpu_count() or 1, 0, FULL, False
        if own is None:
            try:
                rel = next(x[3:] for x in Path("/proc/self/cgroup").read_text().splitlines() if x.startswith("0::"))
                own = Path("/sys/fs/cgroup") / rel.strip("/")
                own = own.parent if own.name == "srv" else own
            except (OSError, StopIteration):
                own = Path("/nowhere")
        self.at = own / "work"
        try:
            self.at.mkdir(exist_ok=True)
            (own / "cgroup.subtree_control").write_text("+cpu +memory")
            (self.at / "cpu.max").write_text("max 100000")
            self.real = True
        except OSError:
            self.real = False

    def _put(self, f: str, v: Any) -> bool:
        try:
            (self.at / f).write_text(str(v))
            return True
        except OSError:
            return False

    def enter(self) -> str:
        return str(self.at / "cgroup.procs") if self.real else ""

    def pids(self) -> List[int]:
        if self.real:
            try:
                return [int(x) for x in (self.at / "cgroup.procs").read_text().split()]
            except OSError:
                return []
        under: Dict[int, List[int]] = {}
        for f in Path("/proc").glob("[0-9]*/stat") if self.leader else ():
            try:
                under.setdefault(int(f.read_text().rpartition(")")[2].split()[1]), []).append(int(f.parent.name))
            except (OSError, ValueError, IndexError):
                continue
        out = [self.leader] if self.leader and Path(f"/proc/{self.leader}").exists() else []
        for p in out:                                             # it, what it started, and what that started
            out += under.get(p, [])
        return out

    def held(self) -> int:
        """MB of memory in there now."""
        try:
            return int((self.at / "memory.current").read_text()) >> 20 if self.real else 0
        except (OSError, ValueError):
            return 0

    def set(self, percent: int, ram_mb: int) -> bool:
        """-> False when what's in there holds more memory than its new share, so it has to go."""
        self.percent = percent
        if not self.real:
            return True
        room = max(400, ram_mb * (PART if percent <= PART else 75) // 100)
        fits = self.held() <= room
        if percent:
            self._put("cpu.max", "max 100000" if percent >= FULL else f"{max(1000, self.cpus * percent * 1000)} 100000")
        if fits:
            self._put("memory.max", room << 20)
        return fits

    def sleep(self, yes: bool) -> None:
        if yes == self.asleep:
            return
        self.asleep = yes
        if self.real and self._put("cgroup.freeze", int(yes)):
            return
        for p in self.pids():
            _kill(p, signal.SIGSTOP if yes else signal.SIGCONT)

    def end(self) -> None:
        L = self.pids()
        if not (self.real and self._put("cgroup.kill", 1)):
            for p in L:
                _kill(p, signal.SIGKILL)
        self.sleep(False)

    def cpu(self) -> float:
        """Seconds of processor time used in there so far."""
        if self.real:
            try:
                return int((self.at / "cpu.stat").read_text().split()[1]) / 1e6
            except (OSError, ValueError, IndexError):
                return 0.0
        n = 0
        for p in self.pids():
            try:
                w = Path(f"/proc/{p}/stat").read_text().rpartition(")")[2].split()
                n += int(w[11]) + int(w[12])
            except (OSError, ValueError, IndexError):
                pass
        return n / os.sysconf("SC_CLK_TCK")


def _kill(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except OSError:
        pass


class Graphics:
    """How long the graphics chip has worked for some programs, from the kernel's own count for each of them. A driver without that count: every moment they
    were awake counts, and it works in longer turns, so that a piece that goes on into the rest weighs little."""

    def __init__(self, proc: Path = Path("/proc")):
        self.proc, self.files, self.fresh, self.uses = proc, [], 0.0, []      # type: ignore[var-annotated]

    def _find(self, pids: List[int]) -> None:
        self.files, self.uses = [], []
        for p in pids:
            try:
                L = list((self.proc / str(p) / "fd").iterdir())
            except OSError:
                continue
            for f in L:
                try:
                    to = os.readlink(f)
                except OSError:
                    continue
                if to.startswith(("/dev/dri/", "/dev/nvidia", "/dev/kfd")):
                    self.uses += [p] if p not in self.uses else []
                    self.files.append(self.proc / str(p) / "fdinfo" / f.name)

    def awake(self) -> bool:
        """Is one of them running at all? The AI's own keeper may have put it to sleep for its share already (brain.py, serve)."""
        for p in self.uses:
            try:
                if (self.proc / str(p) / "stat").read_text().rpartition(")")[2].split()[0] != "T":
                    return True
            except (OSError, IndexError):
                pass
        return False

    def used(self, pids: List[int], now: float) -> Optional[float]:
        """Seconds so far, 0 when no graphics chip is open, None when it's open and nobody counts."""
        if now - self.fresh > 1:
            self.fresh = now
            self._find(pids)
        if not self.uses:
            return 0.0
        seen: Dict[str, float] = {}
        for f in self.files:
            try:
                t = f.read_text()
            except OSError:
                continue
            ns = [int(x) for x in re.findall(r"^drm-engine-(?!capacity)[\w-]+:\s*(\d+) ns", t, re.M)]
            if ns:
                m = re.search(r"^drm-client-id:\s*(\S+)", t, re.M)
                seen[m[1] if m else str(f)] = max(ns) / 1e9
        return sum(seen.values()) if seen else None


class Duty:
    """Keeps what works in the cage to its share by letting it sleep in between. Needed for the graphics chip, whose time nothing else can limit, and for the
    processor where there's no cgroup for it. It goes by what was really used, not by the clock, so a long piece is followed by a long rest."""
    STEP = .04

    def __init__(self, cage: Cage, graphics: Optional[Graphics] = None):
        self.cage, self.graphics, self.left = cage, graphics or Graphics(), 0.0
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
    """A program of its own that holds this PC's AI (stumfos/brain.py), so it can be kept small, stopped and ended from outside whatever it's doing."""

    def __init__(self, cage: Cage, brain: str):
        self.cage, self.brain, self.p, self.n = cage, brain, None, 0      # type: ignore[var-annotated]
        self.wait: Dict[int, Tuple[threading.Event, Dict[str, Any]]] = {}
        self.lock = threading.Lock()

    def alive(self) -> bool:
        return self.p is not None and self.p.poll() is None

    def _start(self) -> None:
        env = {"PATH": "/usr/bin:/usr/sbin", "LANG": "C.UTF-8", "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(RUN), "XDG_RUNTIME_DIR": str(RUN),
               **brain_env(), **{k: v for k, v in os.environ.items() if k.startswith(("STUMFOS_", "STUMF_LEND_"))}}
        # its words go nowhere: a fault's report could hold a piece of the text it was reading
        self.p = subprocess.Popen([sys.executable, "-m", "stumfos.lend", "worker", self.brain, self.cage.enter()], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, env=env, cwd="/", start_new_session=True)
        self.cage.leader = self.p.pid
        threading.Thread(target=self._read, args=(self.p,), daemon=True).start()

    def _read(self, p: Any) -> None:
        for ln in p.stdout:
            try:
                d = json.loads(ln)
                e, box = self.wait[d.pop("n")]
            except (ValueError, KeyError, AttributeError):
                continue
            box.update(d)
            e.set()
        p.stdout.close()
        for e, _ in list(self.wait.values()):                     # it ended: nobody waits for an answer that won't come
            e.set()

    def call(self, do: str, seconds: float, **kw: Any) -> Dict[str, Any]:
        """{} when there's no answer: it took too long, or it was ended on the way."""
        with self.lock:
            try:
                if not self.alive():
                    self._start()
                self.n += 1
                n, e, box = self.n, threading.Event(), {}         # type: ignore[var-annotated]
                self.wait[n] = (e, box)
                self.p.stdin.write(json.dumps({"n": n, "do": do, **kw}) + "\n")
                self.p.stdin.flush()
            except OSError:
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


def worker(brain: str, enter: str) -> int:
    """Inside the cage. Lines in, lines out, nothing on the drive."""
    if enter:
        Path(enter).write_text("0")                               # first of all, so everything it starts is in there too
    os.nice(15)
    out, lock = os.fdopen(os.dup(1), "w"), threading.Lock()
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)                  # what the AI's own program says goes nowhere

    def say(d: Dict[str, Any]) -> None:
        with lock:
            out.write(json.dumps(d) + "\n")
            out.flush()
    try:
        ai: Any = importlib.import_module(brain)
    except Exception:
        ai = None

    def do(d: Dict[str, Any]) -> None:
        try:
            if ai is None:
                r = {"state": {"state": "none", "why": "This version of STUMF OS has no AI of its own yet."}, "fault": "no ai"}
            elif d["do"] == "state":
                r = {"state": ai.state()}
            elif d["do"] == "share":
                r = {"kept": ai.share(d["percent"])}
            else:
                r = {"answer": ai.ask(d["messages"], d["max_tokens"], d.get("schema"), d["share"]), "state": ai.state()}
        except Exception as e:
            r = {"fault": type(e).__name__, "said": str(e)[:200] if isinstance(e, Stop) else ""}      # a Stop is one of our own sentences, anything else could quote the text
        say({"n": d["n"], **r})
    try:
        for ln in sys.stdin:
            d = json.loads(ln)
            threading.Thread(target=do, args=(d,), daemon=True).start()
    finally:
        if ai is not None:
            ai.stop()
    return 0


def end_unit(name: str) -> None:
    """Tells the programs of one of our other units to end. They run as the same account, so that needs no administrator."""
    try:
        for p in Path(f"/sys/fs/cgroup/stumflend.slice/{name}.service/cgroup.procs").read_text().split():
            _kill(int(p), signal.SIGTERM)
    except (OSError, ValueError):
        pass


def models() -> Path:
    """Where the AI's files are: on the drive, or started from a stick in memory, where brain.py puts them then."""
    return Path(f"/dev/shm/stumf-brain-{os.getuid()}") if is_live() else VAR / "models"


def brain_env() -> Dict[str, str]:
    """What brain.py reads: its files are ours, and it starts its program as a plain child, because the limits are around all of it already."""
    return {"STUMF_BRAIN_PLAIN": "1", **({} if is_live() else {"STUMF_BRAIN_DIR": str(VAR / "models")})}


class Pipe:
    """stumf-pipe in its own unit. Its words stand in a file this service writes; telling it to end makes systemd start it with the new ones."""
    def set(self, words: str) -> None:
        f = RUN / "pipe.env"
        if words:
            write_text(f, f"WORDS={words}\n", 0o600)
        else:
            f.unlink(missing_ok=True)
        end_unit("stumf-lend-pipe")                               # if it isn't running, stumf-lend-pipe.path starts it when the file is there

    def says(self) -> str:
        try:
            return (RUN / "pipe.txt").read_text().strip().splitlines()[-1][:200]
        except (OSError, IndexError):
            return ""


# ---- the server ------------------------------------------------------------------------------------------------------------------------------------
class Lend:
    def __init__(self, pipe: Optional[Pipe] = None, brain: str = "stumfos.brain", eyes: Optional[Eyes] = None, cage: Optional[Cage] = None, program: Path = PIPE, stay: bool = False):
        self.pipe, self.eyes, self.cage, self.program, self.stay = pipe or Pipe(), eyes or Eyes(), cage or Cage(), Path(program), stay
        self.worker, self.duty = Worker(self.cage, brain), Duty(self.cage)
        self.lock, self.one = threading.RLock(), threading.Lock()
        self.code: Dict[str, Any] = {}
        self.said = ""                                            # the last thing worth saying on the pairing page
        self.pause = read_json(VAR / "pause.json", {}) or {}
        self.pair_ = read_json(VAR / "paired.json", {}) or {}
        self.done = {"jobs": 0, "secs": 0, **(read_json(VAR / "done.json", {}) or {})}
        self.now_: Tuple[int, str] = (0, "off")
        self.ai: Dict[str, Any] = {"state": "none"}
        self.heard = False                                        # has the AI said anything about itself yet
        self.asking, self.sent_away = threading.Lock(), ""
        self.asked_ai = self.last_job = 0.0
        self.job: Dict[str, Any] = {}                             # the one being worked on, or the last one with its answer, for five minutes, in memory
        self.hits: Deque[float] = deque()
        self.wrong: Deque[float] = deque()
        self.used = time.monotonic()
        self.hw = hardware()
        for d in (VAR, RUN):
            d.mkdir(parents=True, exist_ok=True)
        self.web = Web(("127.0.0.1", 0), Door)
        self.web.lend = self
        self.port = self.web.server_port
        if self.pair_:
            self._open()

    # ---- pairing
    def _open(self) -> None:
        """The door for the one PC that was let in."""
        (RUN / "paired").touch()
        self.pipe.set(f"listen --key {VAR / 'key'} --to 127.0.0.1:{self.port} --allow {self.pair_['id']}")

    def new(self, again: bool = False) -> Dict[str, Any]:
        """A code to type on the other side. The same one while it's good, unless another is wanted."""
        why = refuse(self.program)
        if why:
            raise Stop(why)
        with self.lock:
            if self.pair_:
                raise Stop(f"This PC already lends its power to {self.pair_['who']}. End that first.")
            if again or not self.left():
                c = new_code()
                key, secret = derive(c)
                write_key(RUN / "code.key", key)
                self.code = {"code": c, "secret": secret, "until": time.monotonic() + GOOD_FOR, "tries": 0}
                self.said = ""
                self.pipe.set(f"listen --key {RUN / 'code.key'} --to 127.0.0.1:{self.port}")
            return {"code": self.code["code"], "left": self.left()}

    def left(self) -> int:
        return max(0, int(self.code["until"] - time.monotonic())) if self.code else 0

    def drop_code(self, why: str = "") -> None:
        with self.lock:
            if self.code:
                self.code, self.said = {}, why
                (RUN / "code.key").unlink(missing_ok=True)
                self.pipe.set("")

    def let_in(self, d: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """/pair: it's the right one when it knows what only the code tells. The code is used up by that, and by five wrong tries."""
        with self.lock:
            if not self.left() or self.pair_:
                return 403, {"ok": False, "why": "no code"}
            i, who, n, mac = (d.get(k) for k in ("id", "who", "n", "mac"))
            ok = set(d) == {"v", "id", "who", "n", "mac"} and d["v"] == 1 and all(isinstance(x, str) for x in (i, who, n, mac)) and re.fullmatch(r"[0-9a-f]{64}", i) and re.fullmatch(r"[0-9a-f]{32,128}", n) and len(who) <= 200
            secret = self.code["secret"]
            if not ok or not hmac.compare_digest(sign(secret, "pair", i, who, n).encode(), mac.encode()):
                self.code["tries"] += 1
                if self.code["tries"] >= TRIES:
                    self.drop_code("That code was tried wrongly too often. Make a new one.")
                return 403, {"ok": False, "why": "wrong"}
            write_key(VAR / "key", secrets.token_bytes(32))       # a new one each time, so two pairings can't be connected with each other
            own = run(self.program, "id", "--key", VAR / "key", timeout=20).stdout.strip()
            if not re.fullmatch(r"[0-9a-f]{64}", own):
                return 500, {"ok": False, "why": "fault"}
            token, self.code = secrets.token_hex(32), {}
            (RUN / "code.key").unlink(missing_ok=True)
            self.pair_ = {"id": i, "who": name_of(who) or "Somebody", "since": int(time.time()), "token": hashlib.sha256(token.encode()).hexdigest(), "came": False}
            write_json(VAR / "paired.json", self.pair_, 0o600)
            self.said = ""
            threading.Timer(AFTER, self._after_pair, (i,)).start()  # when the answer is on its way: the door of the code closes, the lasting one opens
            return 200, {"id": own, "token": token, "name": self.hw["name"], "mac": sign(secret, "paired", own, token, n)}

    def _after_pair(self, i: str) -> None:
        with self.lock:
            if self.pair_.get("id") == i:
                self._open()

    def end(self, why: str = "") -> None:
        """Ends the lending, from either side. Its keys, its AI and the file of it go; a later pairing begins at nothing."""
        with self.lock:
            self.pair_, self.code, self.pause, self.job, self.said, self.now_, self.ai = {}, {}, {}, {}, why, (0, "off"), {"state": "none"}
            self.fetch(False)
            for f in (RUN / "paired", RUN / "get.json", RUN / "code.key", VAR / "paired.json", VAR / "key", VAR / "pause.json", VAR / "done.json"):
                f.unlink(missing_ok=True)
            self.done = {"jobs": 0, "secs": 0}
            self.pipe.set("")
        self.worker.end()
        shutil.rmtree(models(), ignore_errors=True)

    def knows(self, header: str) -> bool:
        """The password every request has to bring. Only its fingerprint is on this PC."""
        t = header[7:] if header.startswith("Bearer ") else ""
        ok = hmac.compare_digest(hashlib.sha256(t.encode("utf-8", "replace")).hexdigest(), str(self.pair_.get("token") or "-"))
        if ok and not self.pair_.get("came"):
            with self.lock:
                self.pair_["came"] = True
                write_json(VAR / "paired.json", self.pair_, 0o600)
        return ok

    def often(self, q: Deque[float], t: float, most: int) -> bool:
        with self.lock:
            while q and t - q[0] > 60:
                q.popleft()
            if len(q) <= most:
                q.append(t)
            return len(q) > most

    # ---- the share
    def paused(self) -> bool:
        p = self.pause
        if p.get("until") and time.time() >= p["until"] or p.get("boot") and p["boot"] != boot():
            self.pause = {}
            (VAR / "pause.json").unlink(missing_ok=True)
        return bool(self.pause)

    def look(self) -> Tuple[int, str]:
        """How much right now, and why. What changed counts at once, for the answer being written too."""
        with self.lock:
            new = (0, "off") if not self.pair_ else (0, "paused") if self.paused() else self.eyes.share(time.time())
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
                    self.fetch(False)
            return new

    def _tell_ai(self, percent: int) -> None:
        """It may be too big for the smaller share, on the graphics card too: then it's gone at once, and the next question starts a smaller one."""
        if self.worker.call("share", 10, percent=percent).get("kept") is False and self.now_[0] == percent:
            self.sent_away = self.now_[1]
            self.worker.end()

    def fetch(self, yes: bool) -> None:
        """The AI's file is wanted (stumf-lend-get.path sees that), or not now: a pause stops the download too. It goes on later where it stopped."""
        if yes:
            (RUN / "want").touch()
        elif (RUN / "want").exists():
            (RUN / "want").unlink(missing_ok=True)
            (RUN / "get.json").unlink(missing_ok=True)
            end_unit("stumf-lend-get")

    def ai_now(self) -> Dict[str, Any]:
        """Its own word for how it is, asked for in the background every few seconds and never while it works or rests."""
        g = read_json(RUN / "get.json", {}) or {}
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
            r = self.worker.call("ask", LONGEST, messages=d["messages"], max_tokens=d["max_tokens"], schema=d.get("schema"), share=percent)
            secs = time.monotonic() - t
            self._ai(r)
            a = r.get("answer")
            if isinstance(a, dict) and isinstance(a.get("text"), str):
                job["out"] = {"ok": True, "text": a["text"], "tokens": int(a.get("tokens") or 0), "secs": round(secs, 2), "model": str(self.ai.get("id") or "")}
                self.done = {"jobs": self.done["jobs"] + 1, "secs": round(self.done["secs"] + secs)}
                if self.pair_:
                    write_json(VAR / "done.json", self.done)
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
        """For the other PC: GET /state."""
        p, why = self.look()
        h = self.hw
        return {"v": 1, "name": h["name"], "tier": h["tier"], "cores": h["cores"], "ram_mb": h["ram_mb"], "gpu": h["gpu"], "ai": self.ai_now(), "share": {"percent": p, "why": why}, "done": self.done}

    # ---- the desktop's side
    def mine(self) -> Dict[str, Any]:
        """For the bar and the windows of whoever is at this PC."""
        p, why = self.look()
        x = self.pair_
        text = f"Sharing {p}% with {x['who']}. {PLAIN[why]}" if x and p else f"Sharing with {x['who']}: {PLAIN[why][0].lower()}{PLAIN[why][1:]}" if x else PLAIN["off"]
        return {"on": True, "paired": bool(x), "who": x.get("who", ""), "since": x.get("since"), "percent": p, "why": why, "text": text, "until": self.pause.get("until"), "pause": self.pause.get("for", ""),
                "code_left": self.left(), "said": self.said, "pipe": self.pipe.says() if x or self.code else "", "ai": self.ai_now() if x else {"state": "none"}, "done": self.done, "came": bool(x.get("came"))}

    def rest(self, how: Any) -> None:
        if how == "start":
            p: Dict[str, Any] = {"for": "start", "boot": boot()}
        elif how == "always":
            p = {"for": "always"}
        else:
            try:
                h = float(how)
            except (TypeError, ValueError):
                raise Stop('Pause for a number of hours, "start" (until the next start) or "always".') from None
            if not 0 < h <= 24 * 366:
                raise Stop("That's not a number of hours a pause can have.")
            p = {"for": "hours", "until": time.time() + h * 3600}
        self.pause = p
        write_json(VAR / "pause.json", p)
        self.look()

    def command(self, d: Dict[str, Any], uid: int, line: int) -> Dict[str, Any]:
        """One line from the desktop. Whoever is signed in at this PC may do all of it; there is no switch for anybody else to take that away."""
        do = d.get("do")
        if do not in ("state", "code", "cancel", "pause", "resume", "stop", "here"):
            return {"ok": False, "error": "There's no such thing."}
        if do != "state" and uid and (uid < 1000 or uid == 65534):
            return {"ok": False, "error": "That's for whoever is signed in at this PC."}
        if do != "here":
            self.used = time.monotonic()
        try:
            if do == "here":                                      # a session's own word about itself; it counts for as long as its line is open
                quiet = d.get("quiet")
                self.eyes.told[line] = (uid, time.time() - (float(quiet) if isinstance(quiet, (int, float)) else 0), bool(d.get("busy")))
                self.look()
                return {"ok": True}
            if do == "code":
                return {"ok": True, **self.new(bool(d.get("again")))}
            if do == "cancel":
                self.drop_code()
            elif do == "pause":
                self.rest(d.get("for", 1))
            elif do == "resume":
                self.pause = {}
                (VAR / "pause.json").unlink(missing_ok=True)
            elif do == "stop":
                self.end()
            return {"ok": True, **self.mine()}
        except Stop as e:
            return {"ok": False, "error": str(e)}

    def talk(self, c: socket.socket) -> None:
        _pid, uid, _gid = struct.unpack("3i", c.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        line = id(c)
        try:
            c.settimeout(15)
            f = c.makefile("rb")
            while True:
                ln = f.readline(4096)
                if not ln.endswith(b"\n"):
                    return
                try:
                    d = json.loads(ln)
                except ValueError:
                    return
                c.sendall((json.dumps(self.command(d if isinstance(d, dict) else {}, uid, line)) + "\n").encode())
        except OSError:
            pass
        finally:
            if self.eyes.told.pop(line, None):
                self.look()
            c.close()

    # ---- all the time
    def tidy(self) -> bool:
        """Every half second. -> False when there's nothing to do here any more: the next question from the desktop starts it again."""
        if self.code and not self.left():
            self.drop_code("The code ran out. Make a new one.")
        p = self.pair_
        if p and not p.get("came") and time.time() - p["since"] > CONFIRM:
            self.end(f"{p['who']} knew the code but never came back, so nothing is shared. Make a new code to try again.")
        if p:
            now = self.look()
            t = time.monotonic()
            if self.worker.alive() and not self.one.locked() and t - max(self.last_job, self.asked_ai) > 600:
                self.worker.end()
            if now[0] and self.ai_now().get("state") == "none" and self.heard and not (RUN / "get.json").exists() and "no AI" not in str(self.ai.get("why")):
                self.fetch(True)
            return True
        return bool(self.code) or self.stay or time.monotonic() - self.used < 120

    def serve(self, door: socket.socket) -> None:
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

        def listen() -> None:
            while True:
                try:
                    c, _ = door.accept()
                except OSError:
                    return
                threading.Thread(target=self.talk, args=(c,), daemon=True).start()
        threading.Thread(target=listen, daemon=True).start()
        try:
            while self.tidy():
                time.sleep(.5)
        finally:
            self.worker.end()


def write_key(f: Path, key: bytes) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.unlink(missing_ok=True)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as o:
        o.write(key)


def boot() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return "-"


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


def _device() -> Tuple[Any, Dict[str, Any], Dict[str, Any]]:
    try:
        from . import device  # type: ignore[attr-defined]
        return device, device.read(), device.state()
    except Exception:
        return None, {}, {}


def hardware() -> Dict[str, Any]:
    """What /state says about this PC: numbers and the names of its parts, nothing about whose it is."""
    dev, d, s = _device()
    g = max((x for x in d.get("gpus") or [] if isinstance(x, dict)), key=lambda x: (not x.get("shared"), x.get("vram_mb") or 0), default={})
    try:
        tier = str(s.get("tier") or dev.tier(d)) if dev else ""
    except Exception:
        tier = ""
    return {"name": name_of(s.get("name") or "STUMF OS PC"), "tier": tier, "cores": int(d.get("cores") or os.cpu_count() or 1), "ram_mb": int(d.get("ram_mb") or memory()["total"]), "gpu": str(g.get("name") or "")}


def refuse(program: Path = PIPE) -> str:
    """'' on a PC that may lend its power this way, else why not. The owner's own PCs have no such door."""
    mode = str((read_json("/var/lib/stumf-os/device.json", {}) or read_json("/run/stumf-os/device.json", {}) or {}).get("mode") or "")
    if (read_json(INSTALL, {}) or {}).get("v3") or mode in ("home", "admin"):
        return "This is one of the owner's own PCs. Its STUMF uses it without a code."
    return "" if os.access(program, os.X_OK) else "This version of STUMF OS can't lend power yet. Update it first."


# ---- the door for the other PC ---------------------------------------------------------------------------------------------------------------------
class Web(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32
    lend: Lend

    def __init__(self, *a: Any):
        self.room = threading.Semaphore(12)
        super().__init__(*a)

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
        threading.Timer(AFTER, lambda: L.end(f"{who} doesn't use this PC any more. Nothing is shared.")).start()

    do_GET = do_POST = go


# ---- the desktop's functions: for the bar, the first start and the terminal ------------------------------------------------------------------------
def tell(timeout: float = 20, **d: Any) -> Dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX) as c:
            c.settimeout(timeout)
            c.connect(str(SOCK))
            c.sendall((json.dumps(d) + "\n").encode())
            return json.loads(c.makefile("rb").readline() or b"{}")
    except (OSError, ValueError):
        return {"ok": False, "error": "The part that lends this PC's power isn't answering."}


def state() -> Dict[str, Any]:
    """How it stands: {on, paired, who, percent, why, text, until, pause, code_left, pipe, ai, done}. Asking costs nothing while nothing is lent."""
    d = tell(do="state", timeout=5) if RUN.is_dir() or (VAR / "paired.json").exists() else {}       # its folder is there for as long as it runs
    return d if d.get("ok") else {"on": False, "paired": False, "who": "", "percent": 0, "why": "off", "text": PLAIN["off"], "code_left": 0}


def code(again: bool = False) -> Dict[str, Any]:
    """{"code": "XXXX-XXXX-XXXX", "left": seconds} or {"error"}."""
    return tell(do="code", again=again, timeout=40)


def cancel() -> Dict[str, Any]:
    return tell(do="cancel")


def pause(how: Any = 1) -> Dict[str, Any]:
    """For a number of hours, until the next "start", or "always"."""
    return tell(do="pause", **{"for": how})


def resume() -> Dict[str, Any]:
    return tell(do="resume")


def stop() -> Dict[str, Any]:
    """Ends it for good: the pairing, the keys and the AI's file are gone."""
    return tell(do="stop", timeout=60)


# ---- what else runs --------------------------------------------------------------------------------------------------------------------------------
def quiet_for(run_dir: Path, now: float) -> float:
    """Seconds since the last key or mouse, from the mark the session's own watcher (session/idle) leaves after 30 quiet seconds. A film that asks for the screen to stay on counts as a touch there."""
    try:
        return max(0.0, now - (run_dir / "stumf-quiet").stat().st_mtime) + 30
    except OSError:
        return 0.0


def busy() -> bool:
    """A full screen or sound, whoever makes it."""
    if run("wlrctl", "toplevel", "find", "state:fullscreen", timeout=5).returncode == 0:
        return True
    return any("RUNNING" in x for x in run("pactl", "list", "short", "sinks", timeout=5).stdout.splitlines())


def here(once: bool = False) -> int:
    """In the session of whoever is signed in: tells the service, over a line that stays open, for how long nobody touched the PC. A touch is told within half a second."""
    at = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    while (RUN / "paired").exists():
        try:
            with socket.socket(socket.AF_UNIX) as c:
                c.settimeout(10)
                c.connect(str(SOCK))
                f, told, sent, on, looked = c.makefile("rb"), None, 0.0, False, 0.0
                while (RUN / "paired").exists():
                    t = time.monotonic()
                    q = quiet_for(at, time.time())
                    if q < QUIET - 10:
                        on = False                                # somebody is at it anyway, no need to look at more
                    elif t - looked > 4:
                        looked, on = t, busy()
                    now = (q > 0, q >= QUIET, on)
                    if now != told or t - sent > 5:
                        c.sendall((json.dumps({"do": "here", "quiet": q, "busy": on}) + "\n").encode())
                        if not f.readline():
                            break
                        told, sent = now, t
                    if once:
                        return 0
                    time.sleep(.4)
        except OSError:
            pass
        time.sleep(2)
    return 0


def get(brain: str = "stumfos.brain") -> int:
    """stumf-lend-get.service: brings this PC its AI, tries how fast it is here, and ends. After a fault it tries again by itself, until it's here or no longer wanted."""
    os.environ.update(brain_env(), XDG_RUNTIME_DIR=str(RUN / "get"), HOME=str(RUN / "get"))
    (RUN / "get").mkdir(exist_ok=True)
    note = lambda **d: write_json(RUN / "get.json", d) if wanted() else None            # noqa: E731
    wanted = (RUN / "want").exists

    def far(name: str, percent: float) -> None:
        if not wanted():
            raise SystemExit(0)
        note(state="getting", percent=round(percent, 1), name=name)
    try:
        while wanted():
            try:
                note(state="getting", percent=0, name="")
                importlib.import_module(brain).ready(far)
                note(state="here")
                break
            except Exception as e:
                note(state="error", why=str(e) if isinstance(e, Stop) else "The AI's file couldn't be fetched. It's tried again in 10 minutes.")
                for _ in range(600):
                    if not wanted():
                        break
                    time.sleep(1)
        (RUN / "want").unlink(missing_ok=True)
    finally:
        if not (RUN / "paired").exists():                         # the lending was ended meanwhile: what came of the file goes too
            shutil.rmtree(models(), ignore_errors=True)
    return 0


def serve() -> int:
    """stumf-lend.service. Its socket comes from systemd, open to everybody at this PC."""
    os.umask(0o022)
    if os.environ.get("LISTEN_FDS") == "1":
        door = socket.socket(fileno=3)
    else:
        SOCK.unlink(missing_ok=True)
        door = socket.socket(socket.AF_UNIX)
        door.bind(str(SOCK))
        os.chmod(SOCK, 0o666)
        door.listen(16)
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(0))
    Lend().serve(door)
    return 0


def main(a: List[str] = ()) -> Any:      # type: ignore[assignment]
    """stumf-os lend [state | code | pause [HOURS|start|always] | resume | stop]"""
    do, more = (a[0] if a else "state"), list(a[1:])
    if do in ("serve", "here", "get"):
        return {"serve": serve, "here": here, "get": get}[do]()
    if do == "window":
        from .lend_ui import main as window
        return window()
    if do == "worker":
        return worker(more[0], more[1] if len(more) > 1 else "")
    if do not in ("state", "code", "pause", "resume", "stop"):
        raise Stop("stumf-os lend state, code, pause [HOURS, start or always], resume or stop")
    d = state() if do == "state" else code() if do == "code" else pause(more[0] if more else 1) if do == "pause" else resume() if do == "resume" else stop()
    if d.get("error"):
        raise Stop(d["error"])
    if "--json" in more:
        print(json.dumps(d, indent=1))
    elif do == "code":
        print(f"{d['code']}\nType it on your phone: STUMF, Devices, Add a PC. It's good for {d['left'] // 60} minutes.")
    else:
        print(d["text"] if do != "stop" else "Ended. This PC lends nothing any more.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
