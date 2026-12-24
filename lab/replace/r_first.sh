. /run/lab/slib.sh
echo systems >/run/lab-cut-at
t "STUMF OS started by itself" 'grep -q stumfos= /proc/cmdline'
stumf_up 200; H=/home/tester
wait_for '[ -f /home/tester/.stumf/upgraded ]' 900 && ok "STUMF was brought to the released version" || bad "STUMF was brought to the released version"
for _ in $(seq 1 180); do echo "$(date +%T) $(python3 -I -c 'import json;d=json.load(open("/var/lib/stumf-os/space.json"));print(d["phase"],d.get("why",""),d.get("damaged",""))')" >>$L; sleep 5; done
tail -1 $L; stumf-os carry 2>&1 | tail -40 | tee -a $L; stumf-os history | grep '"title"' | tail -8 | tee -a $L; cat /etc/stumf-os/install.json | tee -a $L
journalctl -u stumf-os-space -u stumf-os-first --no-pager | tail -30 | tee -a $L
bad "the power was cut while the systems were removed"; finish
