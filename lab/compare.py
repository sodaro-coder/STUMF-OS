#!/usr/bin/env python3
"""STUMF OS beside other systems, measured the same way: download size, installed size, memory and processor at rest, seconds to a desktop.

    lab/compare.py NAME file.iso OUT [--mem 4096]

Every system is started from its own image in the same machine (4 GB, 4 processors) and left alone for three minutes after its desktop is up."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import vm

SCRIPT = r'''
say() { echo "$*" >/dev/ttyS1; }; say ""
for i in $(seq 240); do pgrep -x "gnome-shell|cinnamon|labwc" >/dev/null && break; sleep 1; done
say "UP $(cut -d' ' -f1 /proc/uptime)"; sleep 180
a=($(head -1 /proc/stat)); sleep 30; b=($(head -1 /proc/stat))
t=0; for i in 1 2 3 4 5 6 7 8; do t=$((t + ${b[$i]} - ${a[$i]})); done
say "CPU $(( 1000 * (t - (${b[4]} - ${a[4]}) - (${b[5]} - ${a[5]})) / t ))"
sync; echo 3 >/proc/sys/vm/drop_caches; sleep 2
say "MEM $(awk '/MemTotal|MemAvailable/ {print $2}' /proc/meminfo | tr '\n' ' ')"
say "TMP $(awk '/^Shmem:/ {print $2}' /proc/meminfo)"
say "RUNS $(ls -d /proc/[0-9]* | wc -l) $(systemctl list-units --type=service --state=running --no-legend | wc -l)"
say "DISK $(du -sk --exclude=/proc --exclude=/sys --exclude=/run --exclude=/dev --exclude=/tmp --exclude=/cdrom --exclude=/var/tmp --exclude=/mnt --exclude=/media / 2>/dev/null | cut -f1)"
say "NAME $(. /etc/os-release; echo $PRETTY_NAME)"
say "@@shot rest"; sleep 5; say "@@done ok"
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("iso")
    ap.add_argument("out")
    ap.add_argument("--mem", type=int, default=4096)
    x = ap.parse_args()
    out = Path(x.out)
    m = vm.VM([], out, mem=x.mem, script=SCRIPT, stick=x.iso)
    try:
        r = m.run(900)
        if r != "ok":
            m.picture("last")
        t = m.log()
    finally:
        m.clean()
    g = {k: v.split() for k, v in re.findall(r"^(UP|CPU|MEM|TMP|RUNS|DISK) (.+)$", t, re.M)}
    if r != "ok" or len(g) < 6:
        print(x.name, "couldn't be measured:", r, t[-500:])
        return 1
    total, free = (int(v) for v in g["MEM"])
    d = {"name": x.name, "system": (re.findall(r"^NAME (.+)$", t, re.M) or [""])[0].strip(), "download_gb": round(Path(x.iso).stat().st_size / 1e9, 2), "installed_gb": round(int(g["DISK"][0]) * 1024 / 1e9, 1),
         "memory_mb": round((total - free) / 1024), "cpu_percent_of_all": int(g["CPU"][0]) / 10, "seconds_to_desktop": round(float(g["UP"][0])), "programs": int(g["RUNS"][0]), "services": int(g["RUNS"][1])}
    (out / "numbers.json").write_text(json.dumps(d, indent=1))
    print(json.dumps(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
