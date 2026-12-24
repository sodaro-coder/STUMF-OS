. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 15
x() { say "--- $*"; "$@" 2>&1 </dev/null | tail -4 | while read -r l; do say "  $l"; done; }
say "me: $(id -Z) $(systemctl --version | head -1)"
B="systemd-run --quiet --pipe --wait --collect"
x $B echo one
x systemd-run --quiet --wait --collect echo two
mkdir -p /run/r /run/w; mount --bind / /run/r
x $B -p RootDirectory=/run/r -p MountAPIVFS=yes echo three
x $B -p RootDirectory=/run/r -p MountAPIVFS=yes -p BindReadOnlyPaths=/home/stumf:/opt/v3 echo four
x $B -p RootDirectory=/run/r -p MountAPIVFS=yes -p BindReadOnlyPaths=/home/stumf:/opt/v3 -p PrivateNetwork=yes -p DynamicUser=yes -p PrivateTmp=yes -p MemoryMax=3G -p RuntimeMaxSec=1200 -p WorkingDirectory=/tmp -p "Environment=HOME=/tmp STUMF_HOME=/tmp/h" -- /usr/bin/python3 -c 'print("five")'
x $B -p DynamicUser=yes -p WorkingDirectory=/tmp echo six
x $B -p "Environment=HOME=/tmp STUMF_HOME=/tmp/h" echo seven
x python3 -I -c 'import sys;sys.path.insert(0,"/usr/lib/stumf-os");from stumfos.common import run;print(run("systemd-run","--quiet","--pipe","--wait","--collect","echo","eight"))'
x as python3 -I -c 'import subprocess as s;print(s.run(["/usr/lib/stumf-os/shims/sudo","-n","systemctl","restart","chronyd"],capture_output=True,text=True));print(s.run(["/usr/lib/stumf-os/shims/sudo","-n","touch","/etc/nine"],capture_output=True,text=True))'
ls -la /etc/nine
journalctl -b --no-pager | grep -iE "avc|denied|systemd-run|stumf-osd" | tail -30 | while read -r l; do say "  J $l"; done
finish
