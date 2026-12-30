"""Lent power on STUMF OS: somebody else's PC, set up by the owner of a STUMF, helps that STUMF with its processor and graphics chip, openly. What is the same
on every system is lend_core.py; here is what Linux brings: who is at the PC, the cage of the AI (a cgroup), the units, and the desktop's side.

How it runs (docs/DEVICES.md): an account of its own, stumf-lend, that isn't a person's and can't see anybody's home folder. Three units:
  stumf-lend.service        the Lend: answers the desktop on a small socket and the other side on 127.0.0.1; has no network of its own
  stumf-lend-pipe.service   stumf-pipe, the only one with a network: from the one STUMF that was let in to that one port, encrypted end to end
  stumf-lend-get.service    fetches the AI's file, once, then ends
The AI works in a cage of its own inside the first one, where its share can change at any moment, also in the middle of an answer."""
from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import lend_core as core
from .common import INSTALL, LIB, Stop, charger, memory, read_json, run, temperature, write_json, write_text
from .lend_core import FULL, PART, PLAIN, QUIET, clean, line, new_word, read_line, shown, ticks      # noqa: F401  (for whoever uses this file)
from .live import is_live

VAR = Path(os.environ.get("STUMFOS_LEND_VAR", "/var/lib/stumf-lend"))      # lasting: who gets the power, this PC's key, the AI's file
RUN = Path(os.environ.get("STUMFOS_LEND_RUN", "/run/stumf-lend"))          # in memory only
SOCK = Path(os.environ.get("STUMFOS_LEND_SOCK", "/run/stumf-lend.sock"))
PIPE = LIB / "bin/stumf-pipe"


# ---- how this PC is --------------------------------------------------------------------------------------------------------------------------------
class Eyes:
    """What says whether somebody is at this PC, and whether it can work at all. Everything it reads hangs under `root`, so tests use made-up PCs."""

    def __init__(self, root: Path = Path("/"), temp: Callable[[], Optional[float]] = temperature, mem: Callable[[], Dict[str, int]] = memory):
        self.root, self.temp, self.mem = root, temp, mem
        self.told: Dict[int, Tuple[int, float, bool]] = {}       # a session's own word, by its open line: whose it is, since when nobody touched it, is a film or a full screen on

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

    def somebody(self, now: float = 0) -> bool:
        """Not sure counts as yes: a desktop that says nothing about itself has somebody at it."""
        now = now or ticks()
        for s in self.sessions():
            uid = int(s.get("UID") or -1)
            words = [w for w in self.told.values() if w[0] == uid]
            if words:
                if any(busy or now - since < QUIET for _, since, busy in words):
                    return True
            elif s.get("TYPE") == "tty":
                try:
                    if time.time() - os.stat(self.root / "dev" / (s.get("TTY") or f"tty{s.get('VTNR')}")).st_atime < QUIET:
                        return True
                except OSError:
                    return True
            else:
                return True
        return self.sound()


class Cage(core.Cage):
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
                own = Path("/proc/none")                         # never there, and nobody can make it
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


def end_unit(name: str) -> None:
    """Tells the programs of one of our other units to end. They run as the same account, so that needs no administrator."""
    try:
        for p in Path(f"/sys/fs/cgroup/stumflend.slice/{name}.service/cgroup.procs").read_text().split():
            _kill(int(p), signal.SIGTERM)
    except (OSError, ValueError):
        pass


def models(uid: Optional[int] = None) -> Path:
    """Where the AI's files are: on the drive, or started from a stick in memory, where brain.py puts them then. Whoever is at the PC may read them (brain.other),
    so a PC downloads its AI once."""
    return Path(f"/dev/shm/stumf-brain-{os.getuid() if uid is None else uid}") if is_live() else VAR / "models"


def brain_env() -> Dict[str, str]:
    """What brain.py reads: its files are ours, open for the PC's own chat window too, and it starts its program as a plain child, because the limits are around all of it already."""
    return {"STUMF_BRAIN_PLAIN": "1", "STUMF_BRAIN_OPEN": "1", **({} if is_live() else {"STUMF_BRAIN_DIR": str(VAR / "models")})}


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


class Linux(core.System):
    """What lend_core.py asks of this system."""

    def __init__(self, pipe: Pipe, brain: str, eyes: Eyes, cage: core.Cage, program: Path):
        super().__init__(VAR, RUN, program, cage)
        self.way, self.brain, self.eyes = pipe, brain, eyes

    folder = property(lambda self: VAR)                           # type: ignore[assignment]
    short = property(lambda self: RUN)                            # type: ignore[assignment]

    def somebody(self) -> bool:
        return self.eyes.somebody()

    def battery(self) -> bool:
        return charger(self.eyes.root / "sys/class/power_supply") is False

    def heat(self) -> Optional[float]:
        return self.eyes.temp()

    def memory(self) -> Dict[str, int]:
        return self.eyes.mem()

    def boot(self) -> str:
        return boot()

    def board(self) -> str:
        try:
            return (self.short / "board").read_text().strip()            # put there by board() below, which may read it
        except OSError:
            return ""

    def hardware(self) -> Dict[str, Any]:
        return hardware()

    def refuse(self) -> str:
        return refuse(self.program)

    def pipe(self, words: List[str]) -> None:
        mark = self.short / "paired"                                     # the session's own watcher runs while it's there (here())
        mark.touch() if "--allow" in words and (self.folder / "paired.json").exists() else mark.unlink(missing_ok=True)
        self.way.set(" ".join(words))

    def says(self) -> str:
        return self.way.says()

    def launch(self) -> "subprocess.Popen[str]":
        env = {"PATH": "/usr/bin:/usr/sbin", "LANG": "C.UTF-8", "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(RUN), "XDG_RUNTIME_DIR": str(RUN),
               **brain_env(), **{k: v for k, v in os.environ.items() if k.startswith(("STUMFOS_", "STUMF_LEND_"))}}
        # its words go nowhere: a fault's report could hold a piece of the text it was reading
        p = subprocess.Popen([sys.executable, "-m", "stumfos.lend", "worker", self.brain, self.cage.enter()], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,      # type: ignore[attr-defined]
                             text=True, errors="replace", env=env, cwd="/", start_new_session=True)
        self.cage.leader = p.pid                                  # type: ignore[attr-defined]
        return p

    def fetch(self, yes: bool) -> None:
        """stumf-lend-get.path sees the mark."""
        if yes and not (self.short / "get.json").exists():
            (self.short / "want").touch()
        elif not yes and (self.short / "want").exists():
            (self.short / "want").unlink(missing_ok=True)
            (self.short / "get.json").unlink(missing_ok=True)
            end_unit("stumf-lend-get")

    def fetching(self) -> Dict[str, Any]:
        d = read_json(self.short / "get.json", {}) or {}
        return d if d.get("state") in ("getting", "error") else {}

    def forget(self) -> None:
        (self.short / "get.json").unlink(missing_ok=True)
        shutil.rmtree(models(), ignore_errors=True)


class Lend(core.Lend):
    """With the desktop's side of STUMF OS: a small socket, where whoever asks is known by the account."""

    def __init__(self, pipe: Optional[Pipe] = None, brain: str = "stumfos.brain", eyes: Optional[Eyes] = None, cage: Optional[core.Cage] = None, program: Path = PIPE, stay: bool = False):
        self.eyes = eyes or Eyes()
        super().__init__(Linux(pipe or Pipe(), brain, self.eyes, cage or Cage(), Path(program)), stay, Graphics())

    def from_desktop(self, d: Dict[str, Any], uid: int, line: int) -> Dict[str, Any]:
        """One line from the desktop. Whoever is signed in at this PC may do all of it."""
        do = d.get("do")
        if do != "state" and uid and (uid < 1000 or uid == 65534):
            return {"ok": False, "error": "That's for whoever is signed in at this PC."}
        if do == "here":                                          # a session's own word about itself; it counts for as long as its line is open
            quiet = d.get("quiet")
            self.eyes.told[line] = (uid, ticks() - (float(quiet) if isinstance(quiet, (int, float)) else 0), bool(d.get("busy")))
            self.look()
            return {"ok": True}
        return self.command(d)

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
                c.sendall((json.dumps(self.from_desktop(d if isinstance(d, dict) else {}, uid, line)) + "\n").encode())
        except OSError:
            pass
        finally:
            if self.eyes.told.pop(line, None):
                self.look()
            c.close()

    def answer(self, door: socket.socket) -> None:
        def listen() -> None:
            while True:
                try:
                    c, _ = door.accept()
                except OSError:
                    return
                threading.Thread(target=self.talk, args=(c,), daemon=True).start()
        threading.Thread(target=listen, daemon=True).start()
        f = RUN / "stick"
        if f.exists():                                            # the link line of the stick this PC was started from
            print(self.command({"do": "link", "line": f.read_text(), "by_hand": False}).get("error") or "The link word of the stick is used.", flush=True)
            f.unlink(missing_ok=True)
        self.serve()


def worker(brain: str, enter: str) -> int:
    """Inside the cage. Lines in, lines out, nothing on the drive."""
    if enter:
        Path(enter).write_text("0")                               # first of all, so everything it starts is in there too
    os.nice(15)
    out = os.fdopen(os.dup(1), "w")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)                  # what the AI's own program says goes nowhere
    try:
        ai: Any = importlib.import_module(brain)
    except Exception:
        ai = None
    core.work(ai, sys.stdin, out)
    return 0


def boot() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return "-"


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
    return {"name": core.name_of(s.get("name") or "STUMF OS PC"), "tier": tier, "cores": int(d.get("cores") or os.cpu_count() or 1), "ram_mb": int(d.get("ram_mb") or memory()["total"]), "gpu": str(g.get("name") or "")}


def refuse(program: Path = PIPE) -> str:
    """'' on a PC that may lend its power this way, else why not. The owner's own PCs have no such door."""
    mode = _device()[2].get("mode") or ""
    if (read_json(INSTALL, {}) or {}).get("v3") or mode in ("home", "admin"):
        return "This is one of the owner's own PCs. Its STUMF uses it without a link word."
    if mode != "guest":
        return "Nobody has said yet that this PC only shares its power: `stumf-os device guest` does."
    return "" if os.access(program, os.X_OK) else "This version of STUMF OS can't share power yet. Update it first."


# ---- the desktop's functions: for the icon, the page, the first start and the terminal ---------------------------------------------------------------
def tell(timeout: float = 20, **d: Any) -> Dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX) as c:
            c.settimeout(timeout)
            c.connect(str(SOCK))
            c.sendall((json.dumps(d) + "\n").encode())
            return json.loads(c.makefile("rb").readline() or b"{}")
    except (OSError, ValueError):
        return {"ok": False, "error": "The part that shares this PC's power isn't answering."}


LAST: Dict[str, Any] = {}                 # what it said last to this program
OFF = {"on": False, "paired": False, "waiting": False, "who": "", "percent": 0, "why": "off", "until": 0, "pause": "", "said": "", "short": "Not sharing", "text": PLAIN["off"]}


def state() -> Dict[str, Any]:
    """How it stands: lend_core.Lend.mine(). Asking costs nothing while nothing is shared."""
    try:
        mine = RUN.is_dir() or (VAR / "paired.json").exists()         # its folder is there for as long as it runs
    except OSError:
        mine = True
    d = tell(do="state", timeout=5) if mine else {}
    if d.get("ok"):
        LAST.clear()
        LAST.update(d)
        return d
    if mine and (LAST.get("paired") or LAST.get("waiting")):          # it's only slow: the icon, with its Pause and Stop, stays for as long as something may be shared
        return {**LAST, "short": "Sharing: it isn't answering right now", "text": "The part that shares this PC's power isn't answering right now. Stop and remove works all the same."}
    return dict(OFF)


def _stick(**d: Any) -> str:
    """What the stick this PC was started from has to remember, by the admin helper (device.on_stick). -> "" or what didn't work."""
    if not is_live():
        return ""
    from .daemon import ask
    r = ask("device", timeout=60, **d)
    return "" if r.get("ok") else str(r.get("error") or "The stick can't be written to.")


def link(text: Any, stick: bool = False) -> Dict[str, Any]:
    """With the link word, or the whole line, typed by somebody at this PC. It links itself then, in the background. `stick`: the next PCs started from this
    stick do so too, with nothing typed. -> state(), with "note" when the stick couldn't remember it, or {"error"}."""
    d = tell(do="link", line=str(text)[:300], timeout=40)
    if d.get("ok") and is_live():
        word, them = read_line(str(text)[:300])
        d["note"] = _stick(stopped=False, **({"link": line(word, them)} if stick else {}))
    return d


def pause(how: Any = 1) -> Dict[str, Any]:
    """For a number of hours, or until the next "start"."""
    return tell(do="pause", **{"for": how})


def resume() -> Dict[str, Any]:
    return tell(do="resume")


def stop() -> Dict[str, Any]:
    """Stop and remove: the pairing, the keys and the AI's file are gone, and it stays that way on this PC until somebody types the link word here. "note" says
    when a stick couldn't remember that."""
    d = tell(do="stop", timeout=60)
    if d.get("ok"):
        d["note"] = _stick(stopped=True)
    return d


# ---- what else runs --------------------------------------------------------------------------------------------------------------------------------
class Quiet:
    """Seconds since the last key or mouse, from the mark the session's own watcher (session/idle) leaves after 30 quiet seconds and takes away at a touch. A film
    that asks for the screen to stay on counts as a touch there. The PC's clock is only believed for a mark that was there before this began: it may be set later."""

    def __init__(self, folder: Path):
        self.f, self.since, self.new = folder / "stumf-quiet", None, False       # type: Path, Optional[float], bool

    def now(self) -> float:
        try:
            t = self.f.stat().st_mtime
        except OSError:
            self.since, self.new = None, True
            return 0.0
        if self.since is None:
            self.since = ticks() - 30 - (0 if self.new else max(0.0, min(time.time() - t, ticks())))
        return ticks() - self.since


def busy() -> bool:
    """A full screen or sound, whoever makes it."""
    if run("wlrctl", "toplevel", "find", "state:fullscreen", timeout=5).returncode == 0:
        return True
    return any("RUNNING" in x for x in run("pactl", "list", "short", "sinks", timeout=5).stdout.splitlines())


def here(once: bool = False) -> int:
    """In the session of whoever is signed in: tells the service, over a line that stays open, for how long nobody touched the PC. A touch is told within half a second."""
    if not once:
        threading.Thread(target=_stick, kwargs={"linked": True}, daemon=True).start()
    quiet = Quiet(Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"))
    while (RUN / "paired").exists():
        try:
            with socket.socket(socket.AF_UNIX) as c:
                c.settimeout(10)
                c.connect(str(SOCK))
                f, told, sent, on, looked = c.makefile("rb"), None, 0.0, False, 0.0
                while (RUN / "paired").exists():
                    t = time.monotonic()
                    q = quiet.now()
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


def prepare() -> int:
    """As root, right before stumf-lend.service: what its account may not read itself. The number of this PC's board, of which only a fingerprint ever leaves
    this PC, and the link line of the stick when it has just been started from one."""
    import pwd

    from . import common
    from .device import _number

    def word(f: str) -> str:
        try:
            return Path("/sys/class/dmi/id", f).read_text(errors="replace")
        except OSError:
            return ""
    own = core.board(word("product_uuid"), word("board_serial")) or (_number("board") if is_live() else "")      # on a stick nothing else could be kept
    link = ""
    for f in (common.RUN / "link", common.VAR / "link"):          # started from the stick, or put on this PC's drive from it (whole.py)
        if f.exists():
            link = f.read_text()
            f.unlink()
    a = pwd.getpwnam("stumf-lend")
    os.setgroups([])
    os.setgid(a.pw_gid)
    os.setuid(a.pw_uid)                                           # from here on it can't do more in that account's folder than the account itself
    core.save(RUN / "board", own.encode(), True)
    if link:
        core.save(RUN / "stick", link.encode(), True)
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
        os.chmod(SOCK, 0o666)                                    # nosec B103: everybody at this PC may ask it, as at the one from systemd
        door.listen(16)
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(0))
    Lend().answer(door)
    return 0


def main(a: List[str] = ()) -> Any:      # type: ignore[assignment]
    """stumf-os lend [state | link WORD | pause [HOURS|start] | resume | stop]"""
    do, more = (a[0] if a else "state"), list(a[1:])
    if do in ("serve", "here", "get"):
        return {"serve": serve, "here": here, "get": get}[do]()
    if do == "window":
        from .lend_ui import main as window
        return window()
    if do == "worker":
        return worker(more[0], more[1] if len(more) > 1 else "")
    if do == "prepare":
        return prepare()
    if do not in ("state", "link", "pause", "resume", "stop"):
        raise Stop("stumf-os lend state, link WORD, pause [HOURS or start], resume or stop")
    show = "--json" in more
    more = [x for x in more if x != "--json"]
    d = state() if do == "state" else link(" ".join(more)) if do == "link" else pause(more[0] if more else 1) if do == "pause" else resume() if do == "resume" else stop()
    if d.get("error"):
        raise Stop(d["error"])
    print(json.dumps(d, indent=1) if show else "Stopped and removed. This PC shares nothing any more." if do == "stop" else f"{d['short']}. {d['text']}")
    if d.get("note") and not show:
        print(d["note"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
