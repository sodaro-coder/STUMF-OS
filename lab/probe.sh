. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90; sleep 5
truncate -s 600M /run/d.img; mkfs.btrfs -q -f /run/d.img; l=$(losetup -f --show /run/d.img); mkdir -p /run/a /run/b2; mount -o max_inline=0 $l /run/a; btrfs -q subvolume create /run/a/home; head -c 9000 /dev/zero | tr '\0' a >/run/a/home/f; sync
g=$(filefrag -v -b4096 /run/a/home/f | awk '$1=="0:"{print $4}' | tr -d .:); p=$(btrfs-map-logical -l $((g*4096)) -b 4096 $l | sed -n 's/.*physical \([0-9]*\).*/\1/p' | head -1); echo "place $g $p"; umount /run/a
printf 9 | dd of=$l bs=1 seek=$((p+6)) conv=notrunc,fsync 2>/dev/null; blockdev --flushbufs $l; blockdev --setro $l; echo 3 >/proc/sys/vm/drop_caches
u=$(blkid -s UUID -o value $l)
one() { mount -o "$1" "$2" /run/b2; echo "[$1] $2 rc $?"; grep b2 /proc/mounts; findmnt -n -o OPTIONS,FS-OPTIONS /run/b2; cat /run/b2/f /run/b2/home/f 2>&1 | head -c 90; echo; umount /run/b2; }
one ro,subvol=home,rescue=nologreplay,rescue=ignoredatacsums UUID=$u
one ro,subvol=home,rescue=ignoredatacsums $l
one ro,rescue=ignoredatacsums $l
one ro,rescue=idatacsums $l
one ro,subvol=home,rescue=nologreplay $l
one ro,subvol=home,rescue=nologreplay,rescue=ignoredatacsums $l
dmesg | grep -i btrfs | tail -30; ls /sys/fs/btrfs; mount --version
echo "@@done ok"
