# On the stick, with the owner's PC on a tailnet beside it (lab/home_net.sh): his real STUMF on this laptop, through the window he uses
. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 90; H=http://10.0.2.2:18999
if [ -e /run/lab/home.py ]; then          # an older system gets the new files first
  cp /run/lab/{home,home_ui,setup_ui,apps,cli,common,device}.py /usr/lib/stumf-os/stumfos/; cp /run/lab/stumf-home*.service /usr/lib/systemd/user/; cp /run/lab/stumf-home.desktop /usr/share/applications/
  restorecon -R /usr/lib/stumf-os /usr/lib/systemd/user /usr/share/applications; as systemctl --user daemon-reload
fi
sleep 15; curl -fsS $H/ca >/etc/pki/ca-trust/source/anchors/home.crt && update-ca-trust; echo '{"tailscale_server": "http://10.0.2.2:18080"}' >/etc/stumf-os/settings.json
if grep -q '"v3": true' /etc/stumf-os/install.json; then v3=1; t "the stick's own STUMF runs first" 'as systemctl --user is-active stumf'; else v3=; fi
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-home
url() { tailscale status --json | python3 -c 'import json,sys;print(json.load(sys.stdin).get("AuthURL") or "")'; }
export -f url
wait_for 'url | grep -q register' 60 && ok "the sign-in address is there" || bad "the sign-in address is there"
sleep 4; say "@@shot home1"; sleep 3; t "Tailscale keeps its keys in memory" 'pgrep -af tailscaled | grep -q state=mem:'
curl -fsS "$H/register/$(url)" >/dev/null
wait_for 'tailscale status --json | grep -q "\"BackendState\": \"Running\""' 30 && ok "the laptop is in the tailnet" || bad "the laptop is in the tailnet"
wait_for "curl -fsS $H/seen | grep -q api/ping" 40 && ok "STUMF was found there by himself" || bad "STUMF was found there by himself"; tailscale status | grep -v "^#\|^$" | tee -a $L; as stumf-os home look | tee -a $L; curl -sS -m 10 -o /dev/null -w "%{http_code}\n" https://beelink.home.test/api/ping 2>&1 | tee -a $L
sleep 3; say "@@type 24681357"; sleep 2; say "@@shot home2"; sleep 2; say "@@keys ret"
wait_for "curl -fsS $H/seen | grep -q auth/poll" 30 && ok "the passcode went to him, and the laptop waits for the phone" || bad "the passcode went to him, and the laptop waits for the phone"
sleep 2; say "@@shot home3"; sleep 3; curl -fsS $H/yes
wait_for 'as systemctl --user is-active stumf-home' 40 && ok "the door is open" || bad "the door is open"
sleep 4; say "@@shot home4"; sleep 2; say "@@keys ret"
t "every program on the laptop now talks to the STUMF at home" 'curl -fsS http://127.0.0.1:8888/api/health | grep -q "\"ok\": true" && [ "$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8888/api/chat -d "{}")" = 200 ]'
t "a website can't use the door" '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Origin: https://example.com" http://127.0.0.1:8888/api/chat -d "{}")" = 403 ]'
t "the door is on this laptop only" 'ss -ltn | grep -q "127.0.0.1:8888" && ! ss -ltn | grep -qE "(0.0.0.0|\*|\[::\]):8888"'
[ -z "$v3" ] || t "the stick's own STUMF is stopped: there is one" '! as systemctl --user is-active stumf'
t "the passcode is nowhere, and the sign-in only in memory" '! grep -rqs 24681357 /run/user/1000/stumf-home /home/stumf/.config && [ "$(stat -c %a /run/user/1000/stumf-home/at.json)" = 600 ] && [ "$(stat -f -c %T /run/user/1000)" = tmpfs ]'
wait_for 'as systemctl --user is-active stumf-home-helper' 20
curl -fsS "$H/do/id%20-un%3B%20stumf-os%20open%20terminal" | tee -a $L; echo | tee -a $L; sleep 6
t "STUMF at home opens a program on this laptop" 'as env WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list | grep -qi foot'; say "@@shot home5"; sleep 2; pkill -x foot
t "his helper here can't become root" "curl -fsS '$H/do/sudo%20id%20-u%202%3E%261' | grep -v '\"out\": \"0' | grep -qi 'privileges'"
t "STUMF at home isn't updated from here" 'curl -s http://127.0.0.1:8888/api/updater/apply -d "{}" | grep -q "his own PC"'
as stumf-os home | tee -a $L
as stumf-os home off; sleep 3
t "signed out: STUMF forgot the laptop, and Tailscale too" "curl -fsS $H/seen | grep -q api/devices/remove && ! tailscale status >/dev/null 2>&1 && [ ! -e /run/user/1000/stumf-home/at.json ] && [ ! -e /home/stumf/.config/stumf-node/node.json ]"
[ -z "$v3" ] || { wait_for 'as systemctl --user is-active stumf' 20 && ok "the stick's own STUMF is back" || bad "the stick's own STUMF is back"; }
sleep 12 | as timeout 9 stumf-os home --window >/dev/null; sleep 1
t "stopping at the sign-in leaves nothing behind" '! pgrep -af "[t]ailscale up" && ! pgrep -f "[h]ome --window"'
# once more, and then the laptop is simply switched off
cat >/run/again.py <<'P'
import json,subprocess,urllib.request as u
H="http://10.0.2.2:18999/"; get=lambda p:u.urlopen(H+p,timeout=30).read()
p=subprocess.Popen(["stumf-os","home","--window"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
for ln in p.stdout:
    if not ln.startswith("\x01"): continue
    d=json.loads(ln[1:]); print(str(d)[:120],flush=True)
    if d.get("kind")=="tail": get("register/"+d["url"])
    if d.get("kind")=="pass": p.stdin.write('"24681357"\n'); p.stdin.flush()
    if d.get("kind")=="phone": get("yes")
P
as timeout 90 python3 -I /run/again.py 2>&1 | tail -4 | tee -a $L
t "connected a second time" 'curl -fsS http://127.0.0.1:8888/api/health | grep -q ok'
journalctl -b --no-pager -p warning | grep -iE 'avc|denied|tailscaled.*(err|fail)|stumf-home' | tail -12 | tee -a $L
as journalctl --user -b --no-pager -u stumf-home -u stumf-home-helper -u stumf-home-end | tail -15 | tee -a $L
curl -fsS "$H/do/echo%20before-off" >/dev/null
finish
