#!/bin/bash
# The last step of a stick: its list of checksums, the zip for an ordinary stick, and the one file for a Ventoy stick.
#     image/seal.sh STICK_DIR OUT_DIR             a build for trying: its "Install STUMF OS" says it isn't released yet
#     image/seal.sh STICK_DIR OUT_DIR released    the same system bytes after every install test passed (.github/workflows/story.yml)
set -euo pipefail
s="$(realpath "$1")"; out="$(realpath "$2")"
rm -f "$s/LiveOS/released.json"
# a file for trying says so where it's picked: on its first menu (and in Apps, stumfos/apps.py)
can="Try STUMF OS (this PC's own drive isn't touched)"; cannot="Try STUMF OS (this file is only for trying, it can't install)"
find "$s" -name grub.cfg -exec sed -i "s/$cannot/$can/" {} +
[ "${3:-}" = released ] || find "$s" -name grub.cfg -exec sed -i "s/$can/$cannot/" {} +
if [ "${3:-}" = released ]; then
  python3 - "$s/LiveOS" <<'P'
import hashlib, json, sys
d = sys.argv[1]
h = hashlib.sha256()
with open(d + "/rootfs.img", "rb") as f:
    while b := f.read(1 << 22):
        h.update(b)
json.dump({"version": json.load(open(d + "/manifest.json"))["version"], "system": h.hexdigest()}, open(d + "/released.json", "w"))
P
fi
# (start.img gets its place on the disc written into it below, so it can't be on the list)
(cd "$s" && find . -type f ! -name SHA256SUMS ! -path ./boot/oldpc/start.img -print0 | sort -z | xargs -0 sha256sum >SHA256SUMS)
(cd "$s" && rm -f "$out/stumf-os-usb.zip" && zip -q -0 -r "$out/stumf-os-usb.zip" .)
# the same files as one image file: for a Ventoy stick (copy it there), or for a program that writes images
f="$out/efi.img"; rm -f "$f"; truncate -s 16M "$f"; mkfs.vfat -n STUMFEFI "$f" >/dev/null; mcopy -i "$f" -s "$s/EFI" ::/
xorriso -as mkisofs -quiet -V STUMF-USB -iso-level 3 -r -J -joliet-long -partition_offset 16 -append_partition 2 C12A7328-F81F-11D2-BA4B-00A0C93EC93B "$f" -appended_part_as_gpt \
  --grub2-mbr "$s/boot/oldpc/first.img" -b boot/oldpc/start.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info -eltorito-alt-boot \
  -e --interval:appended_partition_2:all:: -no-emul-boot -o "$out/STUMF-OS.iso" "$s" 2>"$out/iso.log" || { tail "$out/iso.log"; exit 1; }
(cd "$out" && sha256sum STUMF-OS.iso | tee STUMF-OS.iso.sha256)
