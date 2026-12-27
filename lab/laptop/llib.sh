. /run/lab/lib.sh
S=/home/aj-test/.lab; mkdir -p $S
checked() { wait_for 'systemctl show stumf-os-check -p ActiveState | grep -q "inactive\|failed"' 500; }
login() { wait_for 'systemctl is-active greetd' 120; sleep 8; say "@@shot login"; sleep 2; say "@@type $1"; sleep 4; say "@@keys ret"; wait_for 'pgrep -u aj-test labwc' 60; }
