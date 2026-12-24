. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 10
say "me: $(id -Z | tr -d '\0')"; say "osd: $(ps -eZ | grep -a stumf-os | head -3 | tr '\n' ';')"
B="systemd-run --pipe --wait --collect"
x() { say "--- $1"; shift; dmesg -C; timeout 40 "$@" 2>&1 </dev/null | tail -4 | while read -r l; do say "  $l"; done; journalctl -b --no-pager -o cat -n 400 --since -8s | grep -aiE "avc.*denied|dbus-broker.*(violat|disconn|quota)|systemd-run|run-p" | sort -u | tail -6 | while read -r l; do say "    J $l"; done; }
x pipe $B echo one
x nopipe systemd-run --wait --collect echo two
x "pipe, service with stdin only" systemd-run --wait --collect -p StandardOutput=journal echo three
x "varlink off" env SYSTEMD_BUS_TRANSPORT=x $B echo four
x debug env SYSTEMD_LOG_LEVEL=debug $B echo five
SYSTEMD_LOG_LEVEL=debug timeout 40 $B echo five </dev/null 2>&1 | tail -40 | while read -r l; do say "  D $l"; done
x "dbus-broker's words" journalctl -b --no-pager -u dbus-broker -n 12
setenforce 0; say "now $(getenforce)"
x "permissive pipe" $B echo six
x "permissive osd" as python3 -I -c 'import subprocess as s;print(s.run(["/usr/lib/stumf-os/shims/sudo","-n","touch","/etc/nine"],stdin=s.DEVNULL,capture_output=True,text=True))'
setenforce 1
x "osd" as python3 -I -c 'import subprocess as s;print(s.run(["/usr/lib/stumf-os/shims/sudo","-n","touch","/etc/nine"],stdin=s.DEVNULL,capture_output=True,text=True))'
journalctl -b --no-pager -o cat | grep -a "avc.*denied" | sort | uniq -c | sort -rn | head -12 | while read -r l; do say "  A $l"; done
finish
