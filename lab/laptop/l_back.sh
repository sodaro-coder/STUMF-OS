. /run/lab/llib.sh
t "the laptop is back on the system before" "grep -q stumfos=$(cat $S/version.old) /proc/cmdline"
login "good word" && ok "he logs in as before" || bad "he logs in as before"; checked
t "every start check passed" 'stumf-os health | grep -q "\"ok\": true"'
as stumf-os home off; sleep 4; t "signed out, nothing of him is left open" '! as systemctl --user is-active stumf-home && [ ! -e /home/aj-test/.local/state/stumf-home/at.json ] && ! tailscale status'
finish
