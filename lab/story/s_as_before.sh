. /run/lab/slib.sh
prints >$S/prints.now; t "Fedora is exactly as it was before any of this" "diff $S/prints.before $S/prints.now | head -5 | tee /dev/stderr | wc -l | grep -qx 0"
t "nothing of STUMF OS is left" '[ ! -e /boot/grub2/stumf-os.cfg ] && [ ! -e /boot/grub2/custom.cfg ] && mkdir -p /run/t && mount LABEL=fedora -o subvolid=5 /run/t && [ ! -e /run/t/stumfos ]'
his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"; stumf_up && ok "STUMF runs" || bad "STUMF runs"
finish
