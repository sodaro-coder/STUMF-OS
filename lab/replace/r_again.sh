. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90
d=$(blkid -L fedora | head -1); printf '2\nERASE\n' | stumf-os install-pc >/run/o 2>&1; cat /run/o | tee -a $L
t "a PC that has STUMF OS already isn't offered an install" "! grep -q '^DONE' /run/o && [ \$(blockdev --getro $d) = 1 ]"
finish
