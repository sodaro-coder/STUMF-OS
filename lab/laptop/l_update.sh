# an update nobody asks for: the pair his STUMF names has a newer STUMF OS than this one, and Fedora has newer packages
. /run/lab/llib.sh
checked; j=/usr/lib/stumf-os/deployment.json; python3 -c "import json;print(json.load(open('$j'))['version'])" >$S/version.old
t "the timer that looks for updates is on" 'systemctl is-enabled stumf-os-update.timer && systemctl is-active stumf-os-update.timer'
mount -o remount,rw /usr && python3 - "$j" "$OLDER" <<'P'
import json,sys;d=json.load(open(sys.argv[1]));d["commit"]=sys.argv[2];json.dump(d,open(sys.argv[1],"w"))
P
mount -o remount,ro /usr; echo '{"tailscale_server": "http://10.0.2.2:18080", "quiet_from": 0, "quiet_to": 24, "max_temp": 200}' >/etc/stumf-os/settings.json
wait_for 'curl -fsS http://127.0.0.1:8888/api/health' 120; s=$SECONDS; systemctl start stumf-os-update.service; say "the update took $((SECONDS - s)) seconds"
journalctl -u stumf-os-update --no-pager | tail -20 | tee -a $L; stumf-os history | grep '"title"\|"detail"' | tail -6 | tee -a $L
t "a new system waits for the next start" 'stumf-os status --json | grep -q "\"restart\": true"'
t "with the STUMF OS his STUMF asked for" 'stumf-os history | grep -q "a new STUMF OS layer"'
free -m | tee -a $L; df -h / | tee -a $L
finish
