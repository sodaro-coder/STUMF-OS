. /run/lab/slib.sh
stumf_up 200; g() { runuser -u tester -- git -C /home/tester/stumf/STUMF.v2 -c user.name=x -c user.email=x@x "$@"; }
push() { d=$(mktemp -d); git clone -q -b stable /srv/v3.git $d 2>/dev/null || git -c safe.directory='*' clone -q -b stable "$R" $d; (cd $d && eval "$1" && git add -A && git -c user.name=x -c user.email=x@x commit -qm "$2" && git -c safe.directory='*' push -q origin stable); chown -R tester:tester "$R"; }
R=/home/tester/v3.git; [ -d $R ] || { mkdir -p /run/t; mount LABEL=fedora -o subvol=root,ro /run/t; cp -a /run/t/srv/v3.git $R; umount /run/t; }
g remote set-url origin $R; git config --global --add safe.directory '*'
a=$(g rev-parse HEAD); push 'echo 2 >two.txt' "a good change"
stumf-os update --now --v3-only 2>&1 | tail -3 | tee -a $L; head -c 700 /var/lib/stumf-os/v3.json | tee -a $L; b=$(g rev-parse HEAD)
t "a good STUMF update installs through STUMF's own updater" "[ $a != $b ] && [ -f /home/tester/stumf/STUMF.v2/two.txt ]"
push 'echo crash >BROKEN' "a change that crashes"
stumf-os update --now --v3-only 2>&1 | tail -3 | tee -a $L
t "one that crashes is taken back by itself" "[ \"\$(runuser -u tester -- git -C /home/tester/stumf/STUMF.v2 rev-parse HEAD)\" = $b ]"; stumf_up && ok "and STUMF answers again" || bad "and STUMF answers again"
push 'python3 - <<P
import json;d=json.load(open("release/contract.json"));del d["routes"]["GET /api/health"];json.dump(d,open("release/contract.json","w"))
P
rm -f BROKEN' "a change that no longer fits"
stumf-os update --look; stumf-os update --auto 2>&1 | tail -3 | tee -a $L
t "one that doesn't fit this STUMF OS isn't installed" "[ \"\$(runuser -u tester -- git -C /home/tester/stumf/STUMF.v2 rev-parse HEAD)\" = $b ]"
stumf-os history | grep '"title"' | tail -8 | tee -a $L
. /run/lab/box.sh
finish
