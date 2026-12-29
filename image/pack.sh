#!/bin/bash
# Turns the tree from image/build.sh into one folder that is everything: copied onto an empty FAT32 USB stick it starts any 64-bit UEFI
# PC, and its LiveOS/rootfs.img is also what the installer puts beside Fedora. The same tested bytes in both cases.
#     image/pack.sh OUT_DIR     -> OUT_DIR/stick/ and OUT_DIR/stumf-os-usb.zip
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:?}"; root="$out/root"; s="$out/stick"
kv="$(ls "$root/usr/lib/modules" | sort -V | tail -1)"
rm -rf "$s"; mkdir -p "$s/EFI/BOOT" "$s/EFI/fedora" "$s/boot" "$s/LiveOS"
e="$out/boot-files"
install -m 0644 "$e/shimx64.efi" "$s/EFI/BOOT/BOOTX64.EFI"
install -m 0644 "$e/mmx64.efi" "$s/EFI/BOOT/mmx64.efi"
install -m 0644 "$e/grubx64.efi" "$s/EFI/BOOT/grubx64.efi"
install -m 0644 "$root/usr/lib/modules/$kv/vmlinuz" "$s/boot/vmlinuz"
install -m 0644 "$root/usr/lib/modules/$kv/initramfs.img" "$s/boot/initramfs.img"
cat >"$s/EFI/BOOT/grub.cfg" <<'G'
set timeout=5
set default=0
insmod part_msdos
insmod part_gpt
insmod fat
insmod iso9660
# a small file, never the big one: on a PC with a security chip (TPM) this menu reads every file it opens into memory whole, and the
# 1.6 GB of rootfs.img left a laptop with 4 GB no room for the kernel ("can't allocate kernel")
# plain names below, without a drive in front: Ventoy reads this file to find them
search --no-floppy --set=root --file /LiveOS/parts
set args="root=live:LABEL=STUMF-USB rd.live.image rd.live.dir=LiveOS rd.live.squashimg=rootfs.img rd.live.overlay.overlayfs=1 systemd.gpt_auto=0 rd.shell=0 panic=30 rd.luks=0 rd.md=0 rd.dm=0"
search --no-floppy --set=named --label STUMF-USB
if [ -z "$named" ]; then
  echo "The stick needs the name STUMF-USB to start."
  echo "On Windows: right-click the stick, Rename, type STUMF-USB, then try again."
  echo "Press Enter for the menu."
  read x
fi
menuentry "Try STUMF OS (this PC's own drive isn't touched)" --id try {
  linux /boot/vmlinuz $args quiet loglevel=3
  initrd /boot/initramfs.img
}
menuentry "This PC is mine: show my STUMF on it" --id admin {
  linux /boot/vmlinuz $args quiet loglevel=3 stumf.mode=admin
  initrd /boot/initramfs.img
}
menuentry "This PC is somebody else's: a plain Linux that shares its power" --id guest {
  linux /boot/vmlinuz $args quiet loglevel=3 stumf.mode=guest
  initrd /boot/initramfs.img
}
menuentry "Try STUMF OS, simple graphics" --id simple {
  linux /boot/vmlinuz $args nomodeset
  initrd /boot/initramfs.img
}
menuentry "Repair a PC (text only)" --id repair {
  linux /boot/vmlinuz $args systemd.unit=stumf-os-rescue.target
  initrd /boot/initramfs.img
}
menuentry "Restart" { reboot }
if [ "$grub_platform" = efi ]; then
  menuentry "This PC's firmware settings" { fwsetup }
fi
G
cp "$s/EFI/BOOT/grub.cfg" "$s/EFI/fedora/grub.cfg"
"$here/image/oldpc.sh" "$s"
time mkfs.erofs -zzstd,level=7 -C65536 -Eztailpacking -T"${SOURCE_DATE_EPOCH:-0}" --quiet "$s/LiveOS/rootfs.img" "$root" >"$out/erofs.log" 2>&1 || { tail "$out/erofs.log"; exit 1; }
# 48 pieces of 1 MB from the first byte to the last, each with its fingerprint: what a start from the stick looks at first (95stumf-os/stick.sh)
python3 -I - "$s/LiveOS" <<'P'
import hashlib, os, sys
f = sys.argv[1] + "/rootfs.img"
last = (os.path.getsize(f) - 1) >> 20
with open(f, "rb") as r, open(sys.argv[1] + "/parts", "w", newline="") as w:
    for n in sorted({last * i // 47 for i in range(48)}):
        r.seek(n << 20)
        w.write(f"{n} {hashlib.sha256(r.read(1 << 20)).hexdigest()}\n")
P
cp "$here/docs/STICK.txt" "$s/READ ME FIRST.txt"
cp "$out/manifest.json" "$s/LiveOS/manifest.json"
"$here/image/seal.sh" "$s" "$out"
ls -la "$s/LiveOS" "$s/boot" | awk '{print $5, $9}'; ls -la "$out/stumf-os-usb.zip" | awk '{print $5, $9}'
