# the installed laptop finds his one STUMF at home, through the window he uses (lab/home_net.sh is the home)
. /run/lab/llib.sh
H=http://10.0.2.2:18999; curl -fsSL $H/ca >/etc/pki/ca-trust/source/anchors/home.crt && update-ca-trust; echo '{"tailscale_server": "http://10.0.2.2:18080"}' >/etc/stumf-os/settings.json
login "good word"; sleep 15; as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-home
url() { tailscale status --json | python3 -c 'import json,sys;print(json.load(sys.stdin).get("AuthURL") or "")'; }; export -f url
if ! wait_for 'url | grep -q register' 40; then say "@@shot net"; sleep 2; fi
wait_for 'url | grep -q register' 60 && ok "the sign-in address is there, without a password for the PC" || bad "the sign-in address is there, without a password for the PC"
sleep 4; say "@@shot tail"; sleep 3; curl -fsS "$H/register/$(url)" >/dev/null
wait_for "curl -fsS $H/seen | grep -q api/ping" 90 && ok "STUMF was found there by himself" || bad "STUMF was found there by himself"
sleep 5; say "@@shot pass"; say "@@type 24681357"; sleep 2; say "@@keys ret"
wait_for "curl -fsS $H/seen | grep -q auth/poll" 40 && ok "he waits for the phone" || bad "he waits for the phone"; curl -fsS $H/yes
wait_for 'as systemctl --user is-active stumf-home' 60 && ok "the way to him is open" || bad "the way to him is open"
wait_for 'as systemctl --user is-active stumf-desktop.service' 60 && ok "his own desktop came from the PC at home" || bad "his own desktop came from the PC at home"
sleep 6; say "@@shot his"; sleep 2; as stumf-os home | tee -a $L
t "his program is the version he has at home" 'grep -qE "^[0-9a-f]{40}$" /home/aj-test/.local/share/stumf-home/version'
t "his STUMF answers here" 'curl -fsS http://127.0.0.1:8888/api/health | grep -q "\"ok\": true"'
t "the sign-in is in a folder only he can open" '[ "$(stat -c %a /home/aj-test/.local/state/stumf-home)" = 700 ] && [ "$(stat -c %a /home/aj-test/.local/state/stumf-home/at.json)" = 600 ] && ! grep -rqs 24681357 /home/aj-test /var/log'
t "no STUMF of the laptop's own runs beside him" '! as systemctl --user is-active stumf'
finish
