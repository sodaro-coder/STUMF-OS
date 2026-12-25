. /run/lab/slib.sh
t "this is STUMF OS" 'grep -q stumfos= /proc/cmdline'
t "it started by itself as a test, without picking" "[ ! -f $S/picked-before ]"
wait_for 'systemctl is-active greetd' 120; sleep 6; say "@@shot login"; sleep 2
t "the owner's account came along with its number and groups" 'id tester | grep -q "uid=1000" && id tester | grep -q wheel && id tester | grep -q stumf-owner'
t "his password works, and a wrong one doesn't" 'echo "correct horse" | setpriv --reuid=tester --regid=tester --init-groups sudo -k -S -p "" true && ! echo wrong | setpriv --reuid=tester --regid=tester --init-groups sudo -k -S -p "" true'
t "root can't log in with a password" 'grep -q "^root:!" /etc/shadow'
his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"
stumf_up 200 && ok "STUMF runs by himself before anybody logs in" || bad "STUMF runs by himself before anybody logs in"
t "it's the same STUMF with the same memory" 'grep -c . /home/tester/.stumf/starts.log | grep -qv "^0" && grep -q stumfos /home/tester/.stumf/starts.log'
t "Tailscale has the same name" 'grep -q same-name-everywhere /var/lib/tailscale/tailscaled.state && systemctl is-active tailscaled'
t "Wi-Fi is known" 'nmcli -t -f NAME connection | grep -qx HomeWifi'
t "time zone and name" '[ "$(uname -n)" = oldbox ] && [ "$(readlink -f /etc/localtime)" = /usr/share/zoneinfo/America/New_York ]'
t "every new file has its protection label, also those the old Fedora didn't know" '[ ! -e /etc/stumf-os/labels-later ] && o=$(restorecon -nRv /usr /var/lib/containers) && echo "$o" | head -3 >&2 && [ -z "$o" ]'
t "the system files are locked" '! touch /usr/x 2>/dev/null && ! touch /usr/lib/stumf-os/x 2>/dev/null'
t "SELinux is enforcing" '[ "$(getenforce)" = Enforcing ]'
wait_for 'grep -q "stumf_good=f" <(stumf-os status --json; mount LABEL=fedora -o subvolid=5 /mnt 2>/dev/null; cat /mnt/root/../stumfos/state.json 2>/dev/null)' 5
wait_for '! systemctl is-active stumf-os-check || systemctl show stumf-os-check -p ActiveState | grep -q "inactive\|failed"' 500
stumf-os health | tee -a $L | grep -q '"ok": true' && ok "every start check passed" || bad "every start check passed"
wait_for '[ -f /var/lib/stumf-os/carry-result.json ]' 120; stumf-os carry | tee -a $L; t "every key and all of STUMF's data came along, checked one by one" 'stumf-os carry'
t "a file of STUMF's outside the home folder came along and he can use it" 'as cat /home/tester/.stumf/voice.onnx | grep -qx "a voice" && [ -L /opt/stumf-voice/voice.onnx ]'
t "and no value was written down" '! grep -q "value-of" /var/lib/stumf-os/carry.json /var/lib/stumf-os/carry-result.json && [ $(stat -c %a /var/lib/stumf-os/carry.json) = 600 ]'
journalctl -u greetd --no-pager | tail -5 | tee -a $L; say "@@type correct horse"; sleep 4; say "@@shot typed"; sleep 1; say "@@keys ret"
wait_for 'pgrep -u tester labwc' 60 && ok "he can log in on the screen" || bad "he can log in on the screen"
journalctl -u greetd --no-pager | tail -12 | tee -a $L; sleep 12; say "@@shot desktop"; sleep 2
t "the login screen is really gone, and lets go of the displays" '! pgrep -u greetd -x labwc'
t "a desktop is up" 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service'
. /run/lab/admin.sh 2>/dev/null || true
mkdir -p /run/b; mount /dev/sda2 /run/b; cat /run/b/grub2/stumf-os.env | tr -d '#' | tee -a $L; t "it's the good version now" 'tr -d "#" </run/b/grub2/stumf-os.env | grep -q "^stumf_good=f"'; umount /run/b
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'; systemctl --failed --no-legend --plain | tee -a $L
systemd-analyze time | tee -a $L; free -m | tee -a $L; journalctl -b -p err --no-pager | tail -20
finish
