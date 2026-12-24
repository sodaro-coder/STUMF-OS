#!/bin/sh
# Started from a stick: is the copy of the system on it whole? A download or a copy that broke off, or a stick pulled out too early, is found here
# and said in plain words, before anything of it is used. LiveOS/parts (image/pack.sh) has the size and the fingerprint of 48 pieces, spread from
# the first byte to the last: about a second of reading. Every byte is read later, when the desktop is up (stumfos/hardware.py stick).
PATH=/usr/sbin:/usr/bin:/sbin:/bin
. /lib/stumf-os-damaged.sh
at=/run/stumf-stick; mkdir -p "$at"

look() {   # 0 whole, 1 damaged, 2 not our stick
    mount -n -o ro "$1" "$at" 2>/dev/null || return 2
    if [ ! -e "$at/LiveOS/manifest.json" ] && [ ! -e "$at/LiveOS/rootfs.img" ]; then umount "$at"; return 2; fi
    r=0; f="$at/LiveOS/rootfs.img"
    if [ -s "$at/LiveOS/parts" ]; then
        while read -r n sum; do
            got=$(dd if="$f" bs=1048576 skip="$n" count=1 2>/dev/null | sha256sum)
            [ "${got%% *}" = "$sum" ] || { r=1; echo "STUMF OS: piece $n of the system isn't what it should be" >/dev/kmsg; break; }
        done <"$at/LiveOS/parts"
    elif [ ! -s "$f" ]; then r=1
    fi
    umount "$at"; return $r
}

dev="$1"; look "$dev"; r=$?
if [ $r = 2 ]; then        # something else has the stick's name: the right one may be there too
    for d in $(blkid -o device -t LABEL=STUMF-USB); do
        look "$d"; r=$?
        [ $r = 2 ] || { dev="$d"; break; }
    done
fi
rmdir "$at" 2>/dev/null
[ $r = 0 ] || damaged
exec /sbin/dmsquash-live-root.fedora "$dev"
