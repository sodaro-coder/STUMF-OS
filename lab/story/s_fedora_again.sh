. /run/lab/slib.sh
t "Fedora is what the PC starts by itself" '! grep -q stumfos= /proc/cmdline'
prints >$S/prints.now; t "nothing of Fedora changed" "diff $S/prints.before $S/prints.now | head -5 | tee /dev/stderr | wc -l | grep -qx 0"
stumf_up && ok "STUMF runs here too, one at a time" || bad "STUMF runs here too, one at a time"
finish
