. /run/lab/slib.sh
t "the good system started after the power cut" "grep -q stumfos=$(cat $S/version.good) /proc/cmdline"; stumf_up 200 && ok "STUMF runs" || bad "STUMF runs"
his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"
# now a system that can't start at all: its first program is gone
python3 -I - <<'P' 2>&1 | tee -a $L
import sys,subprocess;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import boot
with boot.disk() as d:
    v=boot.new_version("44","broken"); r=d.clone(boot.running(),v)
    subprocess.run(["rm","-rf",str(r/"usr/lib/systemd/systemd"),str(r/"usr/sbin/init"),str(r/"sbin/init"),str(r/"usr/bin/init")]); d.try_next(v); print("BROKEN",v,d.env())
P
finish
