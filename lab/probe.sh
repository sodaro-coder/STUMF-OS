. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 5
cp /run/lab/{unit,daemon,sudo_shim,security,policy}.py /usr/lib/stumf-os/stumfos/; restorecon -F /usr/lib/stumf-os/stumfos/*.py; systemctl restart stumf-osd; sleep 2
semodule -X 400 -i /run/lab/box.cil 2>&1 | tail -3 | tee -a $L
avc() { journalctl -b --no-pager -o cat | grep -a "^AVC.*denied" | sed 's/pid=[0-9]* //; s/ino=[0-9]*//; s/comm="[^"]*"//' | sort | uniq -c | sort -rn | head -14 | while read -r l; do say "  A $l"; done; }
setenforce 0; say "=== $(getenforce)"; . /run/lab/box.sh; avc
setenforce 1; say "=== $(getenforce)"; . /run/lab/box.sh
finish
