. /run/lab/llib.sh
login "good word" && ok "STUMF OS starts beside Windows, and he logs in" || bad "STUMF OS starts beside Windows, and he logs in"
t "the clock stays the way Windows wants it" '[ "$(timedatectl show -p LocalRTC --value)" = yes ]'
checked; t "every start check passed" 'stumf-os health | grep -q "\"ok\": true"'
finish
