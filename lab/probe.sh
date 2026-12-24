. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 5
cp /run/lab/{unit,daemon,sudo_shim,security}.py /usr/lib/stumf-os/stumfos/; restorecon -F /usr/lib/stumf-os/stumfos/*.py; systemctl restart stumf-osd; sleep 2
semodule -X 400 -i /run/lab/box.cil 2>&1 | tail -3 | tee -a $L
. /run/lab/box.sh
stumf-os security 2>&1 | grep -i -A3 "box" | head -20 | tee -a $L
journalctl -b --no-pager -o cat | grep -a "avc.*denied" | sort | uniq -c | sort -rn | head -12 | while read -r l; do say "  A $l"; done
finish
