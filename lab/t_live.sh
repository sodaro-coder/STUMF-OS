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
t "the small AI's program starts on this processor" '/usr/libexec/stumf-os/llama-server --version 2>&1 | grep -q version'
as env WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 HOME=/home/stumf stumf-os record; sleep 6; as env WAYLAND_DISPLAY=wayland-0 HOME=/home/stumf stumf-os record; sleep 2
t "the screen can be recorded" 'f=$(ls /home/stumf/Videos/*.webm | head -1); [ $(stat -c %s "$f") -gt 5000 ] && ffprobe -v error -show_entries stream=codec_name "$f" | grep -q vp8'
as sh -c 'mkdir -p ~/.config/stumf-os; printf "[general]\ntemp-day=6500\ntemp-night=3800\nfade=0\ndawn-time=7:00\ndusk-time=20:00\nadjustment-method=wayland\n" >~/.config/stumf-os/night.ini; systemctl --user start stumf-os-night'; sleep 3
t "the night light runs" 'as systemctl --user is-active stumf-os-night'; as sh -c 'systemctl --user stop stumf-os-night; rm ~/.config/stumf-os/night.ini'
t "apps can be found on Flathub" 'as sh -c "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo && timeout 200 flatpak search --user --columns=application LibreOffice" | grep -q org.libreoffice.LibreOffice'
sleep 3
say "@@shot live-desktop"; sleep 2
t "a desktop is on the screen" 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service'
t "the plain desktop says why STUMF isn't loaded" 'grep -q "zip isn.t on the stick" /run/stumf-os/live-v3.json'
t "his logs can be read" 'as journalctl --user -b -q -n 3 | grep -q .'
t "STUMF is loaded when his zip comes later" 'as mkdir -p /home/stumf/Downloads && as python3 -c "import zipfile;z=zipfile.ZipFile(\"/home/stumf/Downloads/STUMF.v2-MAIN-BRANCH.zip\",\"w\");[z.writestr(\"S/\"+n,\"import time;time.sleep(9999)\") for n in (\"stumf.py\",\"launcher.py\")]" && as env PYTHONPATH=/usr/lib/stumf-os python3 -c "from stumfos import daemon as d;print(d.ask(\"load\",timeout=200))" | grep -q "True" && sleep 3 && as systemctl --user is-active stumf && ls /home/stumf/stumf/STUMF.v2/launcher.py'
t "the browser opens a page" 'as env HOME=/home/stumf timeout 90 chromium-browser --headless=new --dump-dom "data:text/html,<p id=x>hello-from-page</p>" 2>/dev/null | grep -q hello-from-page'
t "a terminal opens as a window" 'as env WAYLAND_DISPLAY=wayland-0 stumf-os open terminal && sleep 6 && as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi foot'
say "@@shot live-terminal"; sleep 2
for d in $(lsblk -dnpo NAME,TYPE,TRAN | awk '$2=="disk" && $3!="usb" && $1!~/zram|loop|vda/ {print $1}'); do t "the PC's own drive $d is locked" "[ \$(blockdev --getro $d) = 1 ]"; done
cat >/run/report.py <<'P'
import sys;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import live
print("the stick is", live.stick_drive(), "| Ventoy:", live.by_ventoy(), "| on the PC:", live.pc())
with live.stick_files() as d: print((d/"STUMF-OS-REPORT.txt").read_text())
P
t "the hardware report is written on the stick" 'stumf-os hardware-auto --short >/dev/null && python3 -I /run/report.py | grep -q "HARDWARE REPORT"'
python3 -I /run/report.py | tee -a "$L"
t "the stick is known, so nothing is ever installed on it" 'python3 -I /run/report.py | grep -q "the stick is /dev/sd"'
printf '1\n' | stumf-os install-pc >/run/i 2>&1; t "a PC without his STUMF isn't offered an install" 'grep -q "isn.t on this PC, so STUMF OS isn.t installed here" /run/i'; tail -3 /run/i | tee -a "$L"
systemd-analyze time | tee -a "$L"; free -m | tee -a "$L"
say "failed: $(systemctl --failed --no-legend --plain | tr '\n' ';')"
as journalctl --user -b --no-pager -p warning | tail -25
journalctl -b --no-pager -p err | grep -v 'Bluetooth\|kvm\|RAPL' | tail -25
finish
