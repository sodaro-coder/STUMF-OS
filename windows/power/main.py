"""STUMF Power, the helper for a PC with Windows: the same lent power as on STUMF OS (stumfos/lend_core.py has the protocol and the rules), with what Windows needs for it.

    (no word)   the helper itself: starts with the sign-in, shows the icon, keeps stumf-pipe and the AI running
    put         what tools/power.ps1 calls: the entries in the registry, the start, and the link word from its input
    quit        the running one ends, and this returns when it has
    state, pause [HOURS|start], resume, remove      a word to the running one, the same as in its menu
    check       does it run on this PC at all?
    worker, get                             its own helpers: the program that holds the AI, and the one that brings it

Nothing listens to the network. stumf-pipe calls out to the public relays, and only the one STUMF that was let in gets through it to a port of 127.0.0.1."""
from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import place, win

core: Any = importlib.import_module("stumfos.lend_core")
common: Any = importlib.import_module("stumfos.common")
VERSION = "1.0.0"
AGAIN = 600                                  # seconds until a download that failed is tried again
LOOK = 24 * 3600                             # seconds between two looks for a newer version
NT = os.name == "nt"


def data() -> Path:
    return place.home() / "data"


def now() -> Path:
    """For what needn't last longer than the program."""
    return data() / "now"


# ---- how the PC is ---------------------------------------------------------------------------------------------------------------------------------
class Eyes:
    """Looks once a second at what takes a moment to ask Windows for. One thread for all of it, because the sound's meter belongs to the thread that opened it."""
    HEAT = 10                                                     # the temperature only every so many looks

    def __init__(self) -> None:
        self.busy, self.heat, self.over = True, None, threading.Event()         # type: ignore[var-annotated]
        self.first = threading.Event()

    def run(self) -> None:
        sound = heat = None
        n = 0
        while not self.over.is_set():
            try:
                sound = sound or win.Sound()
                on = sound.on(time.monotonic())
            except (OSError, AttributeError):
                on = False
            try:
                self.busy = bool(on or win.full_screen() or win.another_person())
                if n % self.HEAT == 0:
                    heat = heat or win.Heat()
                    self.heat = heat()
            except (OSError, AttributeError):
                self.busy = True                                  # not sure counts as somebody
            n += 1
            self.first.set()
            self.over.wait(1)


# ---- the corner the AI works in ----------------------------------------------------------------------------------------------------------------------
class Cage(core.Cage):
    """A job object: the share of the processor and the memory are kept by Windows itself, and all of it ends with us. For the graphics card, whose time Windows
    can't limit, its programs stand still in between (lend_core's Duty)."""

    def __init__(self, room: Path):
        self.cpus, self.room, self.job = win.cores()[1], room, win.Job()
        self.still: List[int] = []
        self.known: Tuple[Any, ...] = ()
        self.lock = threading.RLock()
        self.asleep = False
        self.real = False                                         # Windows' own limit let through 45% instead of 30% once, under full load: so Duty counts what was really used, too
        self.set(core.FULL, win.memory()["total"])

    def plan(self) -> Dict[str, Any]:
        """What brain.py started last, and where."""
        return core.load(self.room / "stumf-brain" / "plan.json")

    def on_card(self) -> bool:
        return self.plan().get("where") not in (None, "processor")

    def set(self, percent: int, ram_mb: int) -> bool:
        with self.lock:
            self.percent = percent
            room = max(400, ram_mb * (core.PART if percent <= core.PART else 75) // 100)
            fits = sum(win.held(p) for p in self.pids()) <= room
            if percent:
                self.job.rate(percent)
                # what a card holds is counted as memory of the program too, so there Windows' limit would hit the wrong thing
                self.job.limits(0 if self.on_card() else room, win.IDLE if percent >= core.FULL else win.NORMAL)
                self.tend()
            return fits

    def tend(self) -> None:
        """While somebody is there it works on the processor's saving cores, cool and quiet; with nobody there at full speed, though it has no window."""
        mark = (self.percent < core.FULL, *self.pids())
        if mark != self.known:
            self.known = mark
            for p in mark[1:]:
                win.gentle(p, mark[0])

    def sleep(self, yes: bool) -> None:
        with self.lock:
            if yes == self.asleep:
                return
            self.asleep = yes
            if yes:
                self.still = [p for p in self.pids() if win.rest(p, True)]
            else:
                for p in self.still:
                    win.rest(p, False)
                self.still = []

    def pids(self) -> List[int]:
        return self.job.pids()

    def cpu(self) -> float:
        return self.job.cpu()

    def end(self) -> None:
        with self.lock:
            self.job.end()
            self.still, self.asleep = [], False


class Card:
    """Windows has no simple count of a program's time on the graphics card, so every moment it's awake there counts."""

    def __init__(self, cage: Cage):
        self.cage, self.at, self.on = cage, -10.0, False

    def used(self, _pids: List[int], t: float) -> Optional[float]:
        if t - self.at > 1:
            self.at, self.on = t, self.cage.on_card()
        return None if self.on else 0.0

    def awake(self) -> bool:
        return True


def child(*words: str, **kw: Any) -> Any:
    """Another one of this program, without a window, that brings nothing along from where we were started."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "STUMF_BRAIN"))}
    return subprocess.Popen(place.me(*words), cwd=str(now()), stderr=subprocess.DEVNULL, creationflags=win.NO_WINDOW if NT else 0, env={**env, **kw.pop("more", {})}, **kw)


# ---- the way to the other side -----------------------------------------------------------------------------------------------------------------------
class Pipe:
    """stumf-pipe with the words it was last given. When it ends it's started again, and also after the PC slept, because its old ways are gone then."""

    def __init__(self, program: Path):
        self.program, self.words, self.p, self.said, self.lock, self.wait = program, [], None, "", threading.Lock(), 0.0      # type: ignore[var-annotated]

    def set(self, words: List[str]) -> None:
        with self.lock:
            self.words, self.wait = list(words), 0
            self._end()
            if words:
                self._start()

    def _start(self) -> None:
        self.said = ""
        try:
            # its input is a pipe from us: it ends by itself when we're gone, however that happened
            self.p = subprocess.Popen([str(self.program), *self.words], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", creationflags=win.NO_WINDOW if NT else 0)
            threading.Thread(target=self._read, args=(self.p,), daemon=True).start()
        except OSError as e:
            self.said = f"stumf-pipe doesn't start ({e.strerror or type(e).__name__})"

    def _read(self, p: Any) -> None:
        for ln in p.stderr:
            if p is self.p:
                self.said = ln.strip()[:200]
        p.stderr.close()

    def _end(self) -> None:
        p, self.p = self.p, None
        if p is not None:
            try:
                p.stdin.close()                                   # asked first: it says goodbye to the other side
                p.wait(4)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()

    def tend(self, slept: bool) -> None:
        with self.lock:
            if self.words and (slept or self.p is None or self.p.poll() is not None) and time.monotonic() >= self.wait:
                self.wait = time.monotonic() + 10
                self._end()
                self._start()


class Fetch:
    """The AI for this PC: its program and the model that fits, brought by a program of its own that ends when it's done. A pause stops it, and it goes on later where it was."""

    def __init__(self) -> None:
        self.want, self.p, self.next = False, None, 0.0           # type: ignore[var-annotated]
        self.cage, self.file, self.why = Cage(now() / "get"), now() / "get.json", ""
        self.duty: Optional[threading.Event] = None
        self.came: Any = lambda: None                             # told when it's all here

    def set(self, yes: bool) -> None:
        if not yes:
            self.next = 0
            self.why = ""
            if self.p is not None:
                self._end()
        self.want = yes

    def _end(self) -> None:
        self.cage.end()
        self.p.wait(10)
        self.p = None
        if self.duty:
            self.duty.set()
        core.gone(self.file)

    def share(self, percent: int) -> None:
        core.try_save(now() / "share.json", {"percent": percent})
        if self.cage.percent != percent:
            self.cage.set(percent, win.memory()["total"])

    def tend(self) -> None:
        if self.p is not None and self.p.poll() is not None:
            d = core.load(self.file)
            ok = self.p.returncode == 0
            if ok:
                self.came()                                       # before anybody hears that it's over
            self._end()
            self.want, self.why, self.next = self.want and not ok, "" if ok else str(d.get("why") or "The AI couldn't be brought. It's tried again in 10 minutes."), time.monotonic() + AGAIN
        if self.want and self.p is None and time.monotonic() >= self.next:
            if win.counted():
                self.why, self.next = "It waits for a connection that isn't counted.", time.monotonic() + AGAIN
                return
            self.why = ""
            self.p = child("get", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            self.cage.job.add(self.p._handle if NT else self.p.pid)
            self.duty = threading.Event()
            threading.Thread(target=core.Duty(self.cage, Card(self.cage)).run, args=(self.duty,), daemon=True).start()
        if self.p is not None:
            self.cage.tend()

    def says(self) -> Dict[str, Any]:
        if self.p is not None:
            return {"state": "getting", "percent": 0, "name": "", **core.load(self.file)}
        return {"state": "error", "why": self.why} if self.want and self.why else {}


# ---- all of it -------------------------------------------------------------------------------------------------------------------------------------------
class Windows(core.System):
    name = "Windows"

    def __init__(self) -> None:
        super().__init__(data(), now(), place.app() / "stumf-pipe.exe", Cage(now()))
        self.eyes, self.way, self.get = Eyes(), Pipe(self.program), Fetch()
        self.over = threading.Event()
        self.before = time.time()

    def start(self) -> None:
        threading.Thread(target=self.eyes.run, daemon=True).start()
        threading.Thread(target=self._tend, daemon=True).start()
        self.eyes.first.wait(5)

    def _tend(self) -> None:
        while not self.over.wait(1):
            t, self.before = self.before, time.time()
            for do in (lambda: self.way.tend(self.before - t > 30), self.get.tend, self.cage.tend):
                try:
                    do()
                except (OSError, subprocess.SubprocessError):
                    pass

    def idle(self) -> float:
        return win.quiet()

    def busy(self) -> bool:
        return self.eyes.busy

    def battery(self) -> bool:
        return win.charger() is False

    def heat(self) -> Optional[float]:
        return self.eyes.heat

    def memory(self) -> Dict[str, int]:
        return win.memory()

    def boot(self) -> str:
        return place.this_start()

    def board(self) -> str:
        d = win.smbios(win.firmware())
        return core.board(d["uuid"], d["board"])

    def hardware(self) -> Dict[str, Any]:
        from stumfos import device
        d = device.read()
        g = d["gpus"][0]["name"] if d["gpus"] else ""
        return {"name": f"Windows {'laptop' if d['laptop'] else 'PC'}", "tier": device.tier(d), "cores": d["cores"], "ram_mb": d["ram_mb"], "gpu": g}

    def pipe(self, words: List[str]) -> None:
        self.way.set(words)

    def says(self) -> str:
        return self.way.said

    def launch(self) -> Any:
        p = child("worker", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", more=brain_env(now()))
        if not self.cage.job.add(p._handle if NT else p.pid):     # never without its limits
            p.kill()
            raise OSError("no limits")
        return p

    def fetch(self, yes: bool) -> None:
        self.get.set(yes)

    def fetching(self) -> Dict[str, Any]:
        return self.get.says()

    def forget(self) -> None:
        shutil.rmtree(data() / "models", ignore_errors=True)

    def share(self, t: float) -> Tuple[int, str]:
        out = super().share(t)
        self.get.share(out[0])
        return out


def brain_env(room: Path) -> Dict[str, str]:
    """Where brain.py finds its things. Its own program is a plain child, because the limits are around all of it already."""
    return {"STUMF_BRAIN_PLAIN": "1", "STUMF_BRAIN_OPEN": "1", "STUMF_BRAIN_DIR": str(data() / "models"), "STUMF_BRAIN_SERVER": place.ai_program(), "XDG_RUNTIME_DIR": str(room)}


def fit() -> Any:
    """The shared parts see this PC through Windows' eyes. -> brain.py"""
    from stumfos import device
    from . import hardware
    device.read, device.mode = hardware.read, lambda: "guest"
    os.environ["STUMF_BRAIN_OPEN"] = "1"                          # it's always the lent power's own here, there's no other one on the PC
    from stumfos import brain
    return brain


# ---- the programs of its own -------------------------------------------------------------------------------------------------------------------------
def worker() -> int:
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)                  # what the AI's own program says goes nowhere
    try:
        ai = fit()
    except Exception:                                             # noqa: BLE001 it says "no ai" then
        ai = None
    core.work(ai, sys.stdin, out)
    return 0


def get() -> int:
    f = now() / "get.json"

    def tell(name: str, percent: float) -> None:
        core.try_save(f, {"state": "getting", "name": name, "percent": round(percent, 1)})
    try:
        tell("", 0)
        place.bring_ai()
        os.environ.update(brain_env(now() / "get"))
        brain = fit()

        def share() -> int:
            return int(core.load(now() / "share.json").get("percent") or 100)

        def measure(m: Dict[str, Any]) -> Dict[str, Any]:
            """With somebody at the PC it only has its smaller share, so what's measured then says nothing against it."""
            a = share()
            r = brain.measure(m)
            a = min(a, share())
            return r if a >= 100 else {**r, "busy": True, "tok_s": round(r["tok_s"] * 100 / a, 1)}
        brain.ready(tell, fetch=lambda m, show: brain.get(m, show, open_=place.open_url), measure_=measure)
        return 0
    except place.Wrong as e:
        why = str(e)
    except common.Stop as e:
        why = str(e)
    except Exception as e:                                        # noqa: BLE001
        why = f"The AI couldn't be brought ({type(e).__name__}). It's tried again in 10 minutes."
    core.try_save(f, {"state": "error", "why": why})
    return 1


# ---- the helper itself -------------------------------------------------------------------------------------------------------------------------------
class Log:
    """A small file for looking what went wrong: starts, ends, the share. Never a question, an answer, a key or a name."""

    def __init__(self) -> None:
        self.f, self.lock = data() / "log.txt", threading.Lock()

    def __call__(self, t: str) -> None:
        with self.lock:
            try:
                if self.f.exists() and self.f.stat().st_size > 200_000:
                    os.replace(self.f, self.f.with_name("log.old.txt"))
                with open(self.f, "a", encoding="utf-8") as o:
                    o.write(time.strftime("%Y-%m-%d %H:%M:%S ") + t + "\n")
            except OSError:
                pass


class Helper:
    def __init__(self) -> None:
        self.log, self.sys, self.next = Log(), Windows(), ""
        self.lend = core.Lend(self.sys, stay=True, graphics=Card(self.sys.cage))
        self.sys.get.came = self._came
        self.tray: Any = None
        self.over = threading.Event()

    def run(self, icon: bool = True) -> int:
        self.log(f"started, version {VERSION}")
        self.sys.start()
        bell = win.event("STUMF Power end")
        for do in (self.lend.serve, self._mail, self._update, lambda: self._bell(bell)):
            threading.Thread(target=do, daemon=True).start()
        try:
            from .tray import Tray, items
            self.tray = Tray(place.NAME, str(place.app() / "icon.ico"), lambda: self.lend.mine()["short"], lambda: items(self.lend.mine(), self.act), self.stop)
            self.tray.run()
        except (OSError, AttributeError) as e:
            self.log(f"no icon ({type(e).__name__}), so nothing is shared")      # never where nobody could see it
        self.stop()
        return 0

    def _came(self) -> None:
        """The AI is here: the program that holds it begins anew, and what it said before doesn't count any more."""
        self.lend.worker.end()
        self.lend.ai, self.lend.heard, self.lend.asked_ai = {"state": "none"}, False, -1000.0

    def act(self, do: str, how: Any = None) -> Any:
        """What a press in the menu does."""
        def go() -> None:
            self.log(f"pressed: {do}")
            if do == "remove":
                threading.Thread(target=self.remove, daemon=True).start()
            else:
                self.lend.command({"do": do, **({"for": how} if how else {})})
        return go

    def remove(self) -> None:
        """Ends it for good, then the script that put it here takes it all away; that one also ends this program."""
        self.lend.command({"do": "stop"})
        t = place.entries(place.listed(), place.home())[place.APP_KEY]["UninstallString"]
        # without the module path of a newer PowerShell it may have been put on from: Windows' own one doesn't find its parts with that
        subprocess.Popen(t, env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}, cwd=os.environ.get("SystemRoot") or None, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=win.NO_WINDOW)

    def stop(self) -> None:
        if self.over.is_set():
            return
        self.over.set()
        self.log("ended")
        for do in (self.lend.worker.end, lambda: self.sys.get.set(False), lambda: self.sys.pipe([])):
            try:
                do()
            except (OSError, subprocess.SubprocessError):
                pass
        self.sys.over.set()

    def _bell(self, h: int) -> None:
        while not win.wait(h, 3600):
            pass
        self.tray.close() if self.tray else os._exit(0)

    def _mail(self) -> None:
        """Words from another start of this program (put, state, pause, resume), as small files in our own folder, and the log of what changed."""
        box, was = now() / "ask", None
        box.mkdir(parents=True, exist_ok=True)
        while not self.over.wait(.3):
            for f in box.glob("*.json"):
                d = core.load(f)
                core.gone(f)
                if d.get("do") == "remove":
                    self.act("remove")()
                    r = {"ok": True}
                else:
                    r = self.lend.command(d)
                core.try_save(f.with_suffix(".out"), {**r, "version": VERSION})
            x = self.lend.now_
            if x != was:
                was = x
                self.log(f"share {x[0]}% ({x[1]})")

    def _update(self) -> None:
        """At most once a day, and only while nobody is at the PC and nothing is being worked on."""
        seen = data() / "looked"
        while not self.over.wait(60):
            try:
                last = seen.stat().st_mtime
            except OSError:
                last = 0
            free = lambda: win.quiet() >= core.QUIET and not self.sys.busy() and not self.lend.one.locked() and not self.over.is_set()       # noqa: E731
            if 0 <= time.time() - last < LOOK or not free():
                continue
            seen.touch()
            os.utime(seen)
            try:
                x = place.update(free)
            except Exception as e:                                # noqa: BLE001 the version that's here goes on
                self.log(f"no update: {e if isinstance(e, place.Wrong) else type(e).__name__}")
                continue
            if x:
                self.log("a newer version is here and takes over")
                place.sign_in(place.listed())
                subprocess.Popen([str(x)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=win.NO_WINDOW)
                self.tray.close() if self.tray else os._exit(0)
                return


def helper() -> int:
    end = time.monotonic() + 40
    while win.alone(place.NAME) is None:                          # an earlier version is on its way out, or somebody else at this PC runs one
        if time.monotonic() > end:
            return 0
        time.sleep(.5)
    q = os.environ.get("STUMF_POWER_QUIET")                       # for the test on GitHub, which can't wait five minutes each time
    if q and q.isdigit():
        core.QUIET = int(q)
    shutil.rmtree(now(), ignore_errors=True)
    now().mkdir(parents=True, exist_ok=True)
    fit()
    place.tidy()
    r = Helper().run()
    os._exit(r)                                                   # no thread of ours holds anything that has to be put away


# ---- words from outside --------------------------------------------------------------------------------------------------------------------------------
def tell(d: Dict[str, Any], seconds: float = 30) -> Dict[str, Any]:
    """Asks the running one. It clears that folder when it starts, so a question that's gone without an answer is asked again."""
    f, end = now() / "ask" / (os.urandom(6).hex() + ".json"), time.monotonic() + seconds
    out = f.with_suffix(".out")
    asked = 0.0
    try:
        while time.monotonic() < end:
            r = core.load(out)
            if r:
                return r
            if f.parent.is_dir() and not f.exists() and time.monotonic() - asked > 3 and core.try_save(f, d, True):
                asked = time.monotonic()
            time.sleep(.1)
        return {"ok": False, "error": "STUMF Power didn't start. The file log.txt in its folder says more."}
    finally:
        core.gone(f, out)


def put(line: str) -> int:
    """Everything after the files are here. 5: it needs the link word."""
    line = "".join(x for x in line if " " <= x <= "~")                # an older PowerShell sends a mark in front that nobody sees
    has = core.load(data() / "paired.json") or core.load(data() / "link.json")
    if line.strip() and not core.read_line(line)[0]:
        print(core.WORD)
        return 5
    if not line.strip() and not has:
        return 5
    place.sign_in(place.listed())
    subprocess.Popen(place.me(), cwd=str(place.home()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=win.NO_WINDOW if NT else 0)
    d = tell({"do": "state"})
    if d.get("ok") and line.strip() and not d.get("paired"):
        d = tell({"do": "link", "line": line})
    print(d.get("error") or (f"It's linked with {d['who']} and up to date." if d.get("paired") else "It links itself with your STUMF within a few minutes."))
    return 0 if d.get("ok") else 1


def quit_(seconds: float = 25) -> int:
    end = time.monotonic() + seconds
    while True:
        h = win.event("STUMF Power end", make=False)
        if not h:
            return 0
        win.ring(h)
        win._close(h)
        if time.monotonic() > end:
            return 1
        time.sleep(.3)


def check() -> int:
    """Everything it needs loads, and its two programs run."""
    fit()
    from . import tray  # noqa: F401
    from stumfos import device
    device.read()
    f = data() / f"try-{os.getpid()}"
    try:
        core.save(f, os.urandom(32), True)
        r = subprocess.run([str(place.app() / "stumf-pipe.exe"), "id", "--key", str(f)], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, creationflags=win.NO_WINDOW if NT else 0)
        return 0 if len(r.stdout.strip()) == 64 else 1
    finally:
        core.gone(f)


def main(a: List[str]) -> int:
    do = a[0] if a else ""
    if do == "put":
        return put(sys.stdin.read() if sys.stdin else "")
    if do in ("state", "pause", "resume", "remove"):
        d = tell({"do": do, **({"for": a[1] if len(a) > 1 else 1} if do == "pause" else {})})
        print(json.dumps(d, indent=1))
        return 0 if d.get("ok") else 1
    r = {"": helper, "worker": worker, "get": get, "quit": quit_, "check": check}.get(do)
    return r() if r else 2
