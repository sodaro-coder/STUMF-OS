. /run/lab/lib.sh
export HOME=/root
[ -d /home/tester ] && OWNER=tester; export OWNER
S=/home/tester/.lab; mkdir -p $S         # what one start wants the next to know (in the home folder, which both systems share)
inos() { grep -q ' stumfos=' /proc/cmdline; }
IMG() { mkdir -p /run/stick; mountpoint -q /run/stick || mount -o ro /dev/disk/by-label/STUMF-USB /run/stick; echo /run/stick/LiveOS/rootfs.img; }
INST() { mkdir -p /run/imgm; mountpoint -q /run/imgm || mount -o ro,loop "$(IMG)" /run/imgm; echo /run/imgm/usr/lib/stumf-os/installer/install.py; }
# everything of Fedora's that must stay the same: the partitions, every file in /etc, /usr and /boot (our own names left out), the subvolumes
prints() { sfdisk -d /dev/sda; blkid /dev/sda1 /dev/sda2 /dev/sda3 | sort; (cd / && find etc boot usr/bin usr/lib/systemd -xdev -type f ! -path '*/stumf-os*' ! -name custom.cfg ! -name grubenv ! -path 'etc/lvm/*' ! -name '*.lock' ! -name resolv.conf ! -path 'etc/tailscale*' -print0 | sort -z | xargs -0 sha256sum); (cd /boot && find . -type f ! -name 'stumf-os*' ! -name custom.cfg ! -name grubenv -print0 | sort -z | xargs -0 sha256sum); }
his() { (cd /home/tester && sha256sum Documents/* .stumf/config.json); }
stumf_up() { wait_for 'curl -fsS -m 3 localhost:8888/api/auth/status' "${1:-90}"; }
next() { systemctl --no-block reboot; }
if [ -n "${WANT:-}" ] && [ "$WANT" = stumfos ] && ! inos; then     # this part of the story is about STUMF OS: pick it, like he would on the menu
  if [ -f $S/picked ]; then bad "STUMF OS started when it was picked"; rm -f $S/picked; finish; exit; fi
  touch $S/picked; top=/run/t; mkdir -p $top; grub2-editenv /boot/grub2/stumf-os.env set stumf_next=stumf 2>/dev/null; sync; systemctl reboot; sleep 600
fi
rm -f $S/picked
