. /run/lab/slib.sh
t "after two tries the PC is back in the good system by itself" "grep -q stumfos=$(cat $S/version.good) /proc/cmdline"
stumf_up 200 && ok "STUMF runs" || bad "STUMF runs"; wait_for 'systemctl show stumf-os-check -p ActiveState | grep -q "inactive\|failed"' 500
t "and he is told" 'stumf-os history | grep -q "went back to"'
python3 -I - <<'P' 2>&1 | tee -a $L
import sys,subprocess;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import boot
with boot.disk() as d:           # one that starts, but where the login doesn't work
    v=boot.new_version("44","sick"); r=d.clone(boot.running(),v); (r/"usr/bin/greetd").unlink(); (r/"usr/lib/systemd/system/greetd.service").unlink(missing_ok=True); d.try_next(v); print("SICK",v)
P
finish
