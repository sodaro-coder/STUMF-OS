. /run/lab/slib.sh
t "the PC started its Fedora by itself after the power cut" '! grep -q stumfos= /proc/cmdline'
prints >$S/prints.now; t "nothing of Fedora changed" "diff $S/prints.before $S/prints.now | head -5 | tee /dev/stderr | wc -l | grep -qx 0"
his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"
t "the startup menu has no half entry" '[ ! -e /boot/grub2/custom.cfg ] && [ ! -e /boot/grub2/stumf-os.cfg ]'
finish
