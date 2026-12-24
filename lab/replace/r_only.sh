. /run/lab/slib.sh
t "the PC starts STUMF OS without anybody picking it" 'grep -q stumfos= /proc/cmdline'
wait_for '! systemctl is-active stumf-os-check || systemctl show stumf-os-check -p ActiveState | grep -q "inactive\|failed"' 500
stumf-os health | tee -a $L | grep -q '"ok": true' && ok "every start check passed" || bad "every start check passed"
stumf_up && ok "STUMF answers" || bad "STUMF answers"
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'; systemctl --failed --no-legend --plain | tee -a $L
t "nobody offers the old Fedora any more" 'stumf-os fedora 2>&1 | grep -q "isn.t on this PC any more" && stumf-os status --json | grep -q "\"only\": true"'
t "an undo point of the home folder works" 'stumf-os snapshot'
t "STUMF can't start a clean-up himself" '! as env /usr/lib/stumf-os/shims/sudo -n stumf-os space confirm </dev/null && as env /usr/lib/stumf-os/shims/sudo -n stumf-os space confirm </dev/null 2>&1 | grep -q "password"'
t "looking works and offers nothing that's STUMF OS's own" 'stumf-os space look >/run/look && python3 -I -c "import json;d=json.load(open(\"/run/look\"));print(d[\"systems\"]);assert not d[\"systems\"]"'
efibootmgr | tee -a $L; rm -f /home/tester/.lab/picked
finish
