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
# plain names below, without a drive in front: Ventoy reads this file to find them
search --no-floppy --set=root --file /LiveOS/rootfs.img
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
menuentry "Try STUMF OS, simple graphics" --id simple {
  linux /boot/vmlinuz $args nomodeset
  initrd /boot/initramfs.img
}
menuentry "Repair a PC (text only)" --id repair {
  linux /boot/vmlinuz $args systemd.unit=stumf-os-rescue.target
  initrd /boot/initramfs.img
}
menuentry "Restart" { reboot }
menuentry "This PC's firmware settings" { fwsetup }
G
cp "$s/EFI/BOOT/grub.cfg" "$s/EFI/fedora/grub.cfg"
time mkfs.erofs -zzstd,level=7 -C65536 -Eztailpacking -T"${SOURCE_DATE_EPOCH:-0}" --quiet "$s/LiveOS/rootfs.img" "$root" >"$out/erofs.log" 2>&1 || { tail "$out/erofs.log"; exit 1; }
cp "$here/docs/STICK.txt" "$s/READ ME FIRST.txt"
cp "$out/manifest.json" "$s/LiveOS/manifest.json"
(cd "$s" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum >SHA256SUMS)
(cd "$s" && rm -f "$out/stumf-os-usb.zip" && zip -q -0 -r "$out/stumf-os-usb.zip" .)
# the same files as one image file: for a Ventoy stick (copy it there), or for a program that writes images
f="$out/efi.img"; rm -f "$f"; truncate -s 16M "$f"; mkfs.vfat -n STUMFEFI "$f" >/dev/null; mcopy -i "$f" -s "$s/EFI" ::/
xorriso -as mkisofs -quiet -V STUMF-USB -iso-level 3 -r -J -joliet-long -partition_offset 16 -append_partition 2 C12A7328-F81F-11D2-BA4B-00A0C93EC93B "$f" -appended_part_as_gpt \
  -e --interval:appended_partition_2:all:: -no-emul-boot -o "$out/STUMF-OS.iso" "$s" 2>"$out/iso.log" || { tail "$out/iso.log"; exit 1; }
(cd "$out" && sha256sum STUMF-OS.iso | tee STUMF-OS.iso.sha256)
ls -la "$s/LiveOS" "$s/boot" | awk '{print $5, $9}'; ls -la "$out/stumf-os-usb.zip" | awk '{print $5, $9}'
