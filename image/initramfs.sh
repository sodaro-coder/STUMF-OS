#!/bin/bash
# The startup files (initramfs) of the system in folder $1 for kernel $2. /dev, /proc and /sys have to be there. Used by build.sh and lab/patch.sh.
set -euo pipefail
chroot "$1" dracut --force --no-hostonly --reproducible --zstd --kver "$2" --add "btrfs dm dmsquash-live" --add-drivers "erofs overlay vfat nls_cp437 nls_iso8859-1 nls_ascii isofs exfat loop dm-mod usb-storage uas sd_mod nvme ahci" \
    --omit "plymouth nfs iscsi multipath lvm mdraid crypt dm-raid" "/usr/lib/modules/$2/initramfs.img"
list="$(chroot "$1" lsinitrd "/usr/lib/modules/$2/initramfs.img")"
[[ "$list" == *pre-pivot/99-whole.sh* ]] || { echo "the look at the system before it starts isn't in the startup files"; exit 1; }     # without it a broken system would stop at a bare prompt
[[ "$list" == *dmsquash-live-root.fedora* && "$list" == *stumf-os-damaged.sh* ]] || { echo "the look at the stick isn't in the startup files"; exit 1; }
