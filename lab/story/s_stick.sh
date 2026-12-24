. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90
t "the stick is running, with its own empty STUMF" 'grep -q rd.live.image /proc/cmdline && [ ! -d /home/tester ]'
d=$(blkid -L fedora); t "the PC's drive is locked" "[ \$(blockdev --getro $d) = 1 ]"
t "without a yes nothing is unlocked" "printf '\nno\n' | stumf-os repair-pc; [ \$(blockdev --getro $d) = 1 ]"
t "it puts STUMF OS back on the menu" "printf '\nYES\n' | stumf-os repair-pc | tee /dev/stderr | grep -q 'is on the startup menu'"
t "the drive's own files are let go of" '! grep -q /run/stumf-os/top /proc/mounts'
finish
