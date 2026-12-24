. /run/lab/slib.sh
I=$(INST); t "the installer says the PC fits" "python3 -I $I --look --user tester"
python3 -I "$I" --image "$(IMG)" --user tester 2>&1 | tee -a $L; [ "${PIPESTATUS[0]}" = 0 ] && ok "the installer finished" || bad "the installer finished"
prints >$S/prints.now; t "nothing of Fedora changed" "diff $S/prints.before $S/prints.now | head -5 | tee /dev/stderr | wc -l | grep -qx 0"
t "Fedora's own check likes the menu" 'grub2-script-check /boot/grub2/custom.cfg && grub2-script-check /boot/grub2/stumf-os.cfg'
t "a second run says it's there already or starts clean" "python3 -I $I --image $(IMG) --user nobody 2>&1 | grep -q STOPPED"
df -h / | tee -a $L
finish
