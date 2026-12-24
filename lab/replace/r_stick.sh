. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90
d=$(blkid -L fedora); t "the PC's drive is locked" "[ \$(blockdev --getro $d) = 1 ]"
python3 -I - <<'P' 2>&1 | tee -a $L
import sys;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import live
print("the stick:",live.stick_drive());print("ventoy:",live.by_ventoy())
P
printf '\n' | stumf-os install-pc 2>&1 | tee /run/o1 | tail -5; t "it knows this PC and offers two choices" 'grep -q "1. Beside Fedora" /run/o1 && grep -q "2. Instead of everything" /run/o1'
t "Enter alone changes nothing" "[ \$(blockdev --getro $d) = 1 ]"
printf '2\n\n' | stumf-os install-pc >/run/o2 2>&1; t "it stops without ERASE" "grep -q 'Nothing was changed' /run/o2 && [ \$(blockdev --getro $d) = 1 ]"
printf '2\nerase\n\n' | stumf-os install-pc >/run/o3 2>&1; t "small letters aren't a yes" "grep -q 'Nothing was changed' /run/o3 && [ \$(blockdev --getro $d) = 1 ]"
printf '"2"\n{"keep": [], "off": [], "word": "erase"}\n' | stumf-os install-pc --window >/run/o5 2>&1; t "the window's own way stops the same" "grep -q '\"k\": \"stop\"' /run/o5 && grep -q '\"kind\": \"erase\"' /run/o5 && [ \$(blockdev --getro $d) = 1 ]"
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-install-pc 2>&1 | tee -a $L; sleep 25
t "the installer's window finds this PC" "pgrep -f '[i]nstall-pc --window'"; say "@@shot window"; sleep 3; pkill -f '[s]tumf-os setup'; sleep 3
t "closing it changed nothing" "! pgrep -f '[i]nstall-pc --window' && [ \$(blockdev --getro $d) = 1 ]"
# a locked copy of STUMF on the stick first. Then three files the drive can't read any more: their bytes no longer match the checksums, as on a worn drive
say "@@shot before"
printf 'blue horse on a hill\n\n' | stumf-os safe-copy 2>&1 | grep -v "^Copying:" | tee /run/c1 | tee -a $L
t "a locked copy of STUMF is on the stick, read back" 'grep -q "are on the stick in" /run/c1 && grep -q "only on this PC" /run/c1 && ! grep -q "blue horse" /run/c1'
n=$(basename "$(ls -d /run/initramfs/live/STUMF\ safe*)"); printf 'blue horse on a hill\n' | stumf-os safe-copy open "$n" /root/back 2>&1 | tail -3 | tee -a $L
mkdir -p /mnt/h; mount -o ro,subvol=home,rescue=nologreplay $d /mnt/h; H=/mnt/h/tester
t "it opens again, and holds the same keys, memory and code" 'for f in .stumf/config.json .stumf/secret.key .stumf/memory_v3.db .ssh/id_ed25519 stumf/STUMF.v2/his-own-change.txt; do cmp "'$H'/$f" "/root/back/$f" || exit 1; done; [ "$(git -c safe.directory="*" -C /root/back/stumf/STUMF.v2 rev-parse HEAD)" = "$(git -c safe.directory="*" -C '$H'/stumf/STUMF.v2 rev-parse HEAD)" ]'
t "without the passphrase it's closed" '! printf "wrong horse here\n" | stumf-os safe-copy open "'"$n"'" /root/back2 && ! grep -rlq "gsk_not" /run/initramfs/live/STUMF*'
place() { local l; l=$(filefrag -v -b4096 "$1" | awk '$1=="0:"{print $4}' | tr -d .:); btrfs-map-logical -l $((l*4096)) -b 4096 $d | sed -n 's/.*physical \([0-9]*\).*/\1/p' | head -1; }
p1=$(place $H/.stumf/buyers.json); p2=$(place $H/.stumf/day.jsonl); p3=$(place $H/.stumf/lost.txt); umount /mnt/h; k=/dev/$(lsblk -no PKNAME $d | head -1); blockdev --setrw $k $d
printf '\377\377\377\377' | dd of=$d bs=1 seek=$((p1+100)) conv=notrunc,fsync 2>/dev/null; printf 9 | dd of=$d bs=1 seek=$((p2+6)) conv=notrunc,fsync 2>/dev/null; printf '\377\377\377\377' | dd of=$d bs=1 seek=$((p3+9)) conv=notrunc,fsync 2>/dev/null; blockdev --flushbufs $d; blockdev --setro $d $k; echo 3 >/proc/sys/vm/drop_caches
mount -o ro,subvol=home,rescue=nologreplay $d /mnt/h; t "the drive really can't read them" "cat $H/.stumf/buyers.json 2>&1 >/dev/null | grep -q 'nput/output error' && ! cat $H/.stumf/day.jsonl >/dev/null"; umount /mnt/h
grep btrfs /proc/mounts | tee -a $L; ls /sys/fs/btrfs | tee -a $L; printf '1\n\n' | stumf-os install-pc >/run/o6 2>&1; grep past /run/o6 | tee -a $L; grep -A6 "THIS CAN" /run/o6 | tee -a $L
t "the installer names all three and stops" "grep -q '.stumf/buyers.json: the drive can.t read it. Found: a whole copy from' /run/o6 && grep -q '.stumf/day.jsonl: the drive can.t read it. Found: the same file' /run/o6 && grep -q '.stumf/lost.txt: the drive can.t read it. No whole copy' /run/o6 && grep -q 'nothing was installed or changed' /run/o6 && [ \$(blockdev --getro $d) = 1 ]"
printf '2\nMEND\nGO\nPictures/2025/keep me.jpg\nERASE\n' | stumf-os install-pc 2>&1 | tee /run/o4 | tee -a $L
t "it shows what stays by name" 'grep -q "Documents/lease signed.pdf" /run/o4 && grep -q "Projects/roof site/" /run/o4 && grep -q "Downloads/sellers list.csv" /run/o4'
t "and what goes, with sizes and the room" 'grep -q "Videos/" /run/o4 && grep -q "Linux Mint 22" /run/o4 && grep -q "Fedora Linux 42" /run/o4 && grep -q "FREE ROOM" /run/o4'
t "every key and all of STUMF's data is listed first" 'grep -q "WHAT COMES ALONG" /run/o4 && grep -q "Groq key" /run/o4 && grep -q "2 whole copies are in place" /run/o4 && [ $(grep -c "CAN.T BE READ" /run/o4) = 2 ]'
t "no key is on the screen" '! grep -q "gsk_not\|value-of" /run/o4'
t "it finished" 'grep -q "^DONE" /run/o4'
mkdir -p /mnt/t; mount -o subvolid=5 $d /mnt/t
t "the old systems are still there" 'grep -q Fedora /mnt/t/root/usr/lib/os-release && [ -d /mnt/t/root00/usr ] && blkid -L mint'
t "STUMF OS is on the drive with what was confirmed" '[ -f /mnt/t/stumfos/var/lib/stumf-os/space.json ] && ls /mnt/t/stumfos/sys/'
t "the stick itself is whole" 'cd /run/initramfs/live && sha256sum --quiet -c SHA256SUMS'
cat /mnt/t/stumfos/var/lib/stumf-os/space.json | head -c 1500 | tee -a $L; umount /mnt/t
finish
