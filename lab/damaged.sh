#!/bin/bash
# A stick whose copy broke off: the screen with plain words comes up, and the system on it isn't started.   lab/damaged.sh STICK.img FOLDER
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; img="$1"; out="$2"
dd if=/dev/zero of="$img" bs=1M seek=800 count=40 conv=notrunc status=none
python3 "$here/vm.py" --stick "$img" --out "$out" --seconds 5 --mem 3686 --start-keys "45" || true
python3 - "$out/menu-1.png" <<'P'
import subprocess, sys
r = subprocess.run(["convert", sys.argv[1], "-colorspace", "Gray", "-threshold", "40%", "-format", "%[fx:mean*100]", "info:"], capture_output=True, text=True)
light = float(r.stdout or 0)
print(f"{'PASS' if .3 < light < 8 else 'FAIL'} a damaged copy says so in words ({light:.1f}% of the screen is letters)")
sys.exit(not .3 < light < 8)
P
