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
say "@@shot before"
printf '2\nPictures/2025/keep me.jpg\nERASE\n' | stumf-os install-pc 2>&1 | tee /run/o4 | tee -a $L
t "it shows what stays by name" 'grep -q "Documents/lease signed.pdf" /run/o4 && grep -q "Projects/roof site/" /run/o4 && grep -q "Downloads/sellers list.csv" /run/o4'
t "and what goes, with sizes and the room" 'grep -q "Videos/" /run/o4 && grep -q "Linux Mint 22" /run/o4 && grep -q "Fedora Linux 42" /run/o4 && grep -q "FREE ROOM" /run/o4'
t "every key and all of STUMF's data is listed first" 'grep -q "WHAT COMES ALONG" /run/o4 && grep -q "Groq key" /run/o4 && ! grep -q "CAN.T BE READ" /run/o4'
t "no key is on the screen" '! grep -q "gsk_not\|value-of" /run/o4'
t "it finished" 'grep -q "^DONE" /run/o4'
mkdir -p /mnt/t; mount -o subvolid=5 $d /mnt/t
t "the old systems are still there" 'grep -q Fedora /mnt/t/root/usr/lib/os-release && [ -d /mnt/t/root00/usr ] && blkid -L mint'
t "STUMF OS is on the drive with what was confirmed" '[ -f /mnt/t/stumfos/var/lib/stumf-os/space.json ] && ls /mnt/t/stumfos/sys/'
t "the stick itself is whole" 'cd /run/initramfs/live && sha256sum --quiet -c SHA256SUMS'
cat /mnt/t/stumfos/var/lib/stumf-os/space.json | head -c 1500 | tee -a $L; umount /mnt/t
finish
