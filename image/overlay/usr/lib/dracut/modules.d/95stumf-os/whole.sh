#!/bin/sh
# A system without its first program would leave the PC at a bare prompt for good. Restarting instead lets the startup menu count this try, and
# after two of them it takes the version that worked.
for f in usr/lib/systemd/systemd usr/bin/bash usr/lib64/libc.so.6 usr/bin/python3; do
    if [ ! -x "$NEWROOT/$f" ]; then
        [ -d /run/initramfs/live/LiveOS ] && { . /lib/stumf-os-damaged.sh; damaged; }      # from a stick there is no other version to take
        echo "STUMF OS: this version can't start (/$f is missing). The PC restarts and takes one that works." >/dev/console
        sync; sleep 5
        echo b >/proc/sysrq-trigger
        sleep 30
    fi
done
