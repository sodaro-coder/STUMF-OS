. /run/lab/slib.sh
o=$(cat $S/version.old); n=$(python3 -c 'import json;print(json.load(open("/usr/lib/stumf-os/deployment.json"))["version"])'); echo "$o -> $n" | tee -a $L
t "the new system runs" "[ $o != $n ] && grep -q stumfos=$n /proc/cmdline"
t "a password changed after it was built came along" 'echo "battery staple" | setpriv --reuid=tester --regid=tester --init-groups sudo -k -S -p "" true'
stumf_up 200 && ok "STUMF runs on it" || bad "STUMF runs on it"
wait_for 'systemctl show stumf-os-check -p ActiveState | grep -q "inactive\|failed"' 500; stumf-os health | grep -A3 '"ok": false' | head -20 | tee -a $L
mkdir -p /run/b; mount /dev/sda2 /run/b; t "it became the good one, the old one is kept" "tr -d '#' </run/b/grub2/stumf-os.env | tee /dev/stderr | grep -q stumf_good=$n && tr -d '#' </run/b/grub2/stumf-os.env | grep -q stumf_prev=$o"; umount /run/b
echo $n >$S/version.good; his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"
finish
