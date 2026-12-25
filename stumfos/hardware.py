"""Does STUMF OS work on this PC's hardware? Looks at what is really there, warms the processor for a minute, and writes a report he can
read on Windows or paste. It holds no names of networks, no serial numbers and no addresses.

    stumf-os hardware          the whole check with sound and microphone, in a terminal (asks three questions)
    stumf-os hardware-auto     the part that needs nobody; runs by itself two minutes after the USB stick has started

Only a real PC proves hardware: in a virtual machine the report says so on its first line."""
from __future__ import annotations

import contextlib
import json
import math
import multiprocessing
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import bench, live, pcsound, smallai
from .common import RUN, memory, note, only_one, read_json, run, temperature, write_json, write_text

OUT = RUN / "hardware.json"
ANSWERS = Path("/run/stumf-os-hardware/answers.json")      # what the owner said, written by his session, read by the saving step
NAME = "STUMF-OS-REPORT.txt"
WORDS = {"ok": "OK     ", "bad": "PROBLEM", "look": "LOOK   ", "none": "NOT HERE"}
ASKED = {"sound": "Sound from the speakers", "mic": "Microphone", "screen": "Screen, keyboard and touchpad"}
Row = Tuple[str, str, str]


def scrub(t: str) -> str:
    """Kernel messages without network addresses, serial numbers or long identifiers."""
    t = re.sub(r"\b[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}\b", "(address)", t)
    t = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "(address)", t)
    t = re.sub(r"(?i)\b(serial|ssid|uuid)\S*\s*[:=]?\s*\S+", r"\1 (left out)", t)
    return re.sub(r"\b(?=\w*\d)\w{17,}\b", "(left out)", t)[:220]


def _read(p: Any) -> str:
    try:
        return Path(p).read_text(errors="replace").strip()
    except OSError:
        return ""


def computer() -> Row:
    cpu = re.search(r"^model name\s*:\s*(.+)$", _read("/proc/cpuinfo"), re.M)
    maker = " ".join(x for x in (_read("/sys/class/dmi/id/sys_vendor"), _read("/sys/class/dmi/id/product_name")) if x)
    mb = memory()["total"]
    return "Computer", "ok" if mb >= 3300 else "look", f"{maker or 'unknown'}, {cpu.group(1).strip() if cpu else 'processor unknown'}, {os.cpu_count()} threads, {mb / 1024:.1f} GB memory"


def firmware() -> Row:
    if not Path("/sys/firmware/efi").is_dir():
        return "How it started", "bad", "in the old BIOS way; STUMF OS needs UEFI"
    f = next(iter(Path("/sys/firmware/efi/efivars").glob("SecureBoot-*")), None)
    try:
        on = bool(f and f.read_bytes()[-1] == 1)
    except OSError:
        on = False
    return "How it started", "ok", "UEFI, Secure Boot " + ("on" if on else "off")


def start_time() -> Row:
    s = bench.startup()
    t = s.get("to_login")
    return ("Start time", "look", "the start isn't finished yet") if t is None else ("Start time", "ok" if t < 90 else "look", f"{t:.0f} seconds for the system, {s.get('kernel', 0) + s.get('initrd', 0):.0f} before it (a stick is slower than a drive)")


def graphics() -> Row:
    cards = [(c.name, os.path.basename(os.path.realpath(c / "device/driver"))) for c in sorted(Path("/sys/class/drm").glob("card[0-9]")) if (c / "device/driver").exists()]
    on = [f"{c.parent.name.split('-', 1)[1]} {(_read(c.parent / 'modes').splitlines() or ['?'])[0]}" for c in sorted(Path("/sys/class/drm").glob("card*-*/status")) if _read(c) == "connected"]
    fast = any(Path("/dev/dri").glob("renderD*"))
    what = ", ".join(d for _, d in cards) or "no driver"
    return "Graphics", "ok" if fast and on else "look", f"{what}, {'with' if fast else 'without'} help from the graphics chip; screens: {', '.join(on) or 'none seen'}"


def wifi() -> Row:
    w = [d.parent.name for d in Path("/sys/class/net").glob("*/wireless")]
    if not w:
        return "Wi-Fi", "none", "no Wi-Fi adapter found (or it has no driver)"
    r = run("nmcli", "-t", "-f", "BSSID", "device", "wifi", "list", "--rescan", "yes", timeout=40)
    n = len([x for x in r.stdout.splitlines() if x.strip()])
    d = os.path.basename(os.path.realpath(f"/sys/class/net/{w[0]}/device/driver"))
    return "Wi-Fi", "ok" if n else "bad", f"{d}, sees {n} networks" + ("" if n else " (is Wi-Fi switched off with a key or in the firmware?)")


def wired() -> Row:
    L = [d for d in Path("/sys/class/net").iterdir() if (d / "device").exists() and not (d / "wireless").exists()]
    if not L:
        return "Network cable", "none", "no socket for one"
    up = [d for d in L if _read(d / "carrier") == "1"]
    return "Network cable", "ok", ("in use, " + (_read(up[0] / "speed") or "?") + " Mbit") if up else "the socket works; no cable is in it"


def internet() -> Row:
    r = run("curl", "-fsS", "-m", "15", "-o", "/dev/null", "-w", "%{time_total}", "https://fedoraproject.org", timeout=20)
    return ("Internet", "ok", f"reachable ({float(r.stdout or 0):.1f} s)") if r.returncode == 0 else ("Internet", "look", "not reachable; connect to Wi-Fi first, then run the check again")


def tailscale() -> Row:
    ok = run("systemctl", "is-active", "tailscaled").returncode == 0
    more = " The stick isn't signed in on purpose: your phone's address belongs to the installed STUMF." if live.is_live() else ""
    return "Tailscale", "ok" if ok else "bad", ("its service runs." if ok else "its service doesn't run.") + more


def bluetooth() -> Row:
    return ("Bluetooth", "ok", "adapter found") if any(Path("/sys/class/bluetooth").glob("hci*")) else ("Bluetooth", "none", "no adapter found")


def screens_with_sound() -> List[str]:
    """The displays that say they take sound over HDMI, by the name they give. Many monitors have no speakers and still say so."""
    out = []
    for f in sorted(Path("/proc/asound").glob("card*/eld*")):
        d = dict(re.findall(r"^(\w+)\s+(.+?)\s*$", _read(f), re.M))
        if d.get("eld_valid") == "1" and d.get("sad_count", "0") != "0":
            out.append(d.get("monitor_name") or "a display")
    return out


def sound() -> Row:
    pcm, cards = _read("/proc/asound/pcm"), _read("/proc/asound/cards")
    out, mic, tv = "playback" in pcm, "capture" in pcm, screens_with_sound()
    analog = any("playback" in ln and not re.search(r"hdmi|displayport", ln, re.I) for ln in pcm.splitlines())
    ways = [f"HDMI to {', '.join(tv)}" if tv else "", "headphones or speakers with a cable" if analog else "", "USB" if "USB-Audio" in cards else ""]
    return "Sound", "ok" if out else "bad", (f"can go to: {'; '.join(w for w in ways if w) or 'HDMI, but no display takes sound now'}" if out else "no way out found") + ("; there is a socket for a microphone" if mic else "; no socket for a microphone")


def camera() -> Row:
    n = [_read(p / "name").split(":")[0] for p in sorted(Path("/sys/class/video4linux").glob("video*")) if _read(p / "index") == "0"]
    return ("Camera", "ok", ", ".join(n)) if n else ("Camera", "none", "none found")


def drives() -> List[Row]:
    out: List[Row] = []
    for d in live.drives():
        if d.get("type") != "disk" or re.match(r"/dev/(zram|loop|sr|ram)", d["path"]):
            continue
        what = f"{(d.get('model') or 'drive').strip()}, {int(d.get('size') or 0) / 1e9:.0f} GB"
        if d["path"] == live.stick_drive():
            t0 = time.time()
            r = run("dd", f"if={d['path']}", "of=/dev/null", "bs=4M", "count=50", "iflag=direct", timeout=120)
            out.append(("USB stick", "ok" if not r.returncode else "bad", f"{what}, reads {200 / max(.01, time.time() - t0):.0f} MB/s"))
            continue
        try:
            j = json.loads(run("smartctl", "-j", "-H", "-A", d["path"], timeout=60).stdout)
        except ValueError:
            j = {}
        good = (j.get("smart_status") or {}).get("passed")
        bad = {x["name"]: x["raw"]["value"] for x in (j.get("ata_smart_attributes") or {}).get("table", []) if x.get("id") in (5, 197, 198) and x["raw"]["value"]}
        lock = "read-only while the stick runs" if d.get("ro") else "NOT locked" if live.is_live() else ""
        words = ["the drive says it's healthy" if good else "the drive says it's FAILING" if good is False else "the drive doesn't say how it is"]
        words += [f"{v} {k.replace('_', ' ').lower()}" for k, v in bad.items()] + ([lock] if lock else [])
        out.append(("PC's own drive", "bad" if good is False or lock == "NOT locked" else "look" if bad or good is None else "ok", f"{what}: " + ", ".join(words)))
    return out


def battery() -> Optional[Row]:
    b = next((p for p in Path("/sys/class/power_supply").glob("BAT*")), None)
    if not b:
        return None
    f = _read(b / "energy_full") or _read(b / "charge_full")
    new = _read(b / "energy_full_design") or _read(b / "charge_full_design")
    left = f", holds {100 * int(f) // int(new)}% of what it held new" if f.isdigit() and new.isdigit() and int(new) else ""
    return "Battery", "ok", f"{_read(b / 'capacity')}%{left}"


def _spin(until: float) -> None:
    x = 1.0
    while time.time() < until:
        for _ in range(20000):
            x = math.sqrt(x + 1.7)


def heat(seconds: int = 60) -> Row:
    before, cut0 = temperature(), bench.throttled()
    if before is None:
        return "Heat", "none", "this PC shows no temperature"
    until = time.time() + seconds
    ctx = multiprocessing.get_context("fork")                 # Python 3.14's own way starts a helper that isn't allowed to run here
    ps = [ctx.Process(target=_spin, args=(until,), daemon=True) for _ in range(os.cpu_count() or 1)]
    for p in ps:
        p.start()
    top, stopped = before, False
    while time.time() < until:
        time.sleep(2)
        top = max(top, temperature() or 0)
        if top >= 95:                       # hot enough to know
            stopped = True
            break
    for p in ps:
        p.terminate()
    cut = (bench.throttled() or 0) - (cut0 or 0)
    return "Heat", "bad" if stopped else "look" if top >= 88 or cut > 0 else "ok", f"{before:.0f}° at rest, {top:.0f}° after {'less than ' if stopped else ''}{seconds} s of full work" + (f", slowed itself down {cut} times" if cut > 0 else "")


def answer_times() -> Optional[Row]:
    """How long STUMF's last answers took on this PC, from the numbers he keeps himself (no words of any answer are in that file)."""
    for f in sorted(Path("/home").glob("*/.stumf/memory/answer_times.json")):
        if f.is_symlink() or f.stat().st_size > 1 << 20:
            continue
        rows = [r for r in (read_json(f, []) or []) if isinstance(r, dict) and isinstance(r.get("done_ms"), int)][-20:]
        first = sorted(min(x for x in (r.get("words_ms"), r.get("told_ms"), r["done_ms"]) if isinstance(x, int)) for r in rows)
        voice = sorted(r["voice_ms"] for r in rows if isinstance(r.get("voice_ms"), int))
        if first:
            late = sum(1 for x in first if x > 5000)
            return "STUMF's answers", "look" if late * 20 > len(first) or (voice and voice[len(voice) // 2] > 5000) else "ok", \
                f"the last {len(first)}: first words after {first[len(first) // 2] / 1000:.1f} s, slowest {first[-1] / 1000:.1f} s" + (f", first sound after {voice[len(voice) // 2] / 1000:.1f} s" if voice else "")
    return None


def small_ai() -> Optional[Row]:
    """Speed, memory and heat of the small AI, only when its file is on the stick or already on this PC."""
    name, homes = smallai.MODEL["file"], list(Path("/home").glob("*/.cache/stumf-small-ai"))
    with live.stick_files() if live.is_live() else contextlib.nullcontext(Path("/nowhere")) as st:
        f = next((d / name for d in [st, *homes] if name and (d / name).is_file()), None)
        if not f:
            return None
        if memory()["available"] < smallai.MODEL["needs_mb"] + 900:
            return "Small AI", "look", "not tried: too little memory is free"
        try:
            m = smallai.measure(smallai.Runner(f, user=False, folder="/run"), temperature)
        except (RuntimeError, OSError) as e:
            return "Small AI", "look", f"couldn't run here: {e}"
    t = f", {m['temp_before']:.0f}° before and {m['temp_after']:.0f}° after" if m["temp_before"] and m["temp_after"] else ""
    return ("Small AI", "ok" if m["right"] == m["of"] else "look", f"{smallai.MODEL['name']}: writes {m['write_per_s']:.1f} and reads {m['read_per_s']:.0f} tokens a second, "
            f"{m['seconds']:.0f} s a job, {m['right']} of {m['of']} right, {m['peak_mb']} MB at most{t}")


def stick() -> Optional[Row]:
    if not live.is_live():
        return None
    w = live.whole()
    if w:
        from .health import notify
        notify("This copy of STUMF OS is damaged. Download STUMF-OS.iso again and copy it to the stick.")
    return "The system on the stick", "bad" if w else "ok", (w or "every file is whole") + (", started through Ventoy" if live.by_ventoy() else "")


# What nearly every PC's firmware makes the kernel say and that costs nothing: gaps in the maker's own tables, and features of server processors.
HARMLESS = re.compile(r"virt/tdx|\bTDX\b|ACPI (BIOS )?(Error|Warning|Exception)|AE_(NOT_FOUND|ALREADY_EXISTS|AML)|No Local Variables|Initialized Arguments|\bx86/cpu: (VMX|SGX)|SGX disabled|Bluetooth: hci\d+: (Malformed|No support|unexpected)|"
                      r"integrity: Problem loading X\.509|usb: port power management may be unreliable|hdaudio.*unable to bind the codec|\[Firmware Bug\]|RAPL|spi-nor|i801_smbus|intel_pmc|platform regulatory\.0|proc_thermal", re.I)


def _kernel(*a: str) -> List[str]:
    """The kernel's own lines, without systemd's, which stand in the same log."""
    L = run("journalctl", "-b", "_TRANSPORT=kernel", *a, "--no-pager", "-o", "cat").stdout.splitlines()
    return [x for x in dict.fromkeys(L) if x.strip() and not re.match(r"systemd(\[|-)", x)]


def kernel_words() -> List[Row]:
    missing = {}
    for x in _kernel():
        m = re.search(r"(?:Direct )?firmware load for (\S+) failed|failed to load (?:firmware )?(\S+?)[ :].*(?:-2|not found)|firmware:? (\S+) not found", x, re.I)
        if m:
            missing[next(g for g in m.groups() if g)] = 1
    # one part asks for several versions of its file and is happy with the first it gets: only a part that also complains is missing one
    err = list({re.sub(r"\b(0x)?[0-9a-f]*\d[0-9a-f]*\b", "", x): scrub(x) for x in _kernel("-p", "err") if not HARMLESS.search(x)}.values())      # the same one with other numbers counts once
    fw = [scrub(f) for f in missing if any(re.search(r"firmware|ucode", e, re.I) for e in err)]
    return [("Drivers", "look" if fw else "ok", f"these files are missing: {', '.join(fw[:4])}" if fw else "nothing is missing"),
            ("The kernel's own notes", "look" if err else "ok", f"{len(err)} complaint{'s' if len(err) > 1 else ''}: " + " | ".join(err[:4]) if err else "no complaints that matter")]


NAMES = {"computer": "Computer", "firmware": "How it started", "stick": "The system on the stick", "start_time": "Start time", "graphics": "Graphics", "wifi": "Wi-Fi", "wired": "Network cable", "internet": "Internet", "tailscale": "Tailscale",
         "bluetooth": "Bluetooth", "sound": "Sound", "camera": "Camera", "drives": "Drives", "battery": "Battery", "answer_times": "STUMF's answers", "small_ai": "Small AI", "kernel_words": "Drivers"}


def auto(load: int = 60) -> Dict[str, Any]:
    rows: List[Row] = []
    one: List[Any] = [computer, firmware, stick, start_time, graphics, wifi, wired, internet, tailscale, bluetooth, sound, camera, drives, battery, answer_times, small_ai, ("Heat", lambda: heat(load)), kernel_words]
    for f in one:
        name, f = f if isinstance(f, tuple) else (NAMES.get(getattr(f, "__name__", ""), "One part"), f)
        try:
            r = f()
        except Exception as e:                                  # one odd PC part never costs the rest of the report
            r = (name, "look", f"couldn't be checked ({type(e).__name__})")
        rows += r if isinstance(r, list) else [r] if r else []
    virt = run("systemd-detect-virt").stdout.strip()
    m = memory()
    return {"t": int(time.time()), "virtual": virt if virt not in ("", "none") else "", "rows": rows, "memory": f"{m['used']} MB in use of {m['total']}",
            "version": (read_json("/usr/lib/stumf-os/deployment.json", {}) or {}).get("version", "")}


def answers() -> List[Row]:
    """What the owner said. His session wrote it, so only the known questions and one short word each count."""
    a = read_json(ANSWERS, {})
    a = a if isinstance(a, dict) else {}
    words = {"yes": ("ok", "works"), "no": ("bad", "nothing was heard from any of them"), "quiet": ("bad", "heard only silence"), "none": ("none", "nothing to try"), "skip": ("look", "not tried")}

    def on(k: str) -> str:
        n = a.get(k + "_on")
        return ": " + scrub(re.sub(r"[^\w ()/.,&+-]", "", n))[:60] if isinstance(n, str) and n and a[k] in ("yes", "quiet") else ""
    return [(name, words[a[k]][0], words[a[k]][1] + on(k)) if isinstance(a.get(k), str) and a[k] in words else (name, "look", "not tried yet: open \"Check this PC\"") for k, name in ASKED.items()]


def text(d: Dict[str, Any]) -> str:
    rows = [tuple(x) for x in d["rows"]] + answers()
    n = sum(1 for x in rows if x[1] == "bad")
    head = ["STUMF OS HARDWARE REPORT", time.strftime("%Y-%m-%d %H:%M", time.localtime(d["t"])) + f", version {d['version'] or '?'}"]
    if d["virtual"]:
        head.append(f"This is a virtual machine ({d['virtual']}). It proves nothing about a real PC.")
    head.append("No problems found." if not n else f"{n} problem{'s' if n > 1 else ''} found.")
    return "\r\n".join([*head, "", *(f"{WORDS[s]}  {a}: {t}" for a, s, t in rows), "", f"Memory: {d['memory']}", ""])


def main(a: Optional[List[str]] = None) -> int:
    """Root: the part that needs nobody, then the report. With --answers only when it hasn't been measured since this start."""
    with only_one("hardware"):
        if "--answers" not in (a or []) or not OUT.exists():
            write_json(OUT, auto(10 if "--short" in (a or []) else 60))
        d = read_json(OUT)
        now = answer_times()                                    # he may have talked with STUMF since the measuring
        d["rows"] = [x for x in d["rows"] if x[0] != "STUMF's answers"] + ([now] if now else [])
        t = text(d)
        write_text(RUN / NAME, t)
        if live.is_live():
            note("hardware", "The hardware report is on the USB stick." if live.write_to_stick(NAME, t) else "The hardware report couldn't be written to the stick.", True, NAME)
    print(t.replace("\r", ""))
    return 0


# ---- in his session ---------------------------------------------------------------------------------------------------------------
def _yes(question: str) -> str:
    try:
        x = input(question + " (y or n, Enter to skip) ").strip().lower()
    except EOFError:
        x = ""
    return "yes" if x.startswith("y") else "no" if x.startswith("n") else "skip"


def _sh(*cmd: str, timeout: float = 15) -> str:
    r = run(*cmd, timeout=timeout)
    if r.returncode:
        raise pcsound.Gone((r.stderr or r.stdout).strip()[-200:] or f"{cmd[0]} failed.")
    return r.stdout


def ask_sound(got: Dict[str, str]) -> None:
    """Two notes on every way out, one after the other, until he hears them. That one stays in use."""
    ways = pcsound.sockets(_sh, "speaker")
    if not ways:
        got["sound"] = "none"
        print("This PC has no way out for sound.")
        return
    print(f"Sound can come out in {len(ways)} place{'s' if len(ways) > 1 else ''}. Turn your speakers or TV up. Two notes play on each.\n")
    got["sound"] = "skip"
    for w in ways:
        print("  " + w["name"] + (" (nothing seems to be plugged in there)" if w["there"] is False else ""))
        try:
            pcsound.test(_sh, "speaker", w["id"])
        except (pcsound.Gone, ValueError, KeyError) as e:
            print(f"    It can't be used now: {e}")
            continue
        x = _yes("    Did you hear them?")
        if x == "yes":
            got.update(sound="yes", sound_on=w["name"])
            print(f"    Good. Sound now comes out there: {w['name']}.")
            return
        got["sound"] = x if x == "no" else got["sound"]
    if got["sound"] == "no":
        print("\nNothing was heard anywhere. Check that the speakers or the TV are on and turned up, then open this again.")


def ask_mic(got: Dict[str, str]) -> None:
    ways = [w for w in pcsound.sockets(_sh, "mic") if w["there"] is not False]
    if not ways:
        got["mic"] = "none"
        print("\nNo microphone is plugged in.")
        return
    for w in ways:
        input(f"\nThe microphone: {w['name']}. Press Enter, then talk for four seconds. ")
        try:
            heard = pcsound.test(_sh, "mic", w["id"]).get("heard")
        except (pcsound.Gone, ValueError, KeyError) as e:
            print(f"It can't be used now: {e}")
            continue
        got.update(mic="yes" if heard else "quiet", mic_on=w["name"])
        print("It heard you." if heard else "It heard only silence. That's normal when no microphone is plugged in there.")
        if heard:
            return


def ask() -> int:
    got: Dict[str, str] = {}
    print("Checking this PC. Nothing on it is changed.\n")
    for f in (ask_sound, ask_mic):
        try:
            f(got)
        except (pcsound.Gone, ValueError, KeyError, OSError) as e:
            print(f"The sound service didn't answer: {e}")
    got["screen"] = _yes("\nIs the picture sharp, and do the keyboard and the mouse or touchpad work?")
    write_json(ANSWERS, got)
    f, end = RUN / NAME, time.time() + 240
    print("\nMeasuring the rest. This takes up to three minutes.")
    while time.time() < end and not (f.exists() and f.stat().st_mtime >= ANSWERS.stat().st_mtime - 1):
        time.sleep(1)
    print("\n" + (f.read_text().replace("\r", "") if f.exists() else "The report isn't ready yet. Open this again in a minute."))
    if live.is_live():
        print(f"It's saved on the USB stick as {NAME}.")
    input("Press Enter to close. ")
    return 0


if __name__ == "__main__":
    sys.exit(ask())
