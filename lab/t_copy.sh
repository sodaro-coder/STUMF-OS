# On a Ventoy stick beside Windows' file, in a PC that has STUMF on its drive: the locked copy, through the button and through the terminal
. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90; sleep 20
t "started through Ventoy" "python3 -I -c 'import sys;sys.path.insert(0,\"/usr/lib/stumf-os\");from stumfos import live;sys.exit(not live.by_ventoy())'"
d=$(blkid -L fedora | head -1); t "the PC's drive is locked" "[ $(blockdev --getro $d) = 1 ]"
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-safe-copy 2>&1 | tee -a $L; sleep 25; say "@@shot copy1"; sleep 3
say "@@type blue horse on a hill"; sleep 3; say "@@keys tab"; sleep 1; say "@@type blue horse on a hill"; sleep 3; say "@@shot copy2"; sleep 3; say "@@keys ret"; sleep 6; say "@@shot copy3"
wait_for '! pgrep -x restic >/dev/null && ! pgrep -f "[s]afe-copy --window" >/dev/null' 300; sleep 3; say "@@shot copy4"; sleep 3
printf 'blue horse on a hill\n\n' | stumf-os safe-copy 2>&1 | grep -v "^Copying:" | tee /run/c1 | tee -a $L
t "a locked copy of STUMF is on the stick, read back" 'grep -q "are on the stick in" /run/c1 && ! grep -q "blue horse" /run/c1'
n=$(sed -n 's/.*on the stick in "\([^"]*\)".*/\1/p' /run/c1); printf 'blue horse on a hill\n' | stumf-os safe-copy open "$n" /root/back 2>&1 | tail -3 | tee -a $L
mkdir -p /mnt/h; mount -o ro,subvol=home,rescue=nologreplay $d /mnt/h
t "it opens again with the same keys" 'cmp /mnt/h/tester/.stumf/config.json /root/back/.stumf/config.json && cmp /mnt/h/tester/.stumf/secret.key /root/back/.stumf/secret.key'
umount /mnt/h; t "the PC's drive is still locked" "[ $(blockdev --getro $d) = 1 ]"
finish
