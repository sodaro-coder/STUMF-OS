#!/bin/bash
# Inside the guest, started from the stick: is this a working STUMF OS?
FIRST=keep; . /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90 && ok "the login service is up" || bad "the login service is up"
wait_for 'pgrep -u stumf labwc' 90 && ok "the desktop session started" || bad "the desktop session started"
# the first start: it reads the PC, says its line, and asks whose PC it is unless that is known (stumfos/first.py). Then Escape, and the desktop has to come
mode=$(as stumf-os device mode)
wait_for 'as systemctl --user show -p ActiveState --value stumf-first.service | grep -q activating' 40 && ok "the first start is on the screen" || bad "the first start is on the screen"
sleep 3; say "@@shot first-reading"
wait_for 'grep -q "said.: .2" /run/stumf-os/device.json' 40 && ok "it said its line and wrote down that it did" || bad "it said its line and wrote down that it did"
sleep 3; say "@@shot first-line"; stumf-os device | tail -2 | tee -a "$L"
sleep 7; [ -n "$mode" ] || say "@@shot first-question"; sleep 1; [ "$mode" != guest ] || { say "@@keys ret"; sleep 3; say "@@shot first-guest"; sleep 1; }; say "@@keys esc"; sleep 1; say "@@keys esc"
wait_for 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service' 90 && ok "and the desktop comes after it" || bad "and the desktop comes after it"
# somebody else's PC (startup menu: "This PC is somebody else's", or `stumf-os device guest`): its own plain desktop, and nothing of STUMF's program
guest() {
  wait_for 'pgrep -u stumf -f "[s]tumfos.plain"' 60 && ok "somebody else's PC has its own desktop" || bad "somebody else's PC has its own desktop"
  sleep 5; say "@@shot guest-desktop"; sleep 2
  t "it knows whose it is, and STUMF would call it by a name of its own" '[ "$(as stumf-os device mode)" = guest ] && grep -qE "STUMF OS (PC|laptop) [0-9a-f]{8}" /run/stumf-os/device.json'
  t "nothing of STUMF's program or sign-in is on it" '! ls -d /home/stumf/stumf /home/stumf/.stumf /home/stumf/.local/share/stumf-home /home/stumf/.config/stumf-node 2>/dev/null | grep . && ! as systemctl --user is-active stumf stumf-home stumf-home-helper'
  t "it didn't fall back to the plainest desktop" 'as systemctl --user is-active stumf-desktop.service && ! as systemctl --user is-active stumf-desktop-basic.service'
  t "the Windows key opens its programs" 'as stumf-os desk home'; sleep 3; say "@@shot guest-apps"; sleep 2; say "@@keys esc"; sleep 1
  t "Settings opens as a window, with the key for it" 'as stumf-os desk page ossettings && sleep 4 && as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -q "^stumf-settings"'; say "@@shot guest-settings"; sleep 2
  t "so do its files" 'as stumf-os desk page files && sleep 8 && as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi "^pcmanfm"'; say "@@shot guest-files"; sleep 2; pkill -x pcmanfm-qt
  t "programs can say something" 'as notify-send -a Test "Hello" "This is a test"'; sleep 1; say "@@shot guest-note"; sleep 1
  t "the way to somebody's own STUMF isn't in its list of programs" '! as stumf-os apps | grep -q "stumf-home"'
}
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'
t "the admin helper answers" 'stumf-os status --json | grep -q "\"ok\": true"'
t "more than half of the memory may hold new files" '[ $(df --output=size -k / | tail -1) -gt $(awk "/MemTotal/{print int(\$2/2)}" /proc/meminfo) ]'
t "a closed laptop sleeps only on its battery" 'systemd-analyze cat-config systemd/logind.conf | grep -q "^HandleLidSwitchExternalPower=ignore"'
t "SELinux is enforcing" '[ "$(getenforce)" = Enforcing ]'
t "the network service runs" 'nmcli -t -f STATE general | grep -q connected'
t "the internet is reachable" 'curl -fsS -m 20 -o /dev/null https://fedoraproject.org'
t "tailscale's service runs and isn't signed in" 'systemctl is-active tailscaled && ! tailscale status >/dev/null 2>&1'
wait_for 'as wpctl status | grep -q Audio' 30 && ok "the sound service answers" || bad "the sound service answers"
sleep 3; as python3 -I -c 'import sys; sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import hardware as h, pcsound as p
for x in p.sockets(h._sh,"speaker"): p.test(h._sh,"speaker",x["id"]); assert [y["id"] for y in p.sockets(h._sh,"speaker") if y["on"]]==[x["id"]]; print(x["name"])
print("MIC",[p.test(h._sh,"mic",x["id"])["text"] for x in p.sockets(h._sh,"mic")])' >/tmp/snd 2>&1
t "every way out for sound can be picked and tested" 'grep -q "^MIC" /tmp/snd || { cat /tmp/snd; false; }'
t "a new speaker can be heard: 60%" 'as wpctl get-volume @DEFAULT_AUDIO_SINK@ | grep -q "0.60"'
t "the firewall is on" 'systemctl is-active firewalld'
t "its rules can be read by the owner and only changed with the password" 'as timeout 20 firewall-cmd --list-all | grep -q "services:" && as timeout 20 firewall-cmd --get-default-zone && as timeout 20 firewall-cmd --get-active-zones && ! as timeout 20 firewall-cmd --add-port=9999/tcp </dev/null && ! firewall-cmd --query-port=9999/tcp'
t "nothing answers the home network by surprise" 'x=$(ss -H -tlnp | awk "{print \$4}" | grep -vE "^(127\.|\[::1\]|100\.|\[fd7a)|%lo"); echo "$x"; [ -z "$x" ]'
t "locked keys can be opened here" 'python3 -I -c "from cryptography.hazmat.primitives.ciphers.aead import AESGCM"'
t "the small AI's program starts on this processor" '/usr/libexec/stumf-os/llama-server --version 2>&1 | grep -q version'
as env WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 HOME=/home/stumf stumf-os record; sleep 6; as env WAYLAND_DISPLAY=wayland-0 HOME=/home/stumf stumf-os record; sleep 2
t "the screen can be recorded" 'f=$(ls /home/stumf/Videos/*.webm | head -1); [ $(stat -c %s "$f") -gt 5000 ] && ffprobe -v error -show_entries stream=codec_name "$f" | grep -q vp8'
as sh -c 'mkdir -p ~/.config/stumf-os; printf "[general]\ntemp-day=6500\ntemp-night=3800\nfade=0\ndawn-time=7:00\ndusk-time=20:00\nadjustment-method=wayland\n" >~/.config/stumf-os/night.ini; systemctl --user start stumf-os-night'; sleep 3
t "the night light runs" 'as systemctl --user is-active stumf-os-night'; as sh -c 'systemctl --user stop stumf-os-night; rm ~/.config/stumf-os/night.ini'
t "apps can be found on Flathub" 'as sh -c "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo && timeout 200 flatpak search --user --columns=application LibreOffice" | grep -q org.libreoffice.LibreOffice'
sleep 3
if [ "$mode" = guest ]; then guest; finish; exit; fi
say "@@shot live-desktop"; sleep 2
t "a desktop is on the screen" 'as systemctl --user is-active stumf-desktop.service || as systemctl --user is-active stumf-desktop-basic.service'
if grep -q '"v3": true' /etc/stumf-os/install.json; then          # the Ventoy stick with STUMF's zip on it, in a PC whose clock Windows keeps in New York's time
t "STUMF's zip on the stick was loaded" 'as systemctl --user is-active stumf && ls /home/stumf/stumf/STUMF.v2/launcher.py'
t "the time zone is the one STUMF names" '[ "$(readlink -f /etc/localtime)" = /usr/share/zoneinfo/America/New_York ]'
t "the clock was right before the network came" 'python3 -c "
import json,time;u=float(open(\"/proc/uptime\").read().split()[0]);L=[json.loads(x) for x in open(\"/var/lib/stumf-os/history.jsonl\")]
t=[x[\"t\"] for x in L if x[\"title\"].startswith(\"Started from\")][0];d=t-(time.time()-u);print(d);assert -30<d<300"'
t "and is right now" 'python3 -c "
import time,email.utils as e,urllib.request as r
L=[]
for u in (\"https://api.github.com/\",\"https://fedoraproject.org/?\"+str(time.time()),\"https://dl.flathub.org/\"):      # one of them may answer from a copy it kept
    try: h=r.urlopen(u,timeout=20).headers;L.append(e.parsedate_to_datetime(h[\"Date\"]).timestamp()+int(h.get(\"Age\") or 0)-time.time())
    except (OSError,ValueError) as x: print(u,x)
print(L);assert L and min(map(abs,L))<90"'            # GitHub's own computers are up to a minute off; an hour's mistake (Windows' clock) is what this looks for
t "the PC's own clock still shows Windows' time" 'python3 -c "
import subprocess,time;t=open(\"/sys/class/rtc/rtc0/since_epoch\").read();d=time.time()-int(t);print(d);assert abs(d-18000)<60"'
else
t "the plain desktop says why STUMF isn't loaded" 'grep -q "zip isn.t on the stick" /run/stumf-os/live-v3.json'
t "STUMF is loaded when his zip comes later" 'as mkdir -p /home/stumf/Downloads && as python3 -c "import zipfile;z=zipfile.ZipFile(\"/home/stumf/Downloads/STUMF.v2-MAIN-BRANCH.zip\",\"w\");[z.writestr(\"S/\"+n,\"import time;time.sleep(9999)\") for n in (\"stumf.py\",\"launcher.py\")]" && as env PYTHONPATH=/usr/lib/stumf-os python3 -c "from stumfos import daemon as d;print(d.ask(\"load\",timeout=200))" | grep -q "True" && sleep 3 && as systemctl --user is-active stumf && ls /home/stumf/stumf/STUMF.v2/launcher.py'
fi
t "the PC's own clock is only read" '! grep -q "^rtcsync" /etc/chrony.conf && systemctl is-active chronyd'
t "his logs can be read" 'as journalctl -b -q -o cat _SYSTEMD_USER_UNIT=stumf-desktop.service + USER_UNIT=stumf-desktop.service | grep -q .'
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
plain=$(python3 -I /run/report.py 2>/dev/null | grep -c "Ventoy: False")      # a stick written straight from the .iso can only be read
[ "$plain$(findmnt -no FSTYPE /run/initramfs/live)" = 1iso9660 ] || t "the hardware report is written on the stick" 'stumf-os hardware-auto --short >/dev/null && python3 -I /run/report.py | grep -q "HARDWARE REPORT"'
python3 -I /run/report.py 2>/dev/null | tee -a "$L"
t "the stick is known, so nothing is ever installed on it" 'python3 -I /run/report.py | grep -q "the stick is /dev/sd"'
printf '1\n' | stumf-os install-pc >/run/i 2>&1; t "nothing is installed without a name, a password and the typed word" 'grep -q "Nothing was changed" /run/i && ! grep -q "^DONE" /run/i && ! lsblk -dnpo NAME,RO,TRAN | grep -v "usb\|zram\|loop\|sr" | grep -q "^/dev/sda *0"'; tail -3 /run/i | tee -a "$L"
knobs() { cat /proc/sys/vm/{swappiness,vfs_cache_pressure,dirty_bytes,dirty_ratio} /proc/sys/net/ipv4/tcp_congestion_control /sys/kernel/mm/transparent_hugepage/enabled /sys/block/sd?/queue/{scheduler,read_ahead_kb} 2>/dev/null; }
knobs >/run/k0; stumf-os tune max | tee -a "$L"; knobs >/run/k1; stumf-os tune normal | tee -a "$L"; knobs >/run/k2
t "PC Doctor's MAX changes the PC's settings" '! cmp -s /run/k0 /run/k1'; t "and Normal puts every one of them back" 'diff /run/k0 /run/k2'
# the programs that came with the system: one family with STUMF's windows. A window that opens white (its colors weren't found) fails; the pictures are for looking at
show() { as env WAYLAND_DISPLAY=wayland-0 stumf-os open "$2" ${3:+"$3"}; wait_for "as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi '^$2'" 40; local r=$?; sleep 4; say "@@shot $1"; sleep 3; return $r; }
white() { as env WAYLAND_DISPLAY=wayland-0 grim -t ppm /home/stumf/look.ppm; python3 -I -c 'd=open("/home/stumf/look.ppm","rb").read()[20:];n=len(d)//3000;w=sum(min(d[i*3000:i*3000+3])>190 for i in range(n));print("light:",100*w//n,"%");raise SystemExit(100*w>8*n)'; }
t "the system's programs are told to wear STUMF's colors" 'as gsettings get org.gnome.desktop.interface gtk-theme | grep Stumf && as systemctl --user show-environment | grep "^QT_QPA_PLATFORMTHEME=gtk3" && [ ! -e /usr/lib/stumf-os/qt/PySide6/Qt/plugins/platformthemes/libqgtk3.so ]'
pkill -x foot
for x in "editor featherpad /etc/os-release" "pictures lximage-qt /usr/share/stumf-os/login/background.jpg" "files pcmanfm-qt /usr/share"; do
  show $x && ok "it opens as a window: ${x%% *}" || bad "it opens as a window: ${x%% *}"
  white | tee -a "$L"; [ "${PIPESTATUS[0]}" = 0 ] && ok "and is dark: ${x%% *}" || bad "and is dark: ${x%% *}"
  pkill -x "$(echo $x | cut -d' ' -f2)"; sleep 1
done
show browser chromium-browser; pkill -f '[c]hromium-browser'; sleep 2          # only a picture: a test machine has no graphics chip for it
# the same for the player of films and music, with a line about each way it was started, so a crash can be told from its settings (124: it was still running)
show player mpv; pkill -x mpv
for o in "" --no-config --vo=wlshm "--no-config --vo=gpu"; do as env WAYLAND_DISPLAY=wayland-0 timeout 6 mpv --idle --force-window $o >/run/mpv.log 2>&1; say "mpv ${o:-as it comes}: $? $(grep -v '^ *$' /run/mpv.log | tail -2 | tr '\n' ' ' | cut -c1-200)"; done
coredumpctl info mpv 2>/dev/null | grep -A9 'Signal:\|Stack trace' | grep 'Signal:\|#[0-6] ' | head -8 | tee -a "$L"
. /run/lab/box.sh
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-install-pc; sleep 15
t "the installer opens as a window" "as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -q stumf-install-pc"; say "@@shot installer"; sleep 3; pkill -f '[s]tumf-os setup'
t "DrabScan reads a folder and finds a file in it" 'as sh -c "mkdir -p ~/Videos/trip; head -c 3000000 /dev/zero >~/Videos/trip/beach.mp4; drabscan scan ~ && drabscan find beach" | grep -q trip/beach.mp4'
as env WAYLAND_DISPLAY=wayland-0 stumf-os open io.github.drabsnarg.drabscan; sleep 12
t "DrabScan opens as a window" "as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi drabscan"; say "@@shot drabscan"; sleep 3; pkill -x drabscan-window
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-home
wait_for 'tailscale status --json | grep -q "AuthURL.*https://login.tailscale.com/"' 60 && ok "Tailscale gives this laptop its sign-in, on the owner's button" || bad "Tailscale gives this laptop its sign-in, on the owner's button"
sleep 5; t "the way to his STUMF opens as a window" "as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -q stumf-home"; say "@@shot connect"; sleep 3; pkill -f '[s]tumf-os setup'; pkill -f '[s]tumf-os home'; sleep 3
t "Tailscale keeps its keys in memory on the stick" 'pgrep -af tailscaled | grep -q state=mem: && systemctl is-active tailscaled'
as stumf-os device guest | tee -a "$L"; guest                       # the same PC, given to somebody else: what was loaded has to be gone
systemd-analyze time | tee -a "$L"; free -m | tee -a "$L"
say "failed: $(systemctl --failed --no-legend --plain | tr '\n' ';')"
as journalctl --user -b --no-pager -p warning | tail -25
journalctl -b --no-pager -p err | grep -v 'Bluetooth\|kvm\|RAPL' | tail -25
finish
