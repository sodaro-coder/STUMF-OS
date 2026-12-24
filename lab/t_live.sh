#!/bin/bash
# Inside the guest, started from the stick: is this a working STUMF OS?
. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90 && ok "the login service is up" || bad "the login service is up"
wait_for 'pgrep -u stumf labwc' 90 && ok "the desktop session started" || bad "the desktop session started"
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'
t "the admin helper answers" 'stumf-os status --json | grep -q "\"ok\": true"'
t "SELinux is enforcing" '[ "$(getenforce)" = Enforcing ]'
t "the network service runs" 'nmcli -t -f STATE general | grep -q connected'
t "the internet is reachable" 'curl -fsS -m 20 -o /dev/null https://fedoraproject.org'
t "tailscale's service runs and isn't signed in" 'systemctl is-active tailscaled && ! tailscale status >/dev/null 2>&1'
wait_for 'as wpctl status | grep -q Audio' 30 && ok "the sound service answers" || bad "the sound service answers"
t "the firewall is on" 'systemctl is-active firewalld'
sleep 8
say "@@shot live-desktop"; sleep 2
t "a desktop is on the screen" 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service'
t "the browser opens a page" 'as env HOME=/home/stumf timeout 90 chromium-browser --headless=new --dump-dom "data:text/html,<p id=x>hello-from-page</p>" 2>/dev/null | grep -q hello-from-page'
t "a terminal opens as a window" 'as env WAYLAND_DISPLAY=wayland-0 stumf-os open terminal && sleep 6 && as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi foot'
say "@@shot live-terminal"; sleep 2
for d in $(lsblk -dnpo NAME,TYPE,TRAN | awk '$2=="disk" && $3!="usb" && $1!~/zram|loop|vda/ {print $1}'); do t "the PC's own drive $d is locked" "[ \$(blockdev --getro $d) = 1 ]"; done
t "the hardware report is written on the stick" 'stumf-os hardware-auto --short >/dev/null && grep -q "HARDWARE REPORT" /run/initramfs/live/STUMF-OS-REPORT.txt'
cat /run/initramfs/live/STUMF-OS-REPORT.txt | tee -a "$L"
systemd-analyze time | tee -a "$L"; free -m | tee -a "$L"
say "failed: $(systemctl --failed --no-legend --plain | tr '\n' ';')"
as journalctl --user -b --no-pager -p warning | tail -25
journalctl -b --no-pager -p err | grep -v 'Bluetooth\|kvm\|RAPL' | tail -25
finish
