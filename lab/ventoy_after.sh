#!/bin/bash
# After the start: Windows' file is as it was, and the report is where Windows shows it.   lab/ventoy_after.sh OUT.img FOLDER
set -euo pipefail
l=$(losetup -rfP --show "$1"); w=$(mktemp -d); trap 'umount "$w" 2>/dev/null || true; losetup -d "$l"' EXIT
partx -u "$l" 2>/dev/null || true; sleep 1; mount -t exfat -o ro "${l}p1" "$w" 2>/dev/null || mount.exfat-fuse -o ro "${l}p1" "$w"
ls -la "$w"; (cd "$w" && sha256sum -c "$1.windows"); cp "$w/STUMF-OS-REPORT.txt" "$2/"; head -30 "$2/STUMF-OS-REPORT.txt"
