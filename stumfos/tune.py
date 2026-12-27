"""PC Doctor's administrator half: the settings of this PC that make it quicker or cooler, as presets that work at once, without a restart, on any PC
STUMF OS runs on: installed, beside another system, or from the USB stick.

    state()            what this PC has now, setting by setting, with the preset that is on
    apply(name, own)   turns a preset on: normal, work, gaming, ai, max, or own (his choice per setting)
    back()             every setting exactly as it was before the first preset

Only the settings in KNOBS can be changed, each to a value it knows. What was there before is written down first, every change is read back, and one
this PC doesn't have, or refuses, is left out and said. Nothing here closes a program, touches a drive's contents, or needs a restart.

A quick preset is held inside safe heat: while one is on, a watcher takes the processor's top speed down a step when the PC stays too hot, and gives it
back when it has cooled (`Watch`). That is better than what the processor does by itself then: it stumbles between full speed and very slow."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .common import RUN, VAR, Stop, memory, note, read_json, run, temperature, write_json

STATE = VAR / "tune.json"
HELD = RUN / "tune-held"                         # the processor's top speed before the watcher took it down; gone after a restart, like the speed itself
ROOT = Path("/")
PRESETS: Dict[str, Tuple[str, str]] = {
    "normal": ("Normal", "The way STUMF OS comes: quiet, cool and quick enough."),
    "work": ("Workspace", "Programs and windows answer first, many can be open, and big copies don't make the rest wait."),
    "gaming": ("Gaming", "Full speed for the picture and the processor, short waits on Wi-Fi, and background work waits."),
    "ai": ("AI", "The processor and memory go to STUMF and the AI on this PC, and big files are read faster."),
    "max": ("MAX", "Every setting at its quickest for this PC, inside safe heat."),
    "own": ("Your own", "Each setting the way you choose it."),
}


def _read(p: str) -> str:
    return (ROOT / p).read_text().strip()


def _write(p: str, v: Any) -> None:
    (ROOT / p).write_text(str(v))


def _all(pat: str) -> List[str]:
    return sorted(str(x.relative_to(ROOT)) for x in ROOT.glob(pat))


def _chosen(t: str) -> str:
    m = re.search(r"\[([\w-]+)\]", t)
    return m.group(1) if m else t.strip()


class Knob:
    """One setting: its words, its values, and how it's read and written. `have()` is False on a PC without it."""

    def __init__(self, i: str, label: str, why: str, values: Dict[str, str], read: Callable[[], str], write: Callable[[str], None]):
        self.id, self.label, self.why, self.values, self._r, self._w = i, label, why, values, read, write

    def now(self) -> Optional[str]:
        try:
            return self._r()
        except (OSError, ValueError, IndexError, KeyError):
            return None

    def set(self, v: str) -> str:
        """'' when the setting has that value afterwards, else why not."""
        try:
            self._w(v)
        except (OSError, Stop, ValueError) as e:
            return f"This PC doesn't take it ({getattr(e, 'strerror', None) or e})."
        got = self.now()
        return "" if got == v else f"It stayed at {self.word(got)}."

    def word(self, v: Any) -> str:
        return "each drive its own way" if v == "mixed" else self.values.get(str(v), str(v))

    def back(self, was: Any) -> str:
        """To what was written down: one value, or one for each drive."""
        return put(was) if isinstance(was, dict) else "" if self.now() == was else self.set(was)


def _sys(p: str) -> Tuple[Callable[[], str], Callable[[str], None]]:
    f = "proc/sys/" + p.replace(".", "/")
    return (lambda: _read(f)), (lambda v: _write(f, v))


LINKS = "sys/class/scsi_host/host*/link_power_management_policy"


def parts(i: str) -> Dict[str, str]:
    """The setting's own files with what is in them now, for a PC whose drives don't all have the same."""
    L = {"drive": [f"sys/block/{d}/queue/scheduler" for d in drives()], "ahead": [f"sys/block/{d}/queue/read_ahead_kb" for d in drives()], "link": _all(LINKS)}.get(i, [])
    return {p: _chosen(_read(p)) for p in L}


def put(was: Dict[str, str]) -> str:
    """Each file gets its own value back. '' when all of them have it."""
    bad = ""
    for p, v in was.items():
        if not re.fullmatch(r"sys/(?:block/[\w-]+/queue/(?:scheduler|read_ahead_kb)|class/scsi_host/host\d+/link_power_management_policy)", p) or not (ROOT / p).exists():
            continue                                  # a drive that has gone needs nothing
        try:
            _write(p, v)
            bad = bad or ("" if _chosen(_read(p)) == v else "One of the drives kept its value.")
        except OSError as e:
            bad = f"This PC doesn't take it ({e.strerror or e})."
    return bad


def _many(pat: str, pick: Callable[[str], str] = lambda t: t) -> Tuple[Callable[[], str], Callable[[str], None]]:
    """The same small file for several parts of the PC: it counts as set when all have it."""
    def r() -> str:
        L = {pick(_read(p)) for p in _all(pat)}
        if not L:
            raise ValueError("not here")
        return L.pop() if len(L) == 1 else "mixed"

    def w(v: str) -> None:
        for p in _all(pat):
            _write(p, v)
    return r, w


def _profile_r() -> str:
    r = run("powerprofilesctl", "get", timeout=10)
    if r.returncode or not r.stdout.strip():
        raise ValueError("not here")
    return r.stdout.strip()


def _profile_w(v: str) -> None:
    if run("powerprofilesctl", "set", v, timeout=10).returncode:
        raise Stop("there is no such mode here")


def drives() -> List[str]:
    """The built-in drives, by name. Not the stick, not memory drives."""
    return [p.split("/")[2] for p in _all("sys/block/*/queue/scheduler") if re.match(r"(sd|nvme|mmcblk|vd)", p.split("/")[2]) and "boot" not in p and "/usb" not in str((ROOT / p).resolve())]


def _sched_r() -> str:
    L = {_chosen(_read(f"sys/block/{d}/queue/scheduler")) for d in drives()}
    if not L:
        raise ValueError("not here")
    return L.pop() if len(L) == 1 else "mixed"


def _sched_w(v: str) -> None:
    for d in drives():
        _write(f"sys/block/{d}/queue/scheduler", v)


def _ahead_r() -> str:
    L = {_read(f"sys/block/{d}/queue/read_ahead_kb") for d in drives()}
    if not L:
        raise ValueError("not here")
    return L.pop() if len(L) == 1 else "mixed"


def _ahead_w(v: str) -> None:
    for d in drives():
        _write(f"sys/block/{d}/queue/read_ahead_kb", v)


def _radios() -> List[str]:
    return [p.split("/")[3] for p in _all("sys/class/net/*/wireless")]


def _wifi_r() -> str:
    L = {("off" if "off" in run("iw", "dev", d, "get", "power_save", timeout=10).stdout else "on") for d in _radios()}
    if not L or run("iw", "--version", timeout=10).returncode:
        raise ValueError("not here")
    return L.pop() if len(L) == 1 else "mixed"


def _wifi_w(v: str) -> None:
    for d in _radios():
        run("iw", "dev", d, "set", "power_save", v, timeout=10)


def _gpu_r() -> str:
    c = _all("sys/class/drm/card[0-9]/gt_min_freq_mhz")
    if not c:
        raise ValueError("not here")
    lo, now = int(_read(c[0].replace("gt_min", "gt_RPn"))), int(_read(c[0]))
    return "low" if now <= lo + 25 else "ready"


def _gpu_w(v: str) -> None:
    for c in _all("sys/class/drm/card[0-9]/gt_min_freq_mhz"):
        lo, hi = int(_read(c.replace("gt_min", "gt_RPn"))), int(_read(c.replace("gt_min", "gt_RP0")))
        _write(c, lo if v == "low" else (lo + hi) // 2)


def _dirty_r() -> str:
    n = int(_read("proc/sys/vm/dirty_bytes"))
    return "small" if n and n <= 300 << 20 else "usual"


def _dirty_w(v: str) -> None:
    if v == "small":
        _write("proc/sys/vm/dirty_background_bytes", 64 << 20)
        _write("proc/sys/vm/dirty_bytes", 256 << 20)
    else:
        _write("proc/sys/vm/dirty_background_ratio", 10)
        _write("proc/sys/vm/dirty_ratio", 20)


KNOBS: List[Knob] = [
    Knob("power", "Processor mode", "How eagerly the processor goes to full speed.", {"power-saver": "saving", "balanced": "balanced", "performance": "full speed"}, _profile_r, _profile_w),
    Knob("gpu", "Graphics chip", "Whether it rests at its lowest speed or stays ready.", {"low": "rests", "ready": "stays ready"}, _gpu_r, _gpu_w),
    Knob("drive", "Who goes first at the drive", "What is on the screen, or whoever asked first.", {"bfq": "what's on the screen", "mq-deadline": "in turn, never late", "kyber": "short waits", "none": "whoever asks"}, _sched_r, _sched_w),
    Knob("ahead", "Reading ahead", "How much of a file is read before a program asks for it.", {"128": "a little", "512": "some", "2048": "a lot", "4096": "very much"}, _ahead_r, _ahead_w),
    Knob("writes", "Big copies", "Written in small steps, so the rest of the PC doesn't stand still meanwhile.", {"usual": "in big steps", "small": "in small steps"}, _dirty_r, _dirty_w),
    Knob("squeeze", "Squeezing unused memory", "How early memory that nobody uses is packed together to make room.", {"60": "late", "120": "early", "150": "earlier", "180": "very early"}, *_sys("vm.swappiness")),
    Knob("files", "Remembering files", "How long the list of files stays in memory.", {"50": "long", "100": "normal", "200": "short"}, *_sys("vm.vfs_cache_pressure")),
    Knob("pages", "Memory in big pieces", "Quicker for programs that use a lot of it, like an AI.", {"madvise": "when a program asks", "always": "always", "never": "never"}, *_many("sys/kernel/mm/transparent_hugepage/enabled", _chosen)),
    Knob("wifi", "Wi-Fi saving", "Saving power makes every answer from the internet wait a little.", {"on": "saves power", "off": "always awake"}, _wifi_r, _wifi_w),
    Knob("link", "Drive's cable", "Whether the way to the drive sleeps in short breaks.", {"max_performance": "always awake", "med_power_with_dipm": "sleeps in breaks", "medium_power": "sleeps a little", "min_power": "sleeps deeply"}, *_many(LINKS)),
    Knob("sends", "Sending on a weak line", "Keeps uploads and calls steady on Wi-Fi that loses pieces.", {"cubic": "the usual way", "bbr": "steady"}, *_sys("net.ipv4.tcp_congestion_control")),
]
BY = {k.id: k for k in KNOBS}


def wanted(name: str) -> Dict[str, str]:
    """What a preset means on this PC. A small or slow PC gets other values than a big one."""
    if name not in PRESETS or name == "normal":
        return {}
    small = memory().get("total", 0) < 6000
    fast = any(d.startswith("nvme") for d in drives())
    first = "none" if fast else "bfq"
    base = {"drive": first, "writes": "small", "squeeze": "150" if small else "120", "files": "50" if not small else "100"}
    return {
        "work": {**base, "power": "balanced", "ahead": "512", "pages": "madvise", "sends": "bbr"},
        "gaming": {**base, "power": "performance", "gpu": "ready", "ahead": "512", "wifi": "off", "link": "max_performance", "sends": "bbr"},
        "ai": {**base, "power": "performance", "ahead": "4096", "pages": "always", "squeeze": "180" if small else "150", "link": "max_performance"},
        "max": {**base, "power": "performance", "gpu": "ready", "ahead": "2048", "pages": "always" if not small else "madvise", "wifi": "off", "link": "max_performance", "sends": "bbr"},
        "own": {},
    }[name]


def saved() -> Dict[str, Any]:
    d = read_json(STATE, {})
    return d if isinstance(d, dict) else {}


def state() -> Dict[str, Any]:
    s = saved()
    L = [{"id": k.id, "label": k.label, "why": k.why, "now": v, "word": k.word(v), "was": s.get("was", {}).get(k.id), "values": [{"v": a, "word": b} for a, b in k.values.items() if _can(k, a)]} for k in KNOBS for v in [k.now()] if v is not None]
    return {"preset": s.get("preset", "normal"), "presets": [{"id": i, "name": n, "about": a} for i, (n, a) in PRESETS.items()], "settings": L, "own": s.get("own") or {}, "since": s.get("t"), "heat": {"now": temperature(), "limit": LIMIT, "held": WATCH.held}}


def _can(k: Knob, v: str) -> bool:
    if k.id == "drive":
        return all(v in _read(f"sys/block/{d}/queue/scheduler").replace("[", " ").replace("]", " ").split() for d in drives())
    if k.id == "power":
        return v in run("powerprofilesctl", "list", timeout=10).stdout
    return True


def apply(name: str, own: Optional[Dict[str, Any]] = None, quiet: bool = False) -> Dict[str, Any]:
    if name not in PRESETS:
        raise Stop("There's no preset with that name.")
    if name == "normal":
        return back()
    want = wanted(name) if name != "own" else {str(k): str(v) for k, v in (own or {}).items()}
    for k, v in want.items():
        if k not in BY or v not in BY[k].values:
            raise Stop(f"{k} can't be set to that.")
    s = saved()
    was: Dict[str, Any] = dict(s.get("was") or {})
    done: List[Dict[str, Any]] = []
    # from one preset to the next goes by way of how it was, so nothing of the last one stays behind
    for i, v in was.items():
        if i not in want and i in BY and BY[i].now() is not None:
            BY[i].back(v)
    for i, v in want.items():
        k = BY[i]
        now = k.now()
        if now is None:
            continue
        if not _can(k, v):
            done.append({"id": i, "label": k.label, "was": k.word(now), "now": k.word(now), "ok": False, "why": "This PC doesn't have it."})
            continue
        if i not in was:
            was[i] = parts(i) if now == "mixed" else now
            write_json(STATE, {**s, "was": was, "preset": s.get("preset", "normal"), "t": int(time.time())})          # what it was is safe before it changes
        why = "" if now == v else k.set(v)
        done.append({"id": i, "label": k.label, "was": k.word(now), "now": k.word(k.now()), "ok": not why, "why": why, "changed": now != v and not why})
    s = {"preset": name, "was": was, "own": want if name == "own" else s.get("own") or {}, "t": int(time.time())}
    write_json(STATE, s)
    WATCH.on(name != "work")
    if not quiet:
        note("tune", f"PC Doctor: {PRESETS[name][0]} is on.", True, f"{sum(bool(x.get('changed')) for x in done)} settings changed")
    return {"preset": name, "done": done}


def back() -> Dict[str, Any]:
    s = saved()
    done = []
    WATCH.on(False)
    left: Dict[str, Any] = {}                    # what didn't go back stays written down, so Normal can be pressed again
    for i, v in (s.get("was") or {}).items():
        k = BY.get(i)
        now = k.now() if k else None
        if k is None or now is None:
            continue
        why = k.back(v)
        done.append({"id": i, "label": k.label, "was": k.word(now), "now": k.word(k.now()), "ok": not why, "why": why, "changed": now != k.now() and not why})
        if why:
            left[i] = v
    write_json(STATE, {"preset": "normal", "was": left, "own": s.get("own") or {}, "t": int(time.time())})
    if done:
        note("tune", "PC Doctor: everything is as it was before.", all(x["ok"] for x in done))
    return {"preset": "normal", "done": done}


def again() -> int:
    """At the start of the PC, from the admin helper: the preset he chose is on again. What was there before the first one stays written down, because
    the processor's mode is remembered by its own service and would be taken for the way it was."""
    s = saved()
    if s.get("preset", "normal") != "normal":
        try:
            apply(s["preset"], s.get("own"), quiet=True)
        except (Stop, OSError) as e:
            print(f"The preset couldn't be turned on again: {e}", flush=True)
    return 0


def main(a: List[str] = ()) -> Any:
    """stumf-os tune [NAME]: what is on, or another preset. The work is done by the admin helper, which also keeps an eye on the heat."""
    from .daemon import ask
    d = ask("tune", do="apply" if a else "state", preset=a[0] if a else "", timeout=60)
    if d.get("error"):
        raise Stop(str(d["error"]))
    if a:
        for x in d.get("done") or []:
            print(f"{x['label']}: {x['was']} -> {x['now']}" + ("" if x["ok"] else f"   ({x['why']})"))
        print(f"{PRESETS[d['preset']][0]} is on.")
        return 0
    return d


# ---- heat ------------------------------------------------------------------------------------------------------------------------------------------------
LIMIT = 82                                       # degrees; the processor starts to slow itself down a little above this on small PCs
FLOOR = 60                                       # percent of its top speed it always keeps


def _top_r() -> int:
    p = "sys/devices/system/cpu/intel_pstate/max_perf_pct"
    if (ROOT / p).exists():
        return int(_read(p))
    c = _all("sys/devices/system/cpu/cpufreq/policy*/scaling_max_freq")
    if not c:
        raise ValueError("not here")
    return round(100 * int(_read(c[0])) / int(_read(c[0].replace("scaling_max", "cpuinfo_max"))))


def _top_w(pct: int) -> None:
    p = "sys/devices/system/cpu/intel_pstate/max_perf_pct"
    if (ROOT / p).exists():
        return _write(p, pct)
    for c in _all("sys/devices/system/cpu/cpufreq/policy*/scaling_max_freq"):
        _write(c, int(_read(c.replace("scaling_max", "cpuinfo_max"))) * pct // 100)


def _held() -> int:
    d = read_json(HELD, {})
    n = d.get("held") if isinstance(d, dict) else None
    return n if isinstance(n, int) and FLOOR <= n <= 100 else 100


class Watch:
    """Reads the heat every few seconds while a quick preset is on. Too hot for a while: the top speed goes down a step. Cool for a while: back up."""

    def __init__(self) -> None:
        self.held, self.hot, self.cool = _held(), 0, 0          # the admin helper may have been started again in the middle of a hot moment
        self._go: Optional[threading.Event] = None
        self._lock = threading.Lock()

    def on(self, yes: bool) -> None:
        with self._lock:
            if not yes:
                if self._go is not None:
                    self._go.set()
                    self._go = None
                self.free()
            elif self._go is None and yes:
                self._go = threading.Event()
                threading.Thread(target=self._run, args=(self._go,), daemon=True).start()

    def free(self) -> None:
        if self.held != 100:
            self._top(100)
        self.held, self.hot, self.cool = 100, 0, 0

    def step(self, t: Optional[float]) -> int:
        """One reading. -> the top speed in percent from now on."""
        if t is None:
            return self.held
        self.hot = self.hot + 1 if t >= LIMIT else 0
        self.cool = self.cool + 1 if t < LIMIT - 12 else 0
        new = self.held
        if self.hot >= 3 and self.held > FLOOR:
            new, self.hot = max(FLOOR, self.held - 10), 0
        elif self.cool >= 8 and self.held < 100:
            new, self.cool = min(100, self.held + 10), 0
        if new != self.held and self._top(new):
            self.held = new
        return self.held

    def _top(self, pct: int) -> bool:
        """`pct` of the top speed the PC had before; at 100 that speed is back and nothing is noted any more."""
        try:
            d = read_json(HELD, {}) or {}
            was = int(d.get("was") or _top_r())
            _top_w(max(1, was * pct // 100))
            if pct == 100:
                HELD.unlink(missing_ok=True)
            else:
                write_json(HELD, {"was": was, "held": pct})
            return True
        except (OSError, ValueError):
            return False

    def _run(self, stop: threading.Event) -> None:
        while not stop.wait(5):
            t = temperature()
            with self._lock:                      # never a step after Normal gave the speed back
                if not stop.is_set():
                    self.step(t)


WATCH = Watch()
