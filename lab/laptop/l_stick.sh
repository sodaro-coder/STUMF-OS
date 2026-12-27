. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120; a=$(sfdisk -d /dev/mmcblk0)
printf '\n' | stumf-os install-pc 2>&1 | tee /run/o | tail -8 | tee -a $L
t "a laptop installed this way can be installed again, and it says what is on it" 'grep -q "STUMF OS, with the files and settings you have on it" /run/o && grep -q "Nothing was changed" /run/o'
[ "$a" = "$(sfdisk -d /dev/mmcblk0)" ] && ok "looking changed nothing" || bad "looking changed nothing"
finish
