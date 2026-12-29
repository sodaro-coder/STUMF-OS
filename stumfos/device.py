"""This PC in numbers, the one line it says about itself, and what it's for: `mode()`.

    read()          the hardware, no names of people, no serial numbers. Every path hangs under `root`, so the tests use made-up PCs
    tier(read())    weak, fine, strong or beast, and LINES has the line for each
    mode()          "home"   the owner's own STUMF lives on this PC
                    "admin"  the owner's PC: it shows his STUMF from his PC at home (home.py)
                    "guest"  somebody else's PC: a plain Linux that shares its power (plain.py, lend.py) and holds nothing of his
                    ""       nobody has said yet
    state(), keep() the PC's own small file: /var/lib/stumf-os/device.json, on a stick /run/stumf-os/device.json

`stumf-os device` shows it all, `stumf-os device guest` and `stumf-os device ask` change what the PC is for."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .common import INSTALL, RUN, VAR, Stop, note, read_json, run, write_json, write_text

LINES = {"beast": "Dear god I can BREATHE. THIS IS POWER.", "strong": "Now this is hardware. I like this feeling.",
         "weak": "I can barely breathe here.", "fine": "Managing system efficiently."}
GOOD_FOR = {"beast": "Room for the biggest jobs: long renders, heavy games and large AI models.", "strong": "Ready for games, video work and many things at once.",
            "fine": "Good for the web, films, office work and calls.", "weak": "Fine for the web, writing and music, one or two things at a time."}
MODES, OLD_NAME, OLD_HOST = ("", "admin", "guest"), "STUMF OS laptop", "stumf-os-laptop"
SEEN = "STUMF-OS-seen.txt"                                    # on the stick: a mark for each PC it has met, and one for each PC where sharing was stopped
LINK = "STUMF-OS-link.txt"                                    # on the stick: the link line, so every other guest PC started from it links itself (lend.py)
LAPTOPS = {"8", "9", "10", "11", "14", "30", "31", "32"}       # the numbers firmware uses for portable, laptop, notebook, hand-held, tablet and so on
NVIDIA = (                                                    # GB on the card, GB in a laptop. Where a name was sold with several sizes, the smaller one
    (r"RTX PRO 6000", 96, 24), (r"RTX 6000 Ada|RTX A6000|\bL40", 48, 48), (r"RTX 5000 Ada", 32, 16), (r"RTX A5000", 24, 16), (r"RTX A4000", 16, 8), (r"RTX A2000", 6, 4),
    (r"H100|H200", 80, 80), (r"A100", 40, 40), (r"TITAN RTX|\bL4\b|\bA10\b|P40\b", 24, 24), (r"Tesla (T4|V100|P100)|\bT4\b", 16, 16), (r"TITAN (V|X)", 12, 12),
    (r"RTX 5090", 32, 24), (r"RTX 5080", 16, 16), (r"RTX 5070 Ti", 16, 12), (r"RTX 5070", 12, 8), (r"RTX 50[56]0", 8, 8),
    (r"RTX 4090", 24, 16), (r"RTX 4080", 16, 12), (r"RTX 4070 Ti SUPER", 16, 16), (r"RTX 4070", 12, 8), (r"RTX 4060", 8, 8), (r"RTX 4050", 6, 6),
    (r"RTX 3090", 24, 16), (r"RTX 3080 Ti", 12, 16), (r"RTX 3080", 10, 8), (r"RTX 3070|RTX 3060 Ti", 8, 8), (r"RTX 3060", 12, 6), (r"RTX 3050", 6, 4),
    (r"RTX 2080 Ti|GTX 1080 Ti", 11, 11), (r"RTX 20[78]0|GTX 10[78]0", 8, 8), (r"RTX 2060|GTX 1660|GTX 980 Ti", 6, 6), (r"RTX 2050|GTX 16[35]0|GTX 1050 Ti|GTX 9[78]0", 4, 4), (r"GTX 1060", 3, 3), (r"GTX 1050|GT 1030|GTX 960", 2, 2))
ARC = ((r"B580", 12), (r"B570", 10), (r"A770M", 16), (r"A730M", 12), (r"A7[75]0|A580|A550M", 8), (r"A380", 6), (r"A3[1357]0M?", 4))
# AMD's processors with graphics inside, by the names their makers gave the chips and by what they're sold as
AMD_INSIDE = re.compile(r"\b(Raven|Picasso|Renoir|Lucienne|Cezanne|Barcelo|Rembrandt|Phoenix|Hawk Point|HawkPoint|Strix|Krackan|Raphael|Granite Ridge|Dragon Range|Mendocino|Van ?Gogh|Dali|Pollock|Carrizo|Bristol|Stoney|Kaveri|Kabini|Mullins|Beema|"
                        r"Trinity|Richland|Wrestler|Sumo\w*|Cyan Skillfish)\b|Radeon Graphics|Vega (Series|\d+) (Mobile|/)|\b(610M|680M|7[46]0M|780M|8[0-9]0M|8\d{3}S)\b", re.I)


# ---- the hardware ----------------------------------------------------------------------------------------------------------------------------------------
def _t(p: Path) -> str:
    try:
        return p.read_text(errors="replace").strip()
    except OSError:
        return ""


def _int(t: Any) -> int:
    try:
        return int(str(t).split()[0], 0)
    except (ValueError, IndexError):
        return 0


def _cpu(root: Path) -> Dict[str, Any]:
    info = _t(root / "proc/cpuinfo")
    one: Dict[str, List[str]] = {}
    for ln in info.splitlines():
        k, _, v = ln.partition(":")
        one.setdefault(k.strip(), []).append(v.strip())
    name = re.sub(r"\((R|TM|C)\)|\bCPU\b|\bProcessor\b|\b\w+-Core\b|\d+th Gen |with Radeon.*|@.*", " ", (one.get("model name") or [""])[0], flags=re.I)
    flags = set(((one.get("flags") or [""])[0]).split())
    cores: Dict[Tuple[str, str], float] = {}
    threads = 0
    for c in sorted((root / "sys/devices/system/cpu").glob("cpu[0-9]*")):
        core = _t(c / "topology/core_id")
        if not core or _t(c / "online") == "0":               # a processor that is switched off has no place in the PC right now
            continue
        threads += 1
        k = (_t(c / "topology/physical_package_id"), _t(c / "topology/cluster_id") + "/" + core if core == "-1" else core)
        cores[k] = max(cores.get(k, 0), _int(_t(c / "cpufreq/cpuinfo_max_freq")) / 1e6)
    if not threads:
        threads = len(one.get("processor") or []) or os.cpu_count() or 1
        same = set(zip(one.get("physical id") or [], one.get("core id") or []))
        cores = {k: 0.0 for k in same} or {(str(n), ""): 0.0 for n in range(threads)}
    told = [x for x in cores.values() if x]
    # a processor with fast and slow cores: what they make on average, because the sum is what counts. Virtual PCs and some old ones say nothing here
    ghz = sum(told) / len(told) if told else 0
    said = re.search(r"@\s*([\d.]+)\s*GHz", (one.get("model name") or [""])[0])
    if not ghz:
        ghz = max([float(said[1]) if said else 0, *(float(x) / 1000 for x in one.get("cpu MHz") or [] if re.fullmatch(r"[\d.]+", x))])
    return {"cpu": re.sub(r"\s+", " ", name).strip() or "Processor", "cores": max(1, len(cores)), "threads": max(1, threads), "ghz": round(ghz if .3 < ghz < 8 else 2.0, 2),
            "flags": [n for n, f in (("sse4_2", "sse4_2"), ("avx", "avx"), ("avx2", "avx2"), ("fma", "fma"), ("f16c", "f16c"), ("avx_vnni", "avx_vnni"), ("avx512", "avx512f")) if f in flags]}


def _pci_name(root: Path, vendor: int, device: int) -> str:
    """The name in the list every Linux has. Read once per chip, and only that maker's part of it."""
    b = b""
    for f in ("usr/share/hwdata/pci.ids", "usr/share/misc/pci.ids"):
        try:
            b = (root / f).read_bytes()
            break
        except OSError:
            continue
    a = b.find(b"\n%04x  " % vendor)
    if a < 0:
        return ""
    end = re.compile(rb"\n[0-9a-fA-F]").search(b, a + 1)                # the next maker
    m = re.compile(rb"\n\t%04x  ([^\n]+)" % device).search(b, a, end.start() if end else len(b))
    return m[1].decode("utf-8", "replace").strip() if m else ""


def _kernel(root: Path) -> str:
    """The kernel's own words, for the memory of a card whose driver writes it nowhere else (NVIDIA's with the free driver)."""
    if root != Path("/"):
        return _t(root / "var/log/dmesg")
    r = run("journalctl", "-b", "-k", "-q", "-o", "cat", "--no-pager", "-g", "VRAM|fb: [0-9]", timeout=15)
    return r.stdout or run("dmesg", timeout=10).stdout


def _gpus(root: Path) -> List[Dict[str, Any]]:
    at = {p.resolve(): p.name for p in (root / "sys/bus/pci/devices").glob("*") if _t(p / "class").startswith(("0x0300", "0x0302", "0x0380"))}
    for c in (root / "sys/class/drm").glob("card[0-9]*"):
        if re.fullmatch(r"card\d+", c.name) and _t(c / "device/vendor"):
            at.setdefault((c / "device").resolve(), (c / "device").resolve().name)
    out, log = [], None
    for d, bus in sorted(at.items(), key=lambda x: x[1]):
        v, i = _int(_t(d / "vendor")), _int(_t(d / "device"))
        maker = {0x1002: "AMD", 0x10de: "NVIDIA", 0x8086: "Intel"}.get(v, "")
        full = _pci_name(root, v, i)
        inside = re.findall(r"\[([^\]]+)\]", full)
        name = (inside[-1] if inside else full) or (f"{maker} graphics" if maker else "Simple graphics")
        driver = os.path.basename(os.path.realpath(d / "driver")) if (d / "driver").exists() else ""
        mb, shared = 0, False
        if maker in ("NVIDIA", "AMD") and not (maker == "AMD" and _t(d / "mem_info_vram_total")):
            log = _kernel(root) if log is None else log
            m = re.search(rf"{re.escape(bus)}: (?:DRM: |fb: |VRAM: )+(\d+) ?Mi?B?\b", log)
            mb = int(m[1]) if m else 0
        if maker == "AMD":
            mb = _int(_t(d / "mem_info_vram_total")) >> 20 or mb
            shared = bool(AMD_INSIDE.search(full)) or not re.search(r"\b(RX|Pro|WX|W\d|Instinct|VII|Fury|R[579]|HD)\b", full, re.I) and mb <= 4096
        elif maker == "NVIDIA":
            small = bool(re.search(r"Mobile|Max-Q|Laptop|\b\d{3,4}M\b", full))
            mb = mb or next(((b if small else a) << 10 for pat, a, b in NVIDIA if re.search(pat, full, re.I)), 0)
        elif maker == "Intel":
            mb = sum(_int(_t(x)) for x in d.glob("tile*/physical_vram_size_bytes")) >> 20
            arc = re.search(r"\bArc\b.*?\b(Pro )?([AB]\d{2,3}M?)\b", full)
            mb = mb or next((g << 10 for pat, g in ARC if arc and re.fullmatch(pat, arc[2])), 0)
            shared = not mb
        else:
            shared = True                                     # a virtual PC's screen, or the small chip on a server's board
        out.append({"name": re.sub(r"\s+", " ", name).split(" / ")[0], "maker": maker, "vram_mb": 0 if shared else mb, "driver": driver, "shared": shared})
    return sorted(out, key=lambda g: -g["vram_mb"])


def _power(root: Path) -> Tuple[bool, bool]:
    """-> (does it have a battery of its own, is it on mains power)"""
    bat, mains = [], []
    for p in (root / "sys/class/power_supply").glob("*"):
        kind = _t(p / "type")
        if kind == "Battery" and _t(p / "scope") != "Device" and p.name.upper().startswith(("BAT", "CMB", "AXP", "MACSMC")):
            bat.append(_t(p / "status"))
        elif kind in ("Mains", "USB") and _t(p / "online"):
            mains.append(_t(p / "online") != "0")
    return bool(bat), not bat or any(mains) or not mains and "Discharging" not in bat


def read(root: Any = "/") -> Dict[str, Any]:
    root = Path(root)
    mem = re.search(r"^MemTotal:\s*(\d+)", _t(root / "proc/meminfo"), re.M)
    bat, ac = _power(root)
    try:
        free = shutil.disk_usage(Path.home() if root == Path("/") else root).free >> 20
    except OSError:
        free = 0
    return {**_cpu(root), "ram_mb": int(mem[1]) >> 10 if mem else 0, "gpus": _gpus(root), "disk_free_mb": free,
            "laptop": bat or _t(root / "sys/class/dmi/id/chassis_type") in LAPTOPS, "ac": ac}


def points(d: Dict[str, Any]) -> float:
    f = d.get("flags") or []
    n = max(1, int(d.get("cores") or 1))
    return round((n + .3 * max(0, int(d.get("threads") or n) - n)) * float(d.get("ghz") or 2) * (1.6 if "avx2" in f or "avx512" in f else 1.2 if "avx" in f else 1), 1)


def video_mb(d: Dict[str, Any]) -> int:
    """The memory of the biggest graphics card. What a built-in chip borrows from the PC never counts."""
    return max((int(g.get("vram_mb") or 0) for g in d.get("gpus") or [] if not g.get("shared")), default=0)


def tier(d: Dict[str, Any]) -> str:
    """A PC never sees all of its memory (64 GB shows as 62 to 63, a card of 24 GB as 23.99), so the limits lie a little under the round numbers."""
    p, ram, card = points(d), int(d.get("ram_mb") or 0) / 1024, video_mb(d) / 1024
    if card >= 19.5 or ram >= 60 and p >= 130 or int(d.get("threads") or 0) >= 48:
        return "beast"
    if card >= 5.8 and ram >= 15 and p >= 30 or p >= 60 and ram >= 23:
        return "strong"
    return "weak" if ram < 3.2 or p < 5 else "fine"


def gb(mb: float) -> str:
    """Memory as it's sold: a PC that sees 15.4 GB has 16."""
    g = mb / 1024
    n = next((x for x in (1, 2, 3, 4, 6, 8, 10, 11, 12, 16, 18, 20, 24, 32, 36, 40, 48, 64, 80, 96, 128, 192, 256, 384, 512, 768, 1024) if x >= g - .05), 0)
    return f"{n} GB" if n and g > n * .84 else f"{g:.1f} GB"


def facts(d: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The hardware in plain words, one line each, in the order the first start reads it."""
    n, t = d["cores"], d["threads"]
    cards = [g for g in d["gpus"] if not g["shared"]]
    g = cards[0] if cards else d["gpus"][0] if d["gpus"] else None
    what = "none found" if not g else f"{g['name']}, " + (f"{gb(g['vram_mb'])} of its own" if g["vram_mb"] else "shares the PC's memory" if g["shared"] else "its memory isn't known")
    free = d["disk_free_mb"] / 1000
    return [("Processor", d["cpu"]), ("Cores", f"{n} core{'s' if n > 1 else ''}" + (f", {t} threads" if t > n else "") + f", {d['ghz']:.1f} GHz"), ("Memory", gb(d["ram_mb"])), ("Graphics", what + (f", and {len(cards) - 1} more" if len(cards) > 1 else "")),
            ("Free room", f"{free / 1000:.1f} TB" if free >= 1000 else f"{free:.0f} GB" if free >= 1 else "less than 1 GB"), ("Kind", ("Laptop, " + ("on its charger" if d["ac"] else "on its battery")) if d["laptop"] else "Desktop PC")]


def summary(d: Dict[str, Any]) -> str:
    n, c = d["cores"], video_mb(d)
    return f"{n} core{'s' if n > 1 else ''} at {d['ghz']:.1f} GHz, {gb(d['ram_mb'])} of memory" + (f" and a graphics card with {gb(c)}" if c else "") + "."


# ---- what this PC is for ---------------------------------------------------------------------------------------------------------------------------------
def _live() -> bool:
    from . import live
    return live.is_live()


def file() -> Path:
    return (RUN if _live() else VAR) / "device.json"


def argument(line: Optional[str] = None) -> str:
    """What the startup menu said: stumf.mode=guest or stumf.mode=admin."""
    m = re.search(r"(?:^|\s)stumf\.mode=(admin|guest)(?=\s|$)", _t(Path("/proc/cmdline")) if line is None else line)
    return m[1] if m else ""


def state() -> Dict[str, Any]:
    d = read_json(file(), {})
    d = d if isinstance(d, dict) else {}
    s = {k: str(d.get(k) or "") for k in ("mode", "said", "tier", "name", "id")}
    s["mode"] = s["mode"] if s["mode"] in MODES else ""
    s["mode"] = s["mode"] or argument()
    return s


def _owners_home() -> Path:
    if os.geteuid():
        return Path.home()
    from . import health
    o = health.owner()
    return Path(o.pw_dir) if o else Path.home()


def connected() -> bool:
    """Does this PC show the owner's STUMF from his PC at home right now?"""
    from . import home
    return home.may() and (home.folder(_owners_home()) / "on").exists()


def mode() -> str:
    from . import home
    s = state()["mode"]
    return "guest" if s == "guest" else "admin" if connected() else "home" if home.own_stumf() else s


def keep(**kw: Any) -> Dict[str, Any]:
    """Changes the PC's own file. It belongs to the system, so the desktop's programs go through the admin helper."""
    if os.geteuid() == 0 or os.access(file().parent, os.W_OK):
        r = job(0, kw)
    else:
        from .daemon import ask
        r = ask("device", timeout=30, **kw)
    if not r.get("ok"):
        raise Stop(str(r.get("error") or "This PC couldn't remember that."))
    return {k: str((r.get("state") or {}).get(k) or "") for k in ("mode", "said", "tier", "name", "id")}


def _write(kw: Dict[str, Any]) -> Dict[str, Any]:
    d = read_json(file(), {})
    d = d if isinstance(d, dict) else {}
    if "mode" in kw and kw["mode"] not in MODES:
        raise Stop("A PC is for its owner (admin) or for somebody else (guest).")
    for k, ok in (("mode", r"admin|guest|"), ("said", r"[\d :-]{0,20}"), ("tier", r"weak|fine|strong|beast|"), ("name", r"STUMF OS [\w ]{1,24}|")):
        if k in kw and re.fullmatch(ok, str(kw[k])):
            d[k] = str(kw[k])
    if not re.fullmatch(r"[0-9a-f]{8}", str(d.get("id") or "")):
        d["id"] = _number("id")[:8] if _live() else os.urandom(4).hex()
    if d.get("mode") == "guest" and not d.get("name"):          # what the STUMF that gets its power calls it (lend.py)
        d["name"] = f"STUMF OS {kind()} {d['id']}"
    write_json(file(), d)
    return state()


def number() -> str:
    """The eight signs that are this PC's own, made once."""
    return state()["id"] or keep()["id"]


def kind() -> str:
    root = Path("/")
    return "laptop" if _power(root)[0] or _t(root / "sys/class/dmi/id/chassis_type") in LAPTOPS else "PC"


def device_name() -> str:
    """What the owner's STUMF calls this PC. Each one has a name of its own, so a second one never throws the first out. The one laptop that was paired before
    there were several keeps the name it had: his STUMF knows it by that."""
    from . import home
    s = state()
    if s["name"]:
        return s["name"]
    k = home.kept()
    n = OLD_NAME if k.get("cookie") and not k.get("name") else f"STUMF OS {kind()} {number()}"
    try:
        keep(name=n)
    except Stop:
        pass                                              # it works out the same the next time
    return n


def host_name(n: str = "") -> str:
    """The same as a computer's name in his Tailscale."""
    return re.sub(r"[^a-z0-9]+", "-", (n or device_name()).lower()).strip("-")


# ---- a stick goes from PC to PC: once per PC there too ---------------------------------------------------------------------------------------------------
def _number(what: str, root: Path = Path("/")) -> str:
    """A number that is always the same for this PC and can't be turned back into anything about it."""
    dmi = root / "sys/class/dmi/id"
    b = [x for x in (_t(dmi / n) for n in ("product_uuid", "board_serial", "product_serial")) if x and not re.search(r"^(0|f|-| )+$|default|filled|serial|none|n/a", x, re.I)]
    if not b:                                             # the maker left it all empty: the numbers of its own network sockets
        b = sorted(_t(n / "address") for n in (root / "sys/class/net").glob("*") if (n / "device").exists())
    b += [_t(dmi / n) for n in ("sys_vendor", "product_name", "board_name")]
    return hashlib.sha256(("STUMF OS " + what + "|" + "|".join(b)).encode()).hexdigest()


_stick = threading.Lock()                             # the stick is opened for one thing at a time


def at_start() -> None:
    """Root, at the start from a stick (live.setup): what the startup menu said, this PC's number, whether this stick has met this PC before, and the link line it carries."""
    from . import live
    met: List[str] = []
    link = ""
    try:
        with live.stick_files() as d:
            met = _t(d / SEEN).split()
            link = _t(d / LINK)[:2000]
    except (OSError, Stop):
        pass
    said = _number("seen")[:32] in met
    d = {"mode": argument(), "said": "", "tier": "", "name": "", "id": _number("id")[:8]}
    write_json(file(), {**d, "said": time.strftime("%Y-%m-%d %H:%M") if said else "", "name": f"STUMF OS {kind()} {d['id']}" if d["mode"] == "guest" else ""})
    from . import lend
    word, them = lend.read_line(link)
    if word:
        write_json(RUN / "stick.json", {"link": lend.line(word, them), "stopped": _number("stopped")[:32] in met}, 0o600)
        if d["mode"] == "guest":
            offer(False)


def offer(running: bool) -> None:
    """Root: a guest PC with a link line on its stick links itself, unless whoever is at this PC stopped that before. At the start of the PC the line only lies
    ready (stumf-lend.path sees it and lend.prepare() takes it); later the service is told."""
    t = line()
    if t and running:
        from . import lend
        lend.tell(do="link", line=t, by_hand=False, timeout=40)
    elif t:
        write_text(RUN / "link", t + "\n", 0o600)


def line() -> str:
    """The stick's link line, for a guest PC where nobody stopped it."""
    s = read_json(RUN / "stick.json", {}) or {}
    return str(s.get("link") or "") if not s.get("stopped") and state()["mode"] == "guest" else ""


def _change(f: Path, L: List[str]) -> None:
    with open(f, "w", encoding="ascii", newline="") as o:
        o.write("".join(x + "\r\n" for x in L))
        o.flush()
        os.fsync(o.fileno())


def remember(what: str = "seen", on: bool = True) -> bool:
    """Root: this stick has said its line on this PC, or sharing was stopped here ("stopped"). One line on the stick that means nothing to anybody. -> False when
    the stick can't be written: then it says the line again, and stop() tells whoever pressed it."""
    from . import live
    me = _number(what)[:32]
    try:
        with _stick, live.stick_files(True) as d:
            f = d / SEEN
            L = [x for x in _t(f).split() if re.fullmatch(r"[0-9a-f]{32}", x)]
            if (me in L) != on:
                _change(f, [*L[-4000:], me] if on else [x for x in L if x != me])
        return True
    except (OSError, Stop):
        return False


def on_stick(d: Dict[str, Any]) -> str:
    """Root, on a PC started from a stick: what sharing has to remember there. {"stopped": True} it was stopped on this PC; {"stopped": False} somebody linked it
    again by hand, with {"link": line} when that line should be there for the next PCs; {"linked": True} it's linked, so the line gets the id of who came and
    opens the desk of the next PCs for that STUMF only. -> "" or what didn't work."""
    from . import lend, live
    s = read_json(RUN / "stick.json", {}) or {}
    bad = "The stick can't be written to"
    if "stopped" in d:
        s["stopped"] = d["stopped"] is True
        s["other"] = not s["stopped"] and not d.get("link")          # linked with a word the stick doesn't carry
        write_json(RUN / "stick.json", s, 0o600)
        if not remember("stopped", s["stopped"]):
            return bad + (", so sharing may begin again when this PC is started from it the next time." if s["stopped"] else ", so this PC has to be linked again at its next start.")
    word, them = lend.read_line(d.get("link") or "")
    if d.get("linked") is True:
        word, them = lend.read_line(s.get("link") or "")
        who = str((read_json(lend.VAR / "paired.json", {}) or {}).get("id") or "")
        if s.get("other") or not word or them or not re.fullmatch(r"[0-9a-f]{64}", who):
            return ""
        them = who
    if word:
        try:
            with _stick, live.stick_files(True) as at:
                _change(at / LINK, [lend.line(word, them)])
        except (OSError, Stop):
            return bad + ", so the next PC needs the word typed again."
        write_json(RUN / "stick.json", {**s, "link": lend.line(word, them)}, 0o600)
    return ""


def job(uid: int, d: Dict[str, Any]) -> Dict[str, Any]:
    """The admin helper's part (daemon.py)."""
    from . import home
    if d.get("mode") == "guest" and home.own_stumf():
        if not _live():
            return {"ok": False, "error": "This PC has a STUMF of its own, so it can't be somebody else's. Install STUMF OS again and pick \"Someone else's\"."}
        write_json(INSTALL, {**(read_json(INSTALL, {}) or {}), "v3": False, "v3_dir": ""})        # the program itself was taken off by guest()
    if any(k in d for k in ("stopped", "link", "linked")):
        why = on_stick(d) if _live() else ""
        return {"ok": not why, "error": why, "state": state()}
    was = state()["mode"]
    s = _write({k: d[k] for k in ("mode", "said", "tier", "name") if k in d})
    if "mode" in d:
        note("device", {"guest": "This PC is a plain Linux that shares its power.", "admin": "This PC shows its owner's STUMF.", "": "Nobody has said whose PC this is."}[s["mode"] if d["mode"] else ""], True)
        from . import lend
        if s["mode"] == "guest":
            offer(True)
        elif was == "guest" and lend.RUN.is_dir() or (lend.VAR / "paired.json").exists() or (lend.VAR / "link.json").exists():
            lend.tell(do="leave", timeout=60)             # it isn't somebody else's any more: the way in closes, the keys and the AI's file go
    if d.get("said") and _live():
        threading.Thread(target=remember, daemon=True).start()
    return {"ok": True, "state": s}


def guest(again: bool = True) -> None:
    """In the owner's session: from here on this is somebody else's PC. Everything of his STUMF that this PC holds goes first."""
    from . import home
    own = home.own_stumf()
    if own and not _live():
        raise Stop("This PC has a STUMF of its own, so it can't be somebody else's. Install STUMF OS again and pick \"Someone else's\".")
    if connected() or home.kept():
        home.off(show=False)
    me = Path.home()
    gone = [home.folder(), me / ".config/stumf-node", me / ".cache/stumf"]
    if own:                                               # the stick's own, from its zip: it lives in this PC's memory only
        home.sysd("stop", "stumf.service")
        gone += [me / "stumf", me / ".stumf", me / ".config/systemd/user/stumf.service", me / ".config/systemd/user/default.target.wants/stumf.service"]
    elif not (me / ".stumf/memory").exists():
        gone.append(me / ".stumf")
    for p in gone:
        p.unlink(missing_ok=True) if p.is_symlink() or p.is_file() else shutil.rmtree(p, ignore_errors=True)
    keep(mode="guest")
    if again:
        home.desktop()


def desktop() -> str:
    """For session/desktop, at each start of the desktop: "guest", or the folder of STUMF's own program. The owner's PC that isn't connected yet gets the
    window for that, once each time the session starts."""
    from . import v3
    s = state()
    if s["mode"] == "guest":
        return "guest"
    if s["mode"] == "admin" and not connected():
        f = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "stumf-asked-home"
        if not f.exists():
            from . import apps
            f.touch()
            a = apps.find("stumf-home")
            if a and a["id"] == "stumf-home":
                apps.start(a)
    return str(v3.path())


def main(a: List[str] = ()) -> int:
    do = a[0] if a else ""
    if do == "desktop":
        print(desktop())
    elif do == "mode":
        print(mode())
    elif do == "guest":
        guest()
        print("This PC is a plain Linux now. Nothing of STUMF is left on it.")
    elif do == "seen":                                    # the lab's machines, where nobody sits in front: no first start (lab/lib.sh)
        keep(said=time.strftime("%Y-%m-%d %H:%M"))
    elif do == "ask":
        keep(mode="", said="")
        print("The next start asks again whose PC this is.")
    else:
        d = read()
        print(json.dumps({**d, "points": points(d), "tier": tier(d), "mode": mode(), "state": state()}, indent=1) if do == "--json" else "\n".join([f"{k}: {v}" for k, v in facts(d)] + ["", LINES[tier(d)], f"Mode: {mode() or 'nobody has said yet'}"]))
    return 0
