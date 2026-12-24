#!/bin/bash
# The startup program for PCs from before UEFI (about 2012 and older): it reads the same menu as the other one. Only the ISO can carry it.
#     image/oldpc.sh STICK_DIR
set -euo pipefail
d=/usr/lib/grub/i386-pc; b="$1/boot/oldpc"; mk="$(command -v grub2-mkimage || command -v grub-mkimage)"
mkdir -p "$b"; c="$(mktemp)"; trap 'rm -f "$c"' EXIT
printf '%s\n' 'search --no-floppy --set=root --file /LiveOS/rootfs.img' 'set prefix=($root)/boot/oldpc' 'configfile /EFI/BOOT/grub.cfg' >"$c"
"$mk" -d "$d" -O i386-pc-eltorito -p /boot/oldpc -c "$c" -o "$b/start.img" biosdisk iso9660 part_msdos part_gpt fat normal configfile linux search search_fs_file search_label \
  all_video vbe vga video gfxterm echo read test reboot halt ls minicmd sleep
install -m 0644 "$d/boot_hybrid.img" "$b/first.img"
