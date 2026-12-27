. /run/lab/llib.sh
login "good word"
wait_for 'curl -fsS http://127.0.0.1:8888/api/health | grep -q "\"ok\": true"' 120 && ok "after a restart the laptop finds his STUMF by itself" || bad "after a restart the laptop finds his STUMF by itself"
wait_for 'as systemctl --user is-active stumf-desktop.service' 60 && ok "and shows his desktop" || bad "and shows his desktop"
wait_for 'as systemctl --user is-active stumf-home-helper' 30 && ok "his helper runs too" || bad "his helper runs too"
sleep 10; say "@@shot again"; sleep 2; checked; t "every start check passed" 'stumf-os health | grep -q "\"ok\": true"'
t "no failed services" '[ -z "$(systemctl --failed --no-legend --plain)" ]'; systemctl --failed --no-legend --plain | tee -a $L
curl -fsS http://10.0.2.2:18999/newer; sleep 1; as python3 -I -c 'import sys;sys.path.insert(0,"/usr/lib/stumf-os");from stumfos import home;print(home.code())' | tee -a $L
t "when he is updated at home, his program here follows" 'grep -q newer /home/aj-test/.local/share/stumf-home/STUMF.v2/NEWS && as systemctl --user is-active stumf-desktop.service'
finish
