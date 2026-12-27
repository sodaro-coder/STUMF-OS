. /run/lab/llib.sh
o=$(cat $S/version.old); n=$(python3 -c 'import json;print(json.load(open("/usr/lib/stumf-os/deployment.json"))["version"])'); say "$o -> $n"
t "the laptop runs the new system" "[ $o != $n ] && grep -q stumfos=$n /proc/cmdline"
login "good word" && ok "he logs in as before" || bad "he logs in as before"
checked; t "it's the good one now" "stumf-os status --json | python3 -c 'import json,sys;d=json.load(sys.stdin);assert d[\"env\"][\"stumf_good\"]==\"$n\" and d[\"env\"][\"stumf_prev\"]==\"$o\"'"
wait_for 'curl -fsS http://127.0.0.1:8888/api/health' 120 && ok "his STUMF is there" || bad "his STUMF is there"
t "the way back works" "stumf-os back"
finish
