#!/bin/bash
# STUMF OS: before the PC goes on from the startup files into the system, look whether that system can start at all (whole.sh). On a stick, look
# whether the copy on it is whole before anything of it is used (stick.sh).
check() { return 0; }
depends() { echo base dmsquash-live; }
install() {
    inst_multiple true sync sleep sha256sum dd blkid mount umount rmdir
    inst_multiple -o setfont
    # big letters for that screen. Unpacked, because setfont looks for the unpacking library only when it runs
    f="$dracutsysrootdir/usr/lib/kbd/consolefonts/latarcyrheb-sun32.psfu.gz"
    [ ! -e "$f" ] || gzip -dc "$f" >"$initdir/lib/stumf-os-big.psfu"
    # Fedora's step asks for a module named after the file system it was told, "auto": harmless, but it says FATAL on the screen
    mkdir -p "$initdir/etc/modprobe.d"; echo "install auto /bin/true" >"$initdir/etc/modprobe.d/stumf-os-auto.conf"
    inst_hook pre-pivot 99 "$moddir/whole.sh"
    # Fedora's own step for a stick runs after ours, under another name
    mv "$initdir/sbin/dmsquash-live-root" "$initdir/sbin/dmsquash-live-root.fedora"
    inst_script "$moddir/stick.sh" /sbin/dmsquash-live-root
    inst_simple "$moddir/damaged.sh" /lib/stumf-os-damaged.sh
}
