. /run/lab/slib.sh
t "this is the old Fedora" '! grep -q stumfos= /proc/cmdline && [ -d /home/tester ]'
stumf_up && ok "STUMF's stand-in runs there" || bad "STUMF's stand-in runs there"
prints >$S/prints.before; his >$S/his.before; cp /etc/shadow /root/shadow.before; wc -l $S/prints.before | tee -a "$L"
finish
