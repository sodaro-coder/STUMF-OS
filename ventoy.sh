#!/bin/bash
# A stick like the owner's: Ventoy on it, a (made-up) Windows image, and STUMF-OS.iso copied beside it.   lab/ventoy.sh STUMF-OS.iso OUT.img [another file]
set -euo pipefail
iso="$1"; out="$2"; more="${3:-}"; v="${VV:-1.1.07}"; sum=$(curl -fsSL "https://github.com/ventoy/Ventoy/releases/download/v$v/sha256.txt" | grep linux.tar.gz | cut -d" " -f1)
w=$(mktemp -d); curl -fsSL -o "$w/v.tgz" "https://github.com/ventoy/Ventoy/releases/download/v$v/ventoy-$v-linux.tar.gz"
echo "$sum  $w/v.tgz" | sha256sum -c - >/dev/null; tar -C "$w" -xf "$w/v.tgz"
rm -f "$out"; truncate -s 7G "$out"; l=$(losetup -fP --show "$out"); trap 'umount "$w/m" 2>/dev/null || true; losetup -d "$l"; rm -rf "$w"' EXIT
(cd "$w/ventoy-$v" && printf 'y\ny\n' | bash Ventoy2Disk.sh -I -g "$l" >"$w/log" 2>&1) || { cat "$w/log"; exit 1; }
partprobe "$l" 2>/dev/null || true; partx -u "$l" || true; for _ in $(seq 30); do [ -b "${l}p1" ] && break; sleep .3; done
[ "${KIND:-}" != ntfs ] || mkfs.ntfs -f -q -L Ventoy "${l}p1"; [ "${KIND:-}" != nolabel ] || exfatlabel "${l}p1" "AJ USB"
mkdir "$w/m"; mount "${l}p1" "$w/m" 2>/dev/null || mount.exfat-fuse "${l}p1" "$w/m"
head -c 50M /dev/urandom >"$w/m/Win11_25H2_English_x64.iso"; cp "$iso" "$w/m/"; [ -z "$more" ] || cp "$more" "$w/m/"; (cd "$w/m" && sha256sum Win11*.iso >"$out.windows")
sync; ls -la "$w/m"
