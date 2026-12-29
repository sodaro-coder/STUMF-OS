"""Puts STUMF Power together from this repository and its two built programs.
    python3 windows/build.py OUT --pipe stumf-pipe.exe --start stumf-power.exe [--pins FILE] [--at URL]
OUT gets stumf-power-VERSION.zip and power.json, the list with every part's address, size and sum. --at: where the zip will be (a release, or a test's own server)."""
import argparse
import hashlib
import json
import re
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SHARED = ("lend_core.py", "brain.py", "brain_marks.py", "smallai.py", "device.py")


def version():
    return re.search(r'^VERSION = "([\d.]+)"$', (HERE / "power/main.py").read_text(), re.M)[1]


def files(python="3.13.17"):
    """{name in the app's folder: bytes} of everything that's text."""
    F = {"start.py": HERE / "start.py", "icon.ico": HERE / "icon.ico", "power.ps1": ROOT / "tools/power.ps1",
         **{f"power/{f.name}": f for f in (HERE / "power").glob("*.py")}, **{f"stumfos/{f.name}": f for f in (HERE / "stumfos").glob("*.py")}, **{f"stumfos/{n}": ROOT / "stumfos" / n for n in SHARED}}
    v = "".join(python.split(".")[:2])
    return {**{k: f.read_bytes() for k, f in sorted(F.items()) if f.is_file()}, "python.txt": f"python-{python}\\python{v}.dll\n".encode()}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--pipe", type=Path, required=True)
    a.add_argument("--start", type=Path, required=True)
    a.add_argument("--pins", type=Path, default=HERE / "pins.json")
    a.add_argument("--at", default="")
    a.add_argument("--licences", type=Path, help="what windows/licences.py wrote about the parts of stumf-pipe")
    a.add_argument("--runtime", type=Path, help="a folder with Microsoft's C++ runtime, which llama.cpp's program needs and not every PC has")
    a.add_argument("--version", default="", help="only for the test of an update")
    a.add_argument("--brain", type=Path, help="only for a test: this instead of brain.py")
    a.add_argument("--marks", type=Path, help="only for a test: this instead of brain_marks.py")
    a = a.parse_args()
    v, pins = a.version or version(), json.loads(a.pins.read_text())
    if not all(p["sha256"] and p["bytes"] and p["version"] for p in pins.values()):
        sys.exit("windows/pins.json isn't filled in yet: python3 windows/pins.py finds the numbers (docs/WINDOWS_POWER.md, for whoever builds it)")
    a.out.mkdir(parents=True, exist_ok=True)
    z = a.out / f"stumf-power-{v}.zip"
    F = {**files(pins["python"]["version"]), "STUMF Power.exe": a.start.read_bytes(), "stumf-pipe.exe": a.pipe.read_bytes()}
    if a.version:
        F["power/main.py"] = re.sub(rb'(?m)^VERSION = "[\d.]+"$', f'VERSION = "{v}"'.encode(), F["power/main.py"])
    for name, f in (("stumfos/brain.py", a.brain), ("stumfos/brain_marks.py", a.marks), ("LICENSES.pipe.gz", a.licences)):
        if f:
            F[name] = f.read_bytes()
    for f in sorted(a.runtime.glob("*.dll")) if a.runtime else ():
        F[f"runtime/{f.name}"] = f.read_bytes()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as o:
        for name, b in F.items():
            i = zipfile.ZipInfo(name, time.gmtime(1700000000)[:6])          # the same files make the same zip
            i.compress_type = zipfile.ZIP_DEFLATED
            o.writestr(i, b)
    b = z.read_bytes()
    at = a.at or f"https://github.com/sodaro-coder/STUMF-OS/releases/download/power-{v}/"
    d = {"version": v, "parts": [{"name": "app", "folder": f"app-{v}", "url": at + z.name, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()},
                                 *({"name": n, "folder": f"{n}-{p['version']}", "url": p["url"], "bytes": p["bytes"], "sha256": p["sha256"]} for n, p in pins.items())]}
    (a.out / "power.json").write_text(json.dumps(d, indent=1) + "\n")
    print(json.dumps(d, indent=1))


if __name__ == "__main__":
    main()
