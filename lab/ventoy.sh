#!/bin/bash
# A stick like the owner's: Ventoy on it, a (made-up) Windows image, and STUMF-OS.iso copied beside it.   lab/ventoy.sh STUMF-OS.iso OUT.img [another file]
set -euo pipefail
iso="$1"; out="$2"; more="${3:-}"; v=1.1.07; sum=4ffabce468b03d6357ce5f4594e209714d1509d065da102938096dad6654c36e
w=$(mktemp -d); curl -fsSL -o "$w/v.tgz" "https://github.com/ventoy/Ventoy/releases/download/v$v/ventoy-$v-linux.tar.gz"
echo "$sum  $w/v.tgz" | sha256sum -c - >/dev/null; tar -C "$w" -xf "$w/v.tgz"
rm -f "$out"; truncate -s 7G "$out"; l=$(losetup -fP --show "$out"); trap 'umount "$w/m" 2>/dev/null || true; losetup -d "$l"; rm -rf "$w"' EXIT
(cd "$w/ventoy-$v" && printf 'y\ny\n' | bash Ventoy2Disk.sh -I -g "$l" >"$w/log" 2>&1) || { cat "$w/log"; exit 1; }
partprobe "$l" 2>/dev/null || true; partx -u "$l" || true; for _ in $(seq 30); do [ -b "${l}p1" ] && break; sleep .3; done
mkdir "$w/m"; mount -t exfat "${l}p1" "$w/m" 2>/dev/null || mount.exfat-fuse "${l}p1" "$w/m"
head -c 500M /dev/urandom >"$w/m/Win11_25H2_English_x64.iso"; cp "$iso" "$w/m/"; if [ -n "$more" ]; then cp "$more" "$w/m/"; else (cd "$w/m" && python3 -c '
import zipfile
with zipfile.ZipFile("STUMF.v2-MAIN-BRANCH.zip","w") as z:
    for n in ("stumf.py","launcher.py"): z.writestr("STUMF.v2-MAIN-BRANCH/"+n,"import time\nZONE = \"America/New_York\"\nprint(\"a stand-in\",flush=True)\ntime.sleep(99999)\n")'); fi; (cd "$w/m" && sha256sum Win11*.iso >"$out.windows")
sync; ls -la "$w/m"
