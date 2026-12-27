#!/bin/bash
# A drive as Windows leaves it on a small laptop: its start part, its reserved part, C: with somebody's files, and its recovery part.
#     sudo lab/laptop/windows.sh OUT.img SIZE_GB WINDOWS_GB
set -euo pipefail
o="$1"; rm -f "$o"; truncate -s "${2}G" "$o"
sfdisk -q "$o" <<T
label: gpt
size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition"
size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="Microsoft reserved partition"
size=${3}GiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition"
size=600MiB, type=DE94BBA4-06D1-4D40-A16A-BFD50179D6AC
T
l=$(losetup -fP --show "$o"); m=$(mktemp -d); trap 'umount "$m" 2>/dev/null || true; losetup -d "$l"' EXIT
mkfs.vfat -F 32 -n SYSTEM "${l}p1" >/dev/null; mkfs.ntfs -f -q -L Windows "${l}p3"; mkfs.ntfs -f -q -L Recovery "${l}p4"
mount "${l}p1" "$m"; mkdir -p "$m/EFI/Microsoft/Boot" "$m/EFI/Boot"
# in the place of Windows' own starter: a small program that says it was started, and switches the PC off
printf 'insmod serial\nserial --unit=0\nterminal_output serial console\necho WINDOWS-STARTED\nsleep 2\nhalt\n' >"$m/../w.cfg.$$"
grub-mkstandalone -O x86_64-efi -o "$m/EFI/Microsoft/Boot/bootmgfw.efi" --modules="serial echo sleep halt terminal" "boot/grub/grub.cfg=$m/../w.cfg.$$" 2>/dev/null; rm "$m/../w.cfg.$$"
cp "$m/EFI/Microsoft/Boot/bootmgfw.efi" "$m/EFI/Boot/bootx64.efi"; umount "$m"
mount -t ntfs-3g "${l}p3" "$m"; mkdir -p "$m/Windows/System32" "$m/Users/Tester/Documents" "$m/Users/Tester/Pictures" "$m/Users/Public"
echo "Windows' own" >"$m/Windows/System32/ntoskrnl.exe"; echo "homework" >"$m/Users/Tester/Documents/homework.txt"; head -c 150000000 /dev/urandom >"$m/Users/Tester/Pictures/holiday.jpg"
(cd "$m" && find . -type f -print0 | sort -z | xargs -0 sha256sum) >"$o.files"; umount "$m"
sync
