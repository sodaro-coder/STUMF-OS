. /run/lab/slib.sh
t "this is STUMF OS again, a good version" 'grep -q stumfos= /proc/cmdline && stumf-os status --json | grep -q "\"ok\": true"'
his >$S/his.now; t "his files are the same" "cmp $S/his.before $S/his.now"; stumf_up 200 && ok "STUMF runs" || bad "STUMF runs"
finish
