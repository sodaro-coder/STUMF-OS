"""The PC's own AI: every PC gets the smartest one it runs well, while it stays usable for whoever sits at it.

    pick(device.read(), beside_mb)    the smartest model that fits beside everything else and is expected to write 8 words a second or more
    get(model, progress)              downloads it: goes on where it stopped, size and sum checked, never fills the drive
    ready()                           pick, get, measure it here; too slow steps down once. It's what `stumf-os brain get` and the timer do
    ask(messages, max_tokens, schema, share)   one answer; starts the AI when it isn't running
    stream(messages, max_tokens, say, halt)    the same with the words as they come (chat.py)
    share(percent)                    how much of the PC it may use from now on: 100, 30 while somebody else is at it, 0 stops it
    state() / start() / stop()

It runs as the user's own unit stumf-brain.service with limits on memory and processor, without any network, and answers only on
$XDG_RUNTIME_DIR/stumf-brain/ai.sock (llama.cpp's /v1/chat/completions). Inside the unit `serve` watches: it ends after 10 quiet minutes and as
soon as the PC runs short of memory. In Windows (windows/) the helper there keeps it in a job object of its own instead, and it answers on
127.0.0.1 to whoever knows a password made at each start. Which models there are is below, what they're worth is in brain_marks.py, how it was tested: docs/PC_AI.md."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from . import brain_marks as M
from .common import Stop, charger, memory, read_json, run
from .smallai import _Socket, program

try:
    import fcntl
    import pwd
except ImportError:                       # Windows
    fcntl = pwd = None                    # type: ignore[assignment]

UNIT = "stumf-brain"
GOOD = 8.0                        # words (tokens) a second under which it's too slow to be useful
CTX = 4096                        # the working space that needs_mb counts with
QUIET = 600                       # seconds without a question until it ends
KEEP_FREE = 6 * 1024              # MB of the drive that always stay free, or a tenth of it (at most 20 GB)
WINDOWS = os.name == "nt"
STICK_MB = 7500                   # memory a PC must have before a stick may keep a model in it


def _m(id: str, name: str, repo: str, files: Sequence[Tuple[str, int]], kv_kb: int, thinks: bool = True, card_mb: int = 0, home: str = "") -> Dict[str, Any]:
    k = M.MARKS[id]
    P = [{"file": f, "bytes": b, "sha256": s, "url": f"https://huggingface.co/{repo}/resolve/{k['commit'] or 'main'}/{f}"} for (f, b), s in zip(files, k["sha256"])]
    return {"id": id, "name": name, "file": P[0]["file"], "url": P[0]["url"], "sha256": P[0]["sha256"], "bytes": sum(b for _, b in files), "parts": P,
            "needs_mb": k["needs_mb"], "active_mb": k["active_mb"], "smart": k["smart"], "thinks": thinks, "licence": "Apache 2.0",
            "licence_at": f"https://huggingface.co/{home or repo}", "kv_kb": kv_kb, "card_mb": card_mb, "pinned": bool(k["commit"] and all(k["sha256"]))}


# Tested and left out: MiniCPM5 2B (63 of 100, and slower than Qwen3.5 2B with 78) and Nanbeige4.3 3B (80, a third of the speed of Qwen3.5 4B with 86).
# Smallest first. kv_kb: memory for each token of context. card_mb: for an AI made of many experts, of which only a few work on each word:
# what must be on the graphics card when the experts stay in the PC's memory.
CATALOG: List[Dict[str, Any]] = [
    _m("minicpm5-1b", "MiniCPM5 1B", "openbmb/MiniCPM5-1B-GGUF", [("MiniCPM5-1B-Q4_K_M.gguf", 688065920)], 24),
    _m("qwen3.5-2b", "Qwen3.5 2B", "unsloth/Qwen3.5-2B-GGUF", [("Qwen3.5-2B-Q4_K_M.gguf", 1280835840)], 12, home="Qwen/Qwen3.5-2B"),
    _m("qwen3.5-4b", "Qwen3.5 4B", "unsloth/Qwen3.5-4B-GGUF", [("Qwen3.5-4B-Q4_K_M.gguf", 2740937888)], 32, home="Qwen/Qwen3.5-4B"),
    _m("qwen3.5-9b", "Qwen3.5 9B", "unsloth/Qwen3.5-9B-GGUF", [("Qwen3.5-9B-Q4_K_M.gguf", 5680522464)], 32, home="Qwen/Qwen3.5-9B"),
    _m("minicpm5-15b", "MiniCPM5 15B", "openbmb/MiniCPM5-15B-A2.5B-GGUF", [("MiniCPM5-15B-A2.5B-Q4_K_M.gguf", 9115883936)], 28, card_mb=1200),
    _m("qwen3.8-27b", "Qwen3.8 27B", "unsloth/Qwen3.8-27B-GGUF", [("Qwen3.8-27B-UD-Q4_K_M.gguf", 16564259744)], 64, home="Qwen/Qwen3.8-27B"),
    _m("qwen4-35b", "Qwen4 35B", "ggml-org/Qwen4-35B-A3B-GGUF", [("Qwen4-35B-A3B-Q4_K-00001-of-00003.gguf", 10948032), ("Qwen4-35B-A3B-Q4_K-00002-of-00003.gguf", 27989660224),
                                                                ("Qwen4-35B-A3B-Q4_K-00003-of-00003.gguf", 4897230240)], 28, card_mb=3500, home="Qwen/Qwen4-35B-A3B"),
]


def model(id: Any) -> Optional[Dict[str, Any]]:
    return next((m for m in CATALOG if m["id"] == id), None)


# ---- which one -----------------------------------------------------------------------------------------------------------------------
def hardware() -> Dict[str, Any]:
    """This PC in numbers. device.py reads it; without it (an older system) only the processor and the memory count."""
    try:
        from . import device
        d = dict(device.read())
    except Exception:                     # noqa: BLE001 a PC it can't read well still gets the AI its processor and memory allow
        try:
            t = Path("/proc/cpuinfo").read_text()
        except OSError:
            t = ""
        flags = set((re.search(r"^flags\s*:(.*)$", t, re.M) or [0, ""])[1].split())
        n = os.cpu_count() or 1
        mhz = [float(x) for x in re.findall(r"^cpu MHz\s*:\s*([\d.]+)", t, re.M)]
        d = {"cores": len(set(re.findall(r"physical id\s*:\s*(\d+).*?core id\s*:\s*(\d+)", t, re.S))) or n, "threads": n, "ghz": round(max(mhz or [2000]) / 1000, 1),
             "flags": [x for x in ("avx", "avx2") if x in flags] + (["avx512"] if "avx512f" in flags else []), "ram_mb": memory()["total"], "gpus": []}
    return d


def _mode() -> str:
    try:
        from . import device
        return str(device.mode() or "")
    except Exception:                     # noqa: BLE001
        return "?"


def _live() -> bool:
    from .live import is_live
    return is_live()


def points(d: Dict[str, Any]) -> float:
    f = set(d.get("flags") or [])
    c, t = d.get("cores") or 1, d.get("threads") or 1
    return (c + .3 * max(0, t - c)) * (d.get("ghz") or 2) * (1.6 if f & {"avx2", "avx512"} else 1.2 if "avx" in f else 1)


def beside(d: Dict[str, Any]) -> int:
    """MB of memory that stay for the desktop and everything somebody opens."""
    r = d.get("ram_mb") or 0
    return int(1600 if r < 6000 else min(8000, 1600 + (r - 6000) * .25))


def card(d: Dict[str, Any]) -> int:
    """The biggest graphics card's own memory in MB. A chip that shares the PC's memory has none: it isn't faster at writing, and the screen needs it."""
    return max([int(g.get("vram_mb") or 0) for g in d.get("gpus") or [] if not g.get("shared")] or [0])


def _reads(d: Dict[str, Any], rate: float = 0) -> float:
    """MB of an AI the processor gets through in a second: its own speed, or what the memory delivers."""
    r, c, t = d.get("ram_mb") or 0, d.get("cores") or 1, d.get("threads") or 1
    top = 24 if d.get("laptop") or r < 9000 else 130 if t >= 48 else 60 if c >= 12 and r > 30000 else 35
    return rate or min(points(d) * M.RATE, top) * 1024


def _card_reads(vram: int) -> float:
    return (60 if vram < 8000 else 110 if vram < 12000 else 200 if vram < 20000 else 500) * 1024       # cautious: the real ones do 100 to 1800 GB a second


def room(m: Dict[str, Any], ctx: int = CTX) -> int:
    return int(m["needs_mb"] + m["kv_kb"] * (ctx - CTX) / 1024)


def _ctx(mb: int) -> int:
    return 4096 if mb < 7000 else 8192 if mb < 24000 else 16384


def place(m: Dict[str, Any], d: Dict[str, Any], beside_mb: Optional[int] = None, percent: int = 100, rate: float = 0) -> Optional[Dict[str, Any]]:
    """Where it would run here and how fast: {"where": "card" | "both" | "processor", "ctx", "words"}, or None when it doesn't fit.
    All of it on the card, or none. "both" only for an AI of many experts: they stay in the PC's memory, the rest is on the card."""
    ram, vram = d.get("ram_mb") or 0, card(d)
    ram_left = min(ram - (beside(d) if beside_mb is None else beside_mb), ram * percent / 100 if percent < 100 else ram)
    vram_left = min(vram - 900, vram * percent / 100 if percent < 100 else vram)
    if d.get("stick") and (ram < STICK_MB or m["bytes"] >> 20 > ram * .35):
        return None
    file_too = (m["bytes"] >> 20) if d.get("stick") else 0             # on a stick the file lies in the memory, wherever the AI runs
    out: List[Dict[str, Any]] = []
    for ctx in sorted({_ctx(vram), 4096}, reverse=True):
        if room(m, ctx) <= vram_left and ram_left >= 1200 + file_too:
            out.append({"where": "card", "ctx": ctx, "words": min(150.0, _card_reads(vram) / m["active_mb"])})
            break
    for ctx in sorted({_ctx(ram), 4096}, reverse=True):
        if room(m, ctx) <= ram_left:
            w = _reads(d, rate) / m["active_mb"]
            out.append({"where": "processor", "ctx": ctx, "words": w})
            if m["card_mb"] and w < 25 and m["card_mb"] + 900 + m["kv_kb"] * ctx / 1024 <= vram_left:
                out.append({"where": "both", "ctx": ctx, "words": w * 1.6})
            break
    return max(out, key=lambda x: x["words"]) if out else None


def drive_left(d: Dict[str, Any]) -> float:
    """MB that a download may use: 6 GB or a tenth of the drive stay free, whatever is more (but never more than 20 GB)."""
    if "disk_free_mb" not in d:
        return float("inf")
    return d["disk_free_mb"] - max(KEEP_FREE, min(20480, (d.get("disk_mb") or 0) // 10))


def pick(d: Dict[str, Any], beside_mb: Optional[int] = None, percent: int = 100, skip: Sequence[str] = (), here: Sequence[str] = (), rate: float = 0,
         of: Optional[Sequence[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """The smartest that fits and writes well; of nearly equal ones the quickest. beside_mb: memory that has to stay for everything else (None: its own rule).
    percent: how much of the PC it may use. here: models already on the drive. rate: MB a second as measured on this PC."""
    L = []
    for m in CATALOG if of is None else of:
        p = place(m, d, beside_mb, percent, rate)
        if p and m["id"] not in skip and (m["id"] in here or m["bytes"] >> 20 <= drive_left(d)):
            L.append((m, p["words"] * (percent / 100 if p["where"] != "processor" else min(1, percent / 100 * (d.get("threads") or 1) / (d.get("cores") or 1)))))
    fast = [x for x in L if x[1] >= (GOOD if percent == 100 else 3)]
    if fast:
        best = max(m["smart"] for m, _ in fast)
        return max((x for x in fast if x[0]["smart"] >= best - 3), key=lambda x: (min(x[1], 40), x[0]["smart"]))[0]
    slow = [x for x in L if x[1] >= GOOD / 2 or percent < 100]           # a very old PC: the quickest one is still of use
    return max(slow, key=lambda x: x[1])[0] if slow else None


def why_none(d: Dict[str, Any], skip: Sequence[str] = ()) -> str:
    """Why pick() found nothing, in words for the person at the PC."""
    gb = lambda mb: f"{mb / 1024:.1f}".rstrip("0").rstrip(".") + " GB"          # noqa: E731
    r, small = d.get("ram_mb") or 0, CATALOG[0]
    if d.get("stick") and r < STICK_MB:
        return f"This runs from the stick, so an AI would have to stay in this PC's memory. It has {gb(r)}, and that takes 8 GB or more."
    if not place(small, d):
        return f"This PC has {gb(r)} of memory. Even the smallest AI needs {gb(small['needs_mb'])} beside everything else."
    if small["bytes"] >> 20 > drive_left(d):
        return f"There's too little free room on the drive: {gb(d['disk_free_mb'])}. The smallest AI takes {gb(small['bytes'] >> 20)}, and {gb(d['disk_free_mb'] - drive_left(d))} always stay free."
    return "This PC's processor is too slow for an AI of its own."


# ---- where things are ------------------------------------------------------------------------------------------------------------------
def _uid() -> int:
    return os.getuid() if hasattr(os, "getuid") else 0


def run_dir() -> Path:
    p = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/stumf-{_uid()}") / "stumf-brain"
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def folder() -> Path:
    """The models. On a stick: in the PC's memory, gone when it's switched off."""
    if os.environ.get("STUMF_BRAIN_DIR"):
        return Path(os.environ["STUMF_BRAIN_DIR"])
    if _live():
        return Path(f"/dev/shm/stumf-brain-{_uid()}")
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "stumf-brain"


def other() -> Optional[Path]:
    """Somebody else's PC gets its AI once: the lent power (lend.py) brings it, and whoever is at the PC reads the same files here. None when there are none."""
    if os.environ.get("STUMF_BRAIN_OPEN"):
        return None                                              # this is the lent power itself
    from . import lend
    try:
        p = lend.models(pwd.getpwnam("stumf-lend").pw_uid)
        return p if p != folder() and (p / "brain.json").is_file() else None
    except (KeyError, OSError):
        return None


def _make(p: Path) -> None:
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        if not str(p).startswith("/dev/shm"):                                    # its own part of the drive, so the hourly undo points don't hold on to old models
            run("btrfs", "subvolume", "create", p, timeout=20)
        mode = 0o755 if os.environ.get("STUMF_BRAIN_OPEN") else 0o700
        p.mkdir(exist_ok=True, mode=mode)
        p.chmod(mode)


def _write(f: Path, d: Any) -> None:
    t = f.with_name(f".{f.name}.{os.getpid()}")
    t.write_text(json.dumps(d, indent=1) + "\n")
    for again in range(20 if WINDOWS else 1):
        try:
            return os.replace(t, f)
        except PermissionError:                                   # Windows: somebody reads the old one in this very moment
            if again == 19 or not WINDOWS:
                raise
            time.sleep(.05)


def kept() -> Dict[str, Any]:
    """{sig, chosen, small, slow:[ids], measured:{id: {tok_s, read_s, where, at}}, off, no_card}: what was chosen and measured on this PC."""
    d = read_json(folder() / "brain.json", {})
    d = d if isinstance(d, dict) else {}
    if not d.get("off") and not any(_whole(folder(), m) for m in CATALOG if m["id"] == d.get("chosen")):
        o = other()
        x = read_json(o / "brain.json", {}) if o else {}
        if isinstance(x, dict) and any(_whole(o, m) for m in CATALOG if m["id"] == x.get("chosen")):      # type: ignore[arg-type]
            return x
    return d


def _keep(k: Dict[str, Any]) -> None:
    _make(folder())
    _write(folder() / "brain.json", k)


def own(m: Dict[str, Any]) -> List[Path]:
    return [folder() / p["file"] for p in m["parts"]]


def files(m: Dict[str, Any]) -> List[Path]:
    """Where a model is: here, or with the lent power."""
    o = None if _whole(folder(), m) else other()
    return [o / p["file"] for p in m["parts"]] if o and _whole(o, m) else own(m)


def _whole(at: Path, m: Dict[str, Any]) -> bool:
    """Whole files only: a name without .part is given after the sum was right."""
    try:
        return all((at / p["file"]).stat().st_size == p["bytes"] for p in m["parts"])
    except OSError:
        return False


def have(m: Dict[str, Any]) -> bool:
    if _whole(folder(), m):
        return True
    o = other()
    return bool(o and _whole(o, m))


def _shares() -> Dict[str, Any]:
    """How the lent power stands with its AI, while it brings the files or is about to. {} otherwise, also while it's paused."""
    if os.environ.get("STUMF_BRAIN_OPEN"):
        return {}
    from . import lend
    s = lend.state()
    a = dict(s.get("ai") or {"state": "none"})
    return a if s.get("paired") and (a.get("state") == "getting" or a.get("state") == "none" and s.get("percent")) else {}


def here() -> List[Dict[str, Any]]:
    return [m for m in CATALOG if have(m)]


def server() -> str:
    """The program: the build for every processor and graphics card (image/llm.sh any), else the plain one."""
    for p in (os.environ.get("STUMF_BRAIN_SERVER") or "", "/usr/libexec/stumf-os/llm/llama-server"):
        if p and os.access(p, os.X_OK):
            return p
    return program()


def cards() -> List[Tuple[str, int]]:
    """The graphics cards the program can really use here: [(name, MB)]. Asked once for each start of the PC."""
    f, s = run_dir() / "cards.json", server()
    d = read_json(f, None)
    if isinstance(d, dict) and d.get("by") == s:
        return [tuple(x) for x in d["cards"]]                    # type: ignore[misc]
    t = run(s, "--list-devices", timeout=30, cwd="/").stdout if "/llm/" in s or os.environ.get("STUMF_BRAIN_SERVER") else ""
    L = [(n.strip(), int(mb)) for n, mb in re.findall(r"^\s+Vulkan\d+:\s*(.+?)\s*\((\d+) MiB", t, re.M) if "llvmpipe" not in n]
    _write(f, {"by": s, "cards": L})
    return L


def look() -> Dict[str, Any]:
    """hardware(), with the drive or memory a model would go to, and without a card the program can't use."""
    d = hardware()
    d["stick"] = _live() and not os.environ.get("STUMF_BRAIN_DIR")
    p = folder()
    while not p.exists():
        p = p.parent
    u = shutil.disk_usage(p)
    if d["stick"]:
        d.pop("disk_free_mb", None)
    else:
        d["disk_free_mb"], d["disk_mb"] = u.free >> 20, u.total >> 20
    if card(d) and not cards():
        d["gpus"] = [g for g in d["gpus"] if g.get("shared")]
    d["sig"] = sig(d)
    return _no_card(d) if kept().get("no_card") else d


def _no_card(d: Dict[str, Any]) -> Dict[str, Any]:
    return {**d, "gpus": [g for g in d.get("gpus") or [] if g.get("shared")]}


def sig(d: Dict[str, Any]) -> str:
    """Changes when the PC got more or less memory, another card or processor, or when a new test changed the marks: then it chooses again."""
    return d.get("sig") or f"{round((d.get('ram_mb') or 0) / 1024)}-{card(d) // 1024}-{d.get('cores')}-{M.VERSION}"


# ---- getting it --------------------------------------------------------------------------------------------------------------------------
class Wrong(Exception):
    """What came down isn't the file that was tested."""


def _hold(f: Any, wait: bool = False) -> None:
    """This open file is ours until it's closed. Raises OSError when somebody else has it."""
    if fcntl:
        return fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    import msvcrt
    while True:
        try:
            f.seek(0)
            return msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)      # type: ignore[attr-defined]
        except OSError:
            if not wait:
                raise
            time.sleep(.1)


@contextmanager
def _alone() -> Iterator[None]:
    f = open(run_dir() / "get.lock", "w")
    try:
        _hold(f)
    except OSError:
        f.close()
        raise Stop("It's already being downloaded.") from None
    try:
        yield
    finally:
        f.close()


def _busy() -> bool:
    try:
        with open(run_dir() / "get.lock", "w") as f:
            _hold(f)
        return False
    except OSError:
        return True


class _Pace:
    """Leaves the network some air: it looks how fast the line is for a few seconds, then uses 60% of that, and looks again every three minutes."""

    def __init__(self, part: float = .6, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.part, self.clock, self.sleep = part, clock, sleep
        self.t0, self.n, self.top = clock(), 0, 0.0

    def __call__(self, n: int) -> None:
        self.n += n
        t = self.clock() - self.t0
        if not self.top:
            if t >= 6:
                self.top, self.t0, self.n = self.n / t, self.clock(), 0
        elif t > 180:
            self.top, self.t0, self.n = 0.0, self.clock(), 0
        else:
            ahead = self.n / (self.top * self.part) - t
            if ahead > .05:
                self.sleep(min(ahead, 5))


def _sum(f: Path) -> str:
    """The sum of what is on the drive, read back from the drive itself and not from the memory."""
    h = hashlib.sha256()
    if WINDOWS:                                                   # it has no way to ask for that
        with open(f, "rb") as i:
            return hashlib.file_digest(i, "sha256").hexdigest()
    with open(f, "rb") as i:
        os.fsync(i.fileno())
        os.posix_fadvise(i.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        n = 0
        while True:
            b = i.read(4 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)
            os.posix_fadvise(i.fileno(), n, len(b), os.POSIX_FADV_DONTNEED)
            n += len(b)


def _part(url: str, to: Path, size: int, got: Callable[[int], None], open_: Callable[..., Any], pace: Callable[[int], None], free: Callable[[], float],
          sleep: Callable[[float], None]) -> None:
    """One file into `to`, from where an earlier try stopped. A broken line is tried again for as long as something still arrives now and then."""
    tries = 0
    while True:
        at = to.stat().st_size if to.exists() else 0
        if at == size:
            return
        if at > size:
            to.unlink()
            at = 0
        why = ""
        try:
            q = urllib.request.Request(url, headers={"User-Agent": "stumf-os", **({"Range": f"bytes={at}-"} if at else {})})
            with open_(q, timeout=40) as r:
                if at and getattr(r, "status", 200) != 206:             # it can't go on in the middle: from the start
                    at = 0
                with open(to, "ab" if at else "wb") as o:
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        if at + len(b) > size:
                            raise Wrong("the file is bigger than it should be")
                        if free() < 0:
                            raise Stop("The drive is getting full, so the download of the AI stopped. It goes on when there's room again.")
                        o.write(b)
                        at += len(b)
                        tries = 0
                        got(at)
                        pace(len(b))
            if at == size:
                return
            why = "the line broke"
        except urllib.error.HTTPError as e:
            if e.code == 416:
                to.unlink(missing_ok=True)
            elif e.code not in (408, 425, 429) and e.code < 500:
                raise Stop(f"The place the AI is kept doesn't have it any more (answer {e.code}).") from None
            why = f"answer {e.code}"
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, OSError) and e.errno in (28, 122):         # full, or over somebody's limit
                raise Stop("The drive is full, so the AI couldn't be downloaded.") from None
            why = str(getattr(e, "reason", e))
        tries += 1
        if tries > 8:
            raise Stop(f"The AI couldn't be downloaded: {why[:120]}. What came down is kept, and the next try goes on from there.")
        sleep(min(90, 2 ** tries))


def get(m: Dict[str, Any], progress: Optional[Callable[[float], Any]] = None, open_: Callable[..., Any] = urllib.request.urlopen,
        polite: bool = True, sleep: Callable[[float], None] = time.sleep, left: Optional[Callable[[], float]] = None) -> List[Path]:
    """Downloads a model and checks it. progress gets 0 to 100. A file gets its real name only after its sum was right."""
    if have(m):
        return files(m)
    if not m["pinned"]:
        raise Stop(f"{m['name']} isn't released for STUMF OS yet: its test hasn't been finished.")
    d = folder()

    def room_left(need: float = 0) -> float:
        u = shutil.disk_usage(d)
        return (u.free >> 20) - need - (300 if str(d).startswith("/dev/shm") else max(KEEP_FREE, min(20480, (u.total >> 20) // 10)))
    left = left or room_left
    with _alone():
        _make(d)
        total, done = m["bytes"], 0
        for p in m["parts"]:
            f = d / (p["file"] + ".part")
            done += f.stat().st_size if f.exists() else p["bytes"] if (d / p["file"]).exists() else 0
        if left() < (total - done) >> 20:
            raise Stop(f"There's too little free room on the drive for {m['name']}: it takes {total / 1e9:.1f} GB, and some room always stays free.")
        said, before = [0.0], 0

        def tell(n: int, extra: str = "") -> None:
            if time.monotonic() - said[0] > .5 or extra or n >= total:
                said[0] = time.monotonic()
                pc = min(99.9, 100 * n / total)
                _write(run_dir() / "getting.json", {"id": m["id"], "percent": round(pc, 1), "what": extra})
                if progress:
                    progress(pc)
        try:
            for p in m["parts"]:
                to, tmp = d / p["file"], d / (p["file"] + ".part")
                for again in (False, True):
                    if to.exists() and to.stat().st_size == p["bytes"]:
                        break
                    try:
                        _part(p["url"], tmp, p["bytes"], lambda n, b=before: tell(b + n), open_, _Pace() if polite else (lambda n: None), left, sleep)
                        tell(before + p["bytes"], "checking")
                        if _sum(tmp) != p["sha256"]:
                            raise Wrong("its sum is wrong")
                        os.replace(tmp, to)
                    except Wrong as e:
                        tmp.unlink(missing_ok=True)
                        if again:
                            raise Stop(f"The download of {m['name']} was thrown away twice: {e}.") from None
                before += p["bytes"]
        finally:
            (run_dir() / "getting.json").unlink(missing_ok=True)
    if progress:
        progress(100)
    return files(m)


def ready(progress: Optional[Callable[[str, float], Any]] = None, **kw: Any) -> Dict[str, Any]:
    """_ready, and when it can't be done the reason is kept for state()."""
    f = run_dir() / "failed.json"
    try:
        f.unlink(missing_ok=True)
        return _ready(progress, **kw)
    except Stop as e:
        if not _busy():
            _write(f, {"why": str(e)})
        raise


def _ready(progress: Optional[Callable[[str, float], Any]] = None, d: Optional[Dict[str, Any]] = None, fetch: Callable[..., Any] = get,
           measure_: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Everything until this PC has its AI: choose, download, measure, one step down when it's too slow here, then the small one for the time
    when somebody else uses the PC (only on a guest's PC). Returns state()."""
    if _mode() == "home":
        raise Stop("Your STUMF lives on this PC and keeps using the AIs on the internet, so it gets none of its own.")
    if _shares():
        raise Stop("The AI is on its way already: sharing power brings it, and it answers here too then.")
    d, k, measure_ = d or look(), kept(), measure_ or measure
    if k.get("sig") != sig(d):
        k = {"sig": sig(d), "measured": {}, "slow": []}
    k.pop("off", None)
    k.setdefault("slow", [])
    k.setdefault("measured", {})
    free = [m for m in CATALOG if m["pinned"]]
    if not free:
        raise Stop("The AIs for this version of STUMF OS are still being tested, so there's none to download yet.")
    now = [m["id"] for m in here()]
    m = model(k.get("chosen")) or pick(d, skip=k["slow"], here=now, of=free)
    if m is None:
        _keep(k)
        raise Stop(why_none(d, k["slow"]))
    show = lambda x: (lambda pc: progress(x["name"], pc)) if progress else None          # noqa: E731
    fetch(m, show(m))
    while m["id"] not in k["measured"]:
        n = None
        try:
            r = k["measured"][m["id"]] = measure_(m)
        except Stop:
            if memory()["available"] < m["needs_mb"] + _floor(d.get("ram_mb") or 0) and not card(d):
                raise                                         # the PC is full right now; that's not the AI's fault
            k["slow"].append(m["id"])                         # it doesn't run here at all: the next one
            _keep(k)
            m = pick(d, skip=k["slow"], here=now, of=free)
            if m is None:
                raise
            fetch(m, show(m))
            continue
        k["chosen"] = m["id"]
        if r.get("no_card") and not k.get("no_card"):         # the card didn't take it, so everything is chosen for the processor from now on
            k["no_card"], d = True, _no_card(d)
            n = pick(d, skip=k["slow"], here=now, of=free)
            n = None if n is m and r["tok_s"] >= GOOD else n
        elif r["tok_s"] < GOOD and not r.get("busy") and not k.get("stepped"):
            rate = r["tok_s"] * m["active_mb"] if r["where"] == "processor" else 0
            n = pick(d, skip=[*k["slow"], m["id"]], here=now, rate=rate, of=[x for x in free if x["active_mb"] < m["active_mb"]])
            if n:
                k["slow"].append(m["id"])
                k["stepped"] = True
        _keep(k)
        if n is None or n is m:
            break
        fetch(n, show(n))
        m = n
    k["chosen"] = m["id"]
    k.pop("small", None)
    if _mode() == "guest":                                    # 30% of the memory while the PC's own person is at it
        s = pick(d, percent=30, here=[x["id"] for x in here()], of=free)
        if s:
            k["small"] = s["id"]
            if s["id"] != m["id"]:
                fetch(s, show(s))
    _keep(k)
    for x in here():
        if x["id"] not in (k["chosen"], k.get("small")):
            for f in own(x):
                f.unlink(missing_ok=True)
    for f in folder().glob("*.part"):
        f.unlink()
    return state()


def fetch_apart() -> None:
    """ready() in a unit of its own, for a window that may be closed meanwhile. How it goes stands in state()."""
    (run_dir() / "failed.json").unlink(missing_ok=True)
    r = run("systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}-get-now", "--description=Gets this PC its own AI", "-p", "CPUWeight=idle", "-p", "IOWeight=10",
            "/usr/bin/stumf-os", "brain", "get", timeout=20)
    if r.returncode and "already" not in r.stderr:
        _write(run_dir() / "failed.json", {"why": "The download couldn't be started: " + r.stderr.strip()[:160]})


def auto() -> str:
    """The timer's look: gets this PC its AI when nothing speaks against it. Returns what it did or why not."""
    mode, k = _mode(), kept()
    if mode not in ("guest", "admin"):
        return "nothing to do: nobody said yet whose PC this is" if mode in ("", "?") else "nothing to do: STUMF lives here"
    if k.get("off"):
        return "somebody took the AI off this PC, so it stays off"
    if mode == "guest":                                          # by itself it comes once, with the lent power; without that only when somebody asks for it (chat.py)
        o = other()
        for m in CATALOG:
            if o and _whole(o, m) and _whole(folder(), m) and not running():
                for f in own(m):
                    f.unlink(missing_ok=True)
        return "nothing to do: on somebody else's PC it comes with the lent power, or when somebody asks for it"
    d = look()
    if k.get("sig") == sig(d) and k.get("chosen") in [m["id"] for m in here()] and k["chosen"] in k.get("measured", {}):
        return "it's here"
    if charger() is False:
        return "waits for the charger"
    if "yes" in run("nmcli", "-g", "GENERAL.METERED", "device", "show", timeout=10).stdout:
        return "waits for a connection that isn't counted"
    return f"{ready(d=d).get('name')} is ready"


def remove() -> None:
    """Takes the AI off this PC; it stays off until somebody presses the button again."""
    stop()
    for m in CATALOG:
        for f in own(m):
            f.unlink(missing_ok=True)
            f.with_name(f.name + ".part").unlink(missing_ok=True)
    _keep({"off": True})


# ---- running it ------------------------------------------------------------------------------------------------------------------------------
def _note(why: str) -> None:
    _write(run_dir() / "why.json", {"why": why, "at": int(time.time())})


def _floor(total: int) -> int:
    """MB of free memory under which it makes room at once."""
    return int(max(300, min(2000, total * .07)))


def sock() -> Path:
    return run_dir() / "ai.sock"


def _line(timeout: float) -> Tuple[http.client.HTTPConnection, Dict[str, str]]:
    """-> (a way to the AI's program, the headers it wants). In Windows every program can reach 127.0.0.1, so there it wants a password too."""
    h = {"Content-Type": "application/json"}
    if not WINDOWS:
        return _Socket(str(sock()), timeout), h
    try:
        h["Authorization"] = "Bearer " + (run_dir() / "ai.key").read_text().strip()
    except OSError:
        pass
    return http.client.HTTPConnection("127.0.0.1", _plan().get("port") or 1, timeout=timeout), h


def _at() -> Tuple[List[str], Dict[str, int]]:
    """-> (the program's words for where it answers, the same for the plan)."""
    if not WINDOWS:
        return ["--host", str(sock())], {}
    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    (run_dir() / "ai.key").write_text(secrets.token_hex(32) + "\n")
    return ["--host", "127.0.0.1", "--port", str(port), "--api-key-file", str(run_dir() / "ai.key")], {"port": port}


def _http(method: str, path: str, body: Any = None, timeout: float = 5) -> Dict[str, Any]:
    c, h = _line(timeout)
    try:
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        d = json.loads(r.read() or b"{}")
    finally:
        c.close()
    if r.status != 200:
        raise Stop(_said(d, r.status))
    return d


def _said(d: Any, code: int) -> str:
    e = d.get("error") if isinstance(d, dict) else None
    t = str(e.get("message") if isinstance(e, dict) else d)[:200]
    if "shutting down" in t:
        raise ConnectionResetError(t)
    # its own words may repeat a piece of the question, and this sentence goes to the PC that asked, or into a log: only the number
    return "That's more text than the AI on this PC can hold at once." if "context" in t else f"The AI on this PC answered with an error ({code})."


def _awake() -> bool:
    try:
        return _http("GET", "/health", timeout=3).get("status") == "ok"
    except (OSError, ValueError, Stop, http.client.HTTPException):
        return False


def _working() -> bool:
    try:
        return any(x.get("is_processing") for x in _http("GET", "/slots", timeout=3))           # type: ignore[attr-defined]
    except (OSError, ValueError, Stop, http.client.HTTPException):
        return True


def _plan() -> Dict[str, Any]:
    d = read_json(run_dir() / "plan.json", {})
    return d if isinstance(d, dict) else {}


_HAND: List[Any] = []


def _by_hand() -> bool:
    """Without systemd (only the tests do this): the same program without the outer limits."""
    return bool(os.environ.get("STUMF_BRAIN_PLAIN"))


def running() -> bool:
    if WINDOWS:
        return bool(_HAND) and _HAND[0].poll() is None
    if _by_hand():
        pid = _plan().get("pid") or 0
        try:
            os.kill(pid, 0)
            return pid > 0 and "Z" not in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return False
    return run("systemctl", "--user", "is-active", UNIT, timeout=10).stdout.strip() in ("active", "activating")


def threads(d: Dict[str, Any], percent: int = 100) -> int:
    """The real cores; one fewer where a core has no second thread to spare. They wait for each other at every step, so with one too many on a busy
    PC all of them stand still (measured: 4 of 4 cores beside other work wrote nothing in 25 seconds, 2 of 4 wrote over 100 words a second)."""
    c, t = max(1, int(d.get("cores") or 1)), int(d.get("threads") or d.get("cores") or 1)
    n = c if t > c or c == 1 else c - 1
    return n if percent >= 100 else max(1, min(n, round(t * percent / 100)))


def flags(m: Dict[str, Any], p: Dict[str, Any], d: Dict[str, Any], percent: int = 100, at: Sequence[str] = ()) -> List[str]:
    n = threads(d, percent)
    big = (d.get("ram_mb") or 0) > 12000
    return [server(), "--model", str(files(m)[0]), *(at or ["--host", str(sock())]), "--ctx-size", str(p["ctx"]), "--parallel", "1", "--threads", str(n), "--threads-batch", str(n), "--poll", "0",
            "--threads-http", "2", "--batch-size", "512", "--ubatch-size", "512" if p["where"] != "processor" else "256", "--cache-ram", "512" if big else "96", "--ctx-checkpoints", "4", "--reasoning", "off",
            "--fit", "off", "--no-ui", "--offline", "--no-warmup", "--log-verbosity", os.environ.get("STUMF_BRAIN_LOG") or "1",
            *(["--device", "none", "--n-gpu-layers", "0"] if p["where"] == "processor" else ["--n-gpu-layers", "999", *(["--cpu-moe"] if p["where"] == "both" else [])])]


def unit(m: Dict[str, Any], p: Dict[str, Any], d: Dict[str, Any], percent: int) -> List[str]:
    """The box it runs in. The file's pages count too, but the system may take those back; what the AI holds itself may not pass the limit."""
    # (with a limit close to the file's size the kernel throws pages out and reads them in again without end: measured with the 9 GB one on 16 GB)
    limits = {"MemoryMax": f"{round((room(m, p['ctx']) if p['where'] != 'card' else 2500) * 1.15) + (900 if (d.get('ram_mb') or 0) < 6000 else 1500)}M", "MemorySwapMax": "0", "CPUWeight": "idle", "IOWeight": "10", "Nice": "19", "OOMPolicy": "stop",
              "OOMScoreAdjust": "900", "NoNewPrivileges": "yes", "RestrictAddressFamilies": "AF_UNIX", "LimitCORE": "0", "TimeoutStopSec": "6", "UMask": "0077", "WorkingDirectory": "/",
              "StandardOutput": "null", **({"CPUQuota": _quota(d, percent)} if percent < 100 else {})}
    return ["systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}", "--description=This PC's own AI", *(x for k, v in limits.items() for x in ("-p", f"{k}={v}")),
            f"--setenv=PYTHONPATH={Path(__file__).parent.parent}", *(f"--setenv={k}={os.environ[k]}" for k in ("STUMF_BRAIN_DIR", "STUMF_BRAIN_LOG") if os.environ.get(k)),
            sys.executable, "-P", "-m", "stumfos.brain", "serve"]


def _quota(d: Dict[str, Any], percent: int) -> str:
    return f"{max(10, percent * (d.get('threads') or os.cpu_count() or 1))}%"


def _best_here(d: Dict[str, Any], percent: int, available: Optional[int] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Of the models on this PC: the chosen one when it may run now, else the small one."""
    k, L = kept(), []
    if not k.get("chosen") and not here():
        raise Stop("This PC has no AI of its own yet.")
    for i in dict.fromkeys([k.get("chosen"), k.get("small"), *[m["id"] for m in here()]]):
        m = model(i)
        if m and have(m):
            p = place(m, d, percent=percent)
            if p:
                L.append((m, p))
    if not L:
        raise Stop("The AI on this PC is too big to run while somebody uses it." if percent < 100 else "The AI on this PC doesn't fit into its memory any more.")
    a = memory()["available"] if available is None else available
    for m, p in L:
        need = 900 if p["where"] == "card" else room(m, p["ctx"])
        if a >= need + _floor(d.get("ram_mb") or 0):
            return m, p
    raise Stop("The programs that are open need this PC's memory, so its AI waits. Close something big and ask again.")


@contextmanager
def _lock(name: str, wait: bool = True) -> Iterator[bool]:
    """True while this program holds it. It goes away with the program, so nothing stays locked after a crash."""
    with open(run_dir() / f"{name}.lock", "a") as f:
        try:
            _hold(f, wait)
            yes = True
        except OSError:
            yes = False
        yield yes


def _person() -> bool:
    """Is somebody at this PC getting an answer in the chat window right now? Lent work never takes the AI away from them."""
    with _lock("person", wait=False) as free:
        return not free


def _lately() -> bool:
    """Somebody at this PC asked it a moment ago, so it stays loaded for them, whatever its size."""
    try:
        return time.time() - (run_dir() / "person.at").stat().st_mtime < QUIET
    except OSError:
        return False


def start(percent: int = 0, wait: float = 180, d: Optional[Dict[str, Any]] = None, only: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Loads it, or keeps the one that runs. Returns the plan: {id, where, ctx, share}."""
    percent = percent or _share()
    if percent <= 0:
        raise Stop("This PC isn't sharing its power right now.")
    with _lock("start"):
        if _awake():
            p = _plan()
            # begun with a smaller share: loaded again with all threads, and maybe the smarter one, as soon as it isn't in the middle of something
            if (p.get("began") or 100) < percent and not _working():
                return _start(percent, wait, d, only)
            if ((p.get("share") or 100) == percent or share(percent)) and (not only or p.get("id") == only["id"]):
                return p
        return _start(percent, wait, d, only)


def _start(percent: int, wait: float, d: Optional[Dict[str, Any]], only: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not server():
        raise Stop("The program that runs the AI isn't on this PC.")
    d = d or look()
    for again in (False, True):
        m, p = (only, place(only, d, percent=percent)) if only else _best_here(d, percent)
        if not p:
            raise Stop("This AI doesn't fit into this PC's memory.")
        stop()
        at, where = _at()
        plan = {"id": m["id"], **p, "share": percent, "began": percent, "flags": flags(m, p, d, percent, at), "quiet": QUIET, "threads": d.get("threads"), **where}
        _write(run_dir() / "plan.json", plan)
        (run_dir() / "share").write_text(str(percent))
        (run_dir() / "why.json").unlink(missing_ok=True)
        if WINDOWS:                                                      # the helper's job object keeps its share and ends it, so it needs nobody to watch it
            _HAND[:] = [subprocess.Popen(plan["flags"], cwd=str(run_dir()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         env={**os.environ, "GGML_NO_BACKTRACE": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))]
        elif _by_hand():
            q = subprocess.Popen([sys.executable, "-m", "stumfos.brain", "serve"], cwd=Path(__file__).parent.parent, stdin=subprocess.DEVNULL, start_new_session=True)
            _HAND[:] = [q]
            _write(run_dir() / "plan.json", {**plan, "pid": q.pid})
        else:
            r = run(*unit(m, p, d, percent), timeout=30)
            if r.returncode:                                             # never without its limits
                raise Stop("The AI couldn't be started inside its limits: " + r.stderr.strip()[:200])
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if _awake():
                return plan
            time.sleep(.3)
            if not running():
                break
        why = (read_json(run_dir() / "why.json", {}) or {}).get("why")
        stop()
        if why:
            raise Stop(why)
        if p["where"] == "processor" or again:
            raise Stop("The AI on this PC didn't start: not enough memory, or a damaged file.")
        d = _no_card(d)                                                  # the card didn't take it: once more on the processor
    raise AssertionError


def stop(why: str = "") -> None:
    if why:
        _note(why)
    if WINDOWS:
        if running():
            _HAND[0].terminate()
            try:
                _HAND[0].wait(8)
            except subprocess.TimeoutExpired:
                pass
        _HAND.clear()
        (run_dir() / "ai.key").unlink(missing_ok=True)
    elif _by_hand():
        pid = _plan().get("pid") or 0
        if running():
            os.kill(pid, signal.SIGTERM)
            for _ in range(80):
                if not running():
                    break
                time.sleep(.1)
            if _HAND and _HAND[0].pid == pid:
                _HAND[0].poll()
    else:
        run("systemctl", "--user", "stop", UNIT, timeout=30)
        run("systemctl", "--user", "reset-failed", UNIT, timeout=10)
    sock().unlink(missing_ok=True)


def _share() -> int:
    try:
        return max(0, min(100, int((run_dir() / "share").read_text())))
    except (OSError, ValueError):
        return 100


def share(percent: int) -> bool:
    """From now on it may use this much of the PC: also in the middle of an answer. False when it had to stop, because it's too big for that share:
    the next question starts the smaller one."""
    percent = max(0, min(100, int(percent)))
    if percent < 100 and _person():
        return True
    (run_dir() / "share").write_text(str(percent))
    p = _plan()
    if not p.get("id") or not running():
        return True
    m, d = model(p["id"]), hardware()
    if card(d) and p.get("where") == "processor":
        d["gpus"] = []
    if percent <= 0 or not m or percent < 100 and not _lately() and not place(m, d, percent=percent):
        stop("Somebody is using the PC, so its AI made room.")
        return False
    _write(run_dir() / "plan.json", {**p, "share": percent})
    if not _by_hand() and not WINDOWS:
        run("systemctl", "--user", "set-property", "--runtime", UNIT, f"CPUQuota={_quota(d, percent) if percent < 100 else ''}", timeout=10)
    return True


def body(messages: List[Dict[str, str]], max_tokens: int, schema: Optional[Dict[str, Any]] = None, flow: bool = False) -> Dict[str, Any]:
    b: Dict[str, Any] = {"messages": messages, "max_tokens": int(max_tokens), "temperature": 0 if schema else .3, "top_p": .9, "stream": flow, "cache_prompt": True,
                         "chat_template_kwargs": {"enable_thinking": False}}
    if schema:
        b["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
    return b


def _clean(t: str) -> str:
    return re.sub(r"(?s)^\s*<think>.*?(</think>|$)", "", t).strip()


def _lost(e: BaseException) -> str:
    """Why an answer broke off."""
    w = read_json(run_dir() / "why.json", {}) or {}
    return w["why"] if w.get("why") and time.time() - w.get("at", 0) < 60 else "The AI took too long." if isinstance(e, TimeoutError) else "The AI on this PC stopped in the middle of an answer."


def ask(messages: List[Dict[str, str]], max_tokens: int = 800, schema: Optional[Dict[str, Any]] = None, share: int = 100, timeout: float = 900) -> Dict[str, Any]:
    """{text, tokens, secs, model}. share: 1 to 100, how much of the PC it may use for this. Raises Stop with a plain reason."""
    if share < 100 and _person():
        raise Stop("Somebody at this PC is talking to its AI right now.")
    for again in (False, True):
        t0 = time.monotonic()
        p = start(share)
        try:
            r = _http("POST", "/v1/chat/completions", body(messages, max_tokens, schema), timeout)
            break
        except (OSError, http.client.HTTPException, ValueError) as e:
            if again or isinstance(e, TimeoutError) or p.get("id") == kept().get("small"):
                raise Stop(_lost(e)) from None                          # once more: the small one may do it while somebody uses the PC
    t = str(((r.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return {"text": _clean(t), "tokens": int((r.get("usage") or {}).get("completion_tokens") or 0), "secs": round(time.monotonic() - t0, 2), "model": model(p["id"])["name"],
            "timings": r.get("timings") or {}}


def stream(messages: List[Dict[str, str]], max_tokens: int, say: Callable[[str], Any], halt: Callable[[], bool] = lambda: False) -> str:
    """The answer piece by piece, for the person at this PC: with its whole power. When halt() says so the line is closed, and it stops writing at once."""
    with _lock("person"):
        (run_dir() / "person.at").touch()
        start(100)
        (c, h), all_ = _line(300), ""
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body(messages, max_tokens, flow=True)), h)
            r = c.getresponse()
            if r.status != 200:
                raise Stop(_said(json.loads(r.read() or b"{}"), r.status))
            for ln in r:
                if halt():
                    break
                if not ln.startswith(b"data: {"):
                    continue
                d = json.loads(ln[6:])
                if d.get("error"):
                    raise Stop(_said(d, 500))
                t = ((d.get("choices") or [{}])[0].get("delta") or {}).get("content")
                if t:
                    all_ += t
                    say(t)
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise Stop(_lost(e)) from None
        finally:
            c.close()
            (run_dir() / "person.at").touch()
    return _clean(all_)


TEXT = ("The corner shop on Mill Road opens at seven and closes at nine in the evening. On Sundays it opens at ten. It sells bread, milk, fruit, newspapers and a few tools. "
        "The owner bought it eleven years ago from an uncle who had run it since 1974. Two people work there in the mornings and one in the afternoons. ")


def measure(m: Dict[str, Any], d: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """How fast it reads and writes on this PC: the better of two tries, because something else may have been busy. Unloads it afterwards."""
    d = d or look()
    was = _share()
    try:
        p = start(100, d=d, only=m)
        S = [_http("POST", "/v1/chat/completions", {**body([{"role": "user", "content": f"({i}) " + TEXT * 4 + "\nTell this again in your own words, in about 100 words."}], 80), "cache_prompt": False}, 400)
             .get("timings") or {} for i in range(2)]
    finally:
        stop()
        (run_dir() / "share").write_text(str(was))
    load = (os.getloadavg()[0] if hasattr(os, "getloadavg") else 0) - (d.get("cores") or 1)
    return {"tok_s": round(max(float(s.get("predicted_per_second") or 0) for s in S), 1), "read_s": round(max(float(s.get("prompt_per_second") or 0) for s in S), 1),
            "where": p["where"], "at": int(time.time()), **({"busy": True} if load > (d.get("cores") or 1) * .5 else {}), **({"no_card": True} if p["where"] == "processor" and card(d) else {})}


def state() -> Dict[str, Any]:
    """{id, name, state: none | getting | ready | running | error, tok_s, percent, why} and where it runs, for the bar, the chat and the lent power."""
    k = kept()
    m = model(k.get("chosen"))
    out: Dict[str, Any] = {"id": m["id"] if m else "", "name": m["name"] if m else "", "state": "none", "tok_s": (k.get("measured", {}).get(k.get("chosen")) or {}).get("tok_s", 0), "percent": 0, "why": ""}
    g = read_json(run_dir() / "getting.json", None)
    if isinstance(g, dict) and _busy() and model(g.get("id")):
        return {**out, "id": g["id"], "name": model(g["id"])["name"], "state": "getting", "percent": g.get("percent", 0), "why": "Checking what came down." if g.get("what") else ""}
    if m and have(m):
        p, w = _plan(), read_json(run_dir() / "why.json", {}) or {}
        on = _awake()
        now = model(p.get("id")) if on else None
        return {**out, "state": "running" if on else "ready", "percent": 100, "why": "" if on else w.get("why", ""), **({"now": now["name"], "where": p.get("where"), "ctx": p.get("ctx")} if now else {})}
    if k.get("off"):
        return {**out, "why": "It was taken off this PC."}
    x = _shares()
    if x.get("state") == "getting":
        return {**out, "id": str(x.get("id") or ""), "name": str(x.get("name") or ""), "state": "getting", "percent": x.get("percent", 0)}
    if _mode() == "home":
        return {**out, "why": "Your STUMF lives on this PC and keeps using the AIs on the internet."}
    d = look()
    w = pick(d, skip=k.get("slow") or [], here=[x["id"] for x in here()])
    if not w:
        return {**out, "why": why_none(d)}
    if not any(x["pinned"] for x in CATALOG):
        return {**out, "why": "The AIs for this version of STUMF OS are still being tested."}
    bad = (read_json(run_dir() / "failed.json", {}) or {}).get("why")
    if bad:
        return {**out, "id": w["id"], "name": w["name"], "state": "error", "why": bad}
    return {**out, "id": w["id"], "name": w["name"], "why": f"It isn't on this PC yet. {w['name']} fits it ({w['bytes'] / 1e9:.1f} GB to download)."}


# ---- inside the unit -------------------------------------------------------------------------------------------------------------------------
def _pressure() -> float:
    """Percent of the last ten seconds in which every program had to wait for memory."""
    try:
        return float(re.search(r"^full avg10=([\d.]+)", Path("/proc/pressure/memory").read_text(), re.M)[1])        # type: ignore[index]
    except (OSError, TypeError, ValueError):
        return 0.0


def short(total: int, available: int, pressure: float) -> bool:
    """Other programs need the memory. The kernel also counts it as pressure when the AI's own file is read in, so that number only matters when little is left."""
    return available < _floor(total) or pressure > 12 and available < 2 * _floor(total)


def serve(mem: Callable[[], Dict[str, int]] = memory, pressure: Callable[[], float] = _pressure, tick: float = .3) -> int:
    """The unit's own program: starts the server, keeps its share, and ends it when nobody asks or the PC needs the memory."""
    plan = _plan()
    q = subprocess.Popen(plan["flags"], cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=None if os.environ.get("STUMF_BRAIN_LOG") else subprocess.DEVNULL,
                         env={**os.environ, "GGML_NO_BACKTRACE": "1"})
    ended = {"why": None}

    def end(*_a: Any) -> None:
        ended["why"] = ended["why"] or ""
    signal.signal(signal.SIGTERM, end)
    signal.signal(signal.SIGINT, end)
    last, seen, tight, t_look = time.monotonic(), None, 0, 0.0
    on_card = plan["where"] != "processor"
    code = 0
    while ended["why"] is None:
        if q.poll() is not None:
            code = 1
            break
        percent = _share()
        if on_card and 0 < percent < 100:                    # the card has no quota: it works for its share of the time and rests for the others
            t = tick * percent / 100
            q.send_signal(signal.SIGCONT)
            time.sleep(t)
            q.send_signal(signal.SIGSTOP)
            time.sleep(tick - t)
            q.send_signal(signal.SIGCONT)
        else:
            time.sleep(tick)
        now = time.monotonic()
        if now - t_look < 2:
            continue
        t_look, a = now, mem()
        tight = tight + 1 if short(a["total"], a["available"], pressure()) else 0
        if tight >= 2:                                       # twice in a row: a moment's peak isn't a shortage
            ended["why"] = "The PC needed its memory for something else, so its AI made room."
            break
        try:
            s = _http("GET", "/slots", timeout=2)
            x = s[0] if isinstance(s, list) and s else {}
            mark = (x.get("id_task"), x.get("n_past"), json.dumps(x.get("next_token"))[:200])
            if x.get("is_processing") or mark != seen:
                last, seen = now, mark
        except (OSError, ValueError, Stop, http.client.HTTPException):
            pass
        if now - last > plan.get("quiet", QUIET):
            break
    if ended["why"]:
        _note(ended["why"])
    if q.poll() is None:
        q.send_signal(signal.SIGCONT)
        q.terminate()
        try:
            q.wait(4)
        except subprocess.TimeoutExpired:
            q.kill()
            q.wait()
    sock().unlink(missing_ok=True)
    return code


def main(a: Sequence[str] = ()) -> Any:
    """stumf-os brain state | get | ask WORDS... | stop | remove | auto"""
    c = a[0] if a else "state"
    if c == "serve":
        return serve()
    if c == "get":
        said = [""]

        def tell(name: str, pc: float) -> None:
            t = f"{name}: {pc:.0f}%"
            if t != said[0]:
                said[0] = t
                print(t, end="\r" if sys.stdout.isatty() else "\n", flush=True)
        s = ready(tell)
        print(f"{s['name']} is ready: {s['tok_s']} words a second on this PC.")
        return 0
    if c == "ask":
        t = " ".join(a[1:]).strip() or sys.stdin.read().strip()
        if not t:
            raise Stop("What do you want to ask? stumf-os brain ask \"...\"")
        stream([{"role": "user", "content": t}], 1200, lambda x: print(x, end="", flush=True))
        print()
        return 0
    if c == "stop":
        stop()
        return 0
    if c == "remove":
        remove()
        print("The AI is off this PC.")
        return 0
    if c == "auto":
        print(auto())
        return 0
    return state()


if __name__ == "__main__":
    try:
        r = main(sys.argv[1:])
        print(json.dumps(r, indent=1)) if not isinstance(r, int) else None
        sys.exit(r if isinstance(r, int) else 0)
    except Stop as e:
        print(e, file=sys.stderr)
        sys.exit(1)
