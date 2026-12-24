. /run/lab/slib.sh
if grep -q sick /proc/cmdline; then sleep 1400; fi       # its own check has to notice and restart the PC
t "a system that starts but isn't well went back by itself" "grep -q stumfos=$(cat $S/version.good) /proc/cmdline"
t "with the reason written down" 'stumf-os history | tee /dev/stderr | grep -q "failed a check"'
finish
