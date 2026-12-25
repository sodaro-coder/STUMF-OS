#!/bin/bash
# For the USB stick with the file STUMF-OS-97C4.iso (SHA256 97c40557…0db091), typed into the stick's own Terminal:
#
#     curl -L https://github.com/sodaro-coder/STUMF-OS/raw/main/go | sudo bash
#
# That file was handed out before its system had passed the install tests, so its installer says it's only for trying. The very same system
# passed all of them afterwards and is the release v0.1.0-7413839c; the only difference is a small mark, LiveOS/released.json, that a tested
# file carries. This reads the whole system on the stick, compares it with the tested one, and only when they are the same puts that mark in
# place until the PC restarts. It writes nothing to the stick or to the PC's drive, and it doesn't install anything.
main() {
  set -euo pipefail
  local tested=858568c60e8f8688a859ca64578bdb29248c1a59367e081b345ead779c17269c version=f44-20261225-0101 at=/run/initramfs/live/LiveOS mark=/run/stumf-tested got
  [ "$(id -u)" = 0 ] || { echo "Type sudo before bash, please."; return 1; }
  [ -f "$at/rootfs.img" ] || { echo "This is only for the STUMF OS stick, while the PC runs from it. Nothing was changed."; return 1; }
  if [ -f "$at/released.json" ]; then echo "READY. This stick can install already: open Apps, then Install STUMF OS."; return 0; fi
  echo "Comparing the system on the stick with the tested one. Give it a minute."
  got="$(sha256sum "$at/rootfs.img" | cut -d' ' -f1)"
  if [ "$got" != "$tested" ] || ! grep -q "\"$version\"" /usr/lib/stumf-os/deployment.json; then
    echo "STOP. This stick holds another system than the tested one (${got:0:8}), so it stays a stick for trying. Nothing was changed."; return 1
  fi
  mkdir -p "$mark"
  printf '{"version": "%s", "system": "%s"}' "$version" "$tested" >"$mark/released.json"
  mount -t overlay -o "ro,lowerdir=$mark:$at" stumf-tested "$at"
  grep -q "$version" "$at/released.json" && [ -f "$at/rootfs.img" ] || { umount "$at"; echo "STOP. The mark couldn't be put in place. Nothing was changed."; return 1; }
  echo "READY. This is the tested system. Open Apps, then Install STUMF OS."
}
main </dev/null
