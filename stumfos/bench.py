"""Measurements of this PC, kept so one version can be compared with the next. Real numbers or none: what can't be measured here (a sensor
that isn't there, no browser, no network) is left out and named, never guessed.

    stumf-os bench          quick set (about a minute, light)
    stumf-os bench --full   adds the browser and the network"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import boot, health
from .common import VAR, memory, note, run, temperature, write_json

FILE = VAR / "bench.jsonl"


def startup() -> Dict[str, Any]:
    r = run("systemd-analyze", "time")
    t = r.stdout
    out: Dict[str, Any] = {}

    def sec(x: str) -> float:
        return sum(float(n) * {"min": 60, "s": 1, "ms": .001}[u] for n, u in re.findall(r"([\d.]+)(min|ms|s)", x))
    for k, name in (("firmware", "firmware"), ("loader", "menu"), ("kernel", "kernel"), ("initrd", "initrd"), ("userspace", "system")):
        m = re.search(r"((?:[\d.]+(?:min|ms|s) ?)+)\(" + k + r"\)", t)
        if m:
            out[name] = round(sec(m.group(1)), 2)
    m = re.search(r"graphical.target reached after ((?:[\d.]+(?:min|ms|s) ?)+)", t)
    if m:
        out["to_login"] = round(sec(m.group(1)), 2)
    b = run("systemd-analyze", "blame", "--no-pager")
    out["slowest"] = [ln.strip() for ln in b.stdout.splitlines()[:6]]
    return out


def cpu_times() -> List[int]:
    return [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]


def idle_cpu(seconds: float = 20) -> float:
    a = cpu_times()
    time.sleep(seconds)
    b = [y - x for x, y in zip(a, cpu_times())]
    return round(100 * (1 - (b[3] + b[4]) / max(1, sum(b))), 2)


def processes() -> Dict[str, Dict[str, float]]:
    """Memory (counted fairly: shared parts divided) and processor time per part of the system."""
    names = {"STUMF V3": r"stumf\.py|launcher\.py", "desktop": r"-m native|stumfos\.basic", "window manager": r"(^|/)labwc", "admin helper": r"stumf-os daemon", "browser": r"chrom(e|ium)",
             "sound": r"pipewire|wireplumber", "network": r"NetworkManager|tailscaled|wpa_supplicant"}
    out: Dict[str, Dict[str, float]] = {}
    tick = os.sysconf("SC_CLK_TCK")
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            k = next((n for n, rx in names.items() if re.search(rx, cmd)), None)
            if not k:
                continue
            pss = sum(int(x) for x in re.findall(r"^Pss:\s+(\d+)", (d / "smaps_rollup").read_text(), re.M)) / 1024
            f = (d / "stat").read_text().rsplit(")", 1)[1].split()
            e = out.setdefault(k, {"mb": 0.0, "cpu_s": 0.0})
            e["mb"] += pss
            e["cpu_s"] += (int(f[11]) + int(f[12])) / tick
        except (OSError, ValueError, IndexError):
            continue
    return {k: {"mb": round(v["mb"], 1), "cpu_s": round(v["cpu_s"], 1)} for k, v in out.items()}


def browser() -> Dict[str, Any]:
    """The installed browser opens a local page with its own remote port: start time, and how long a heavy page takes."""
    b = next((x for x in ("google-chrome-stable", "chromium-browser", "chromium") if shutil.which(x)), "")
    if not b:
        return {"skipped": "no Chrome or Chromium here"}
    page = ("<title>x</title><script>const t=performance.now();let d=document.createElement('div');document.documentElement.append(d);"
            "for(let i=0;i<6000;i++){let e=document.createElement('p');e.textContent='row '+i;d.append(e)}d.offsetHeight;let s=0;for(let i=0;i<2e7;i++)s+=i%7;"
            "document.title='done '+Math.round(performance.now()-t)</script>")
    with tempfile.TemporaryDirectory(prefix="stumf-bench-") as t:
        Path(t, "p.html").write_text(page)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        t0 = time.time()
        import subprocess
        p = subprocess.Popen([b, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={t}/d", "--no-first-run", f"file://{t}/p.html"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        up: Optional[float] = None
        try:
            while time.time() - t0 < 60:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2) as r:
                        L = json.loads(r.read())
                    up = up or time.time() - t0
                    m = re.match(r"done (\d+)", next((x["title"] for x in L if x.get("type") == "page"), ""))
                    if m:
                        return {"browser": b, "start_s": round(up, 2), "heavy_page_ms": int(m.group(1))}
                except OSError:
                    pass
                time.sleep(.1)
        finally:
            p.terminate()
            p.wait(10)
    return {"browser": b, "skipped": "it didn't finish the page in a minute"}


def network() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    r = run("ping", "-c", "5", "-i", "0.3", "-q", "1.1.1.1", timeout=20)
    m = re.search(r"= [\d.]+/([\d.]+)/", r.stdout)
    if m:
        out["ping_ms"] = float(m.group(1))
    t0 = time.time()
    r = run("curl", "-s", "-o", "/dev/null", "-w", "%{size_download} %{time_total}", "--max-time", "20", "https://speed.cloudflare.com/__down?bytes=20000000", timeout=25)
    p = r.stdout.split()
    if len(p) == 2 and float(p[0]) > 1e6:
        out["down_mbit"] = round(float(p[0]) * 8 / 1e6 / float(p[1]), 1)
    out["took_s"] = round(time.time() - t0, 1)
    return out


def throttled() -> Optional[int]:
    n = [int(f.read_text()) for f in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/thermal_throttle/core_throttle_count")]
    return sum(n) if n else None


def go(full: bool = False) -> Dict[str, Any]:
    kvm = run("systemd-detect-virt").stdout.strip()
    d: Dict[str, Any] = {"t": int(time.time()), "version": boot.running(), "machine": "virtual: " + kvm if kvm not in ("none", "") else "real", "startup": startup(), "uptime_s": int(float(Path("/proc/uptime").read_text().split()[0])),
                         "memory_mb": memory(), "idle_cpu_pct": idle_cpu(), "parts": processes(), "temp": temperature(), "throttled": throttled()}
    s = health.stumf_says("/api/health")
    if s:
        d["stumf_uptime_s"] = s.get("uptime")
    if full:
        d["browser"], d["network"] = browser(), network()
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(d) + "\n")
    note("bench", f"Measured: {d['memory_mb']['used']} MB in use, {d['idle_cpu_pct']}% processor at rest" + (f", {d['temp']:.0f}°" if d["temp"] else "") + ".", True)
    write_json(VAR / "bench-last.json", d)
    return d
