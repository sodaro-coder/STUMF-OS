#!/bin/bash
# The newest STUMF OS code put into a build that is there already, to try a fix in minutes. Only for tests: a real build comes from image/build.sh.
#     lab/patch.sh STICK_FOLDER          (as root, with podman)
set -euo pipefail
s="$(realpath "$1")"; here="$(cd "$(dirname "$0")/.." && pwd)"
podman run --rm --privileged -v "$here:/src:ro" -v "$s:/s" registry.fedoraproject.org/fedora:44 bash -ec '
  dnf -y -q install erofs-utils attr >/dev/null 2>&1
  mkdir /r; fsck.erofs --extract=/r --xattrs /s/LiveOS/rootfs.img >/dev/null
  l=$(getfattr -n security.selinux --only-values /r/usr/lib/stumf-os/stumfos/space.py 2>/dev/null || true); echo "label: $l"
  for d in stumfos installer; do rm -rf /r/usr/lib/stumf-os/$d/__pycache__; (cd /src/$d && find . -name "*.py") | while read -r f; do cat "/src/$d/$f" >"/r/usr/lib/stumf-os/$d/$f"; [ -z "$l" ] || setfattr -n security.selinux -v "$l" "/r/usr/lib/stumf-os/$d/$f"; done; done
  (cd /src/image/overlay && find . -type f -not -path "*/95stumf-os/*") | while read -r f; do [ -f "/r/$f" ] && cat "/src/image/overlay/$f" >"/r/$f" || true; done
  if ! diff -rq /src/image/overlay/usr/lib/dracut/modules.d/95stumf-os /r/usr/lib/dracut/modules.d/95stumf-os >/dev/null 2>&1; then
    rm -rf /r/usr/lib/dracut/modules.d/95stumf-os; cp -r /src/image/overlay/usr/lib/dracut/modules.d/95stumf-os /r/usr/lib/dracut/modules.d/
    for d in dev proc sys; do mount --rbind /$d /r/$d; done
    /src/image/initramfs.sh /r "$(ls /r/usr/lib/modules | tail -1)" 2>&1 | tail -3
    for d in dev proc sys; do umount -R -l /r/$d; done
    chroot /r setfiles -F /etc/selinux/targeted/contexts/files/file_contexts /usr/lib/dracut/modules.d/95stumf-os /usr/lib/modules
    cp /r/usr/lib/modules/*/initramfs.img /s/boot/initramfs.img
  fi
  mkdir -p /r/usr/share/stumf-os; cp /src/image/overlay/usr/share/stumf-os/box.cil /r/usr/share/stumf-os/
  chroot /r semodule -n -X 400 -i /usr/share/stumf-os/box.cil
  chroot /r setfiles -F /etc/selinux/targeted/contexts/files/file_contexts /etc/selinux /var/lib/selinux /usr/share/stumf-os /usr/lib/stumf-os
  rm -f /s/LiveOS/rootfs.img /s/LiveOS/parts; mkfs.erofs -zlz4 -T0 --quiet /s/LiveOS/rootfs.img /r >/dev/null; ls -la /s/LiveOS'
(cd "$s" && find . -type f ! -name SHA256SUMS ! -path ./boot/oldpc/start.img -print0 | sort -z | xargs -0 sha256sum >SHA256SUMS)
