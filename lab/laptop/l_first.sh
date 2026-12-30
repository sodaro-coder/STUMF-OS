. /run/lab/llib.sh
t "the laptop starts STUMF OS by itself, without the stick" 'grep -q stumfos= /proc/cmdline && [ ! -d /run/initramfs/live ]'
login "good word" && ok "he can log in on the screen with the name and password he chose" || bad "he can log in on the screen with the name and password he chose"
t "his account has the rights of an owner" 'id aj-test | grep -q "uid=1000" && id aj-test | grep -q wheel && id aj-test | grep -q stumf-owner && echo "good word" | setpriv --reuid=aj-test --regid=aj-test --init-groups sudo -k -S -p "" true && ! echo wrong | setpriv --reuid=aj-test --regid=aj-test --init-groups sudo -k -S -p "" true'
t "root can't log in with a password" 'grep -q "^root:!" /etc/shadow'
t "his Wi-Fi came along from the stick" 'nmcli -t -f NAME connection | grep -qx HomeWifi && ! grep -rq permissions=user /etc/NetworkManager/system-connections'
# his STUMF on the stick names the zone; without one the network does, and the test computer may stand anywhere
zone=$(python3 -I -c 'import sys;sys.path.insert(0,"/usr/lib/stumf-os");from stumfos import live;print(live.network_zone())'); export zone; now=$(readlink -f /etc/localtime); say "zone: $now, the network says $zone"
t "time zone and clock" '{ [ "$(readlink -f /etc/localtime)" = /usr/share/zoneinfo/America/New_York ] || [ -n "$zone" -a "$(readlink -f /etc/localtime)" = "/usr/share/zoneinfo/$zone" ]; } && [ "$(timedatectl show -p LocalRTC --value)" = no ]'
checked; stumf-os health | tee -a $L | grep -q '"ok": true' && ok "every start check passed" || bad "every start check passed"
t "the home folder and the settings are on the laptop's drive" 'findmnt -no FSROOT /home | grep -qx /home && findmnt -no FSROOT /var | grep -qx /stumfos/var'
t "the system files are locked, and SELinux is enforcing" '! touch /usr/x 2>/dev/null && [ "$(getenforce)" = Enforcing ]'
t "every file has its protection label" 'o=$(restorecon -nRv /usr /etc /home 2>/dev/null | grep -v "stumf-home\|\.cache\|resolv.conf"); echo "$o" | head -5 >&2; [ -z "$o" ]'
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'; systemctl --failed --no-legend --plain | tee -a $L
sleep 20; say "@@shot desktop"; sleep 2; t "a desktop is up" 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service'
t "his way to his STUMF is on it, the installer isn't" 'as stumf-os apps | grep -q stumf-home && ! as stumf-os apps | grep -q stumf-install-pc'
t "an undo point of his home folder works" 'stumf-os snapshot'
t "nothing offers an older Fedora" 'stumf-os status --json | grep -q "\"only\": true"'
systemd-analyze time | tee -a $L; free -m | tee -a $L; df -h / /home | tee -a $L; journalctl -b -p err --no-pager | tail -20 | tee -a $L
finish
