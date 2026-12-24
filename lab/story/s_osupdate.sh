. /run/lab/slib.sh
stumf_up 200; stumf-os status | tee -a $L; v=$(python3 -c 'import json;print(json.load(open("/usr/lib/stumf-os/deployment.json"))["version"])'); echo "$v" >$S/version.old
echo "older words" >/home/tester/Documents/undo.txt; chown tester: /home/tester/Documents/undo.txt; t "an undo point of the home folder" 'stumf-os snapshot'; rm /home/tester/Documents/undo.txt
p=$(stumf-os undo-points | tail -1); t "a deleted file comes back" "stumf-os bring $p /home/tester/Documents/undo.txt && grep -q 'older words' /home/tester/Documents/undo*.txt"; rm -f /home/tester/Documents/undo*.txt
python3 -I - <<'P' 2>&1 | tail -5 | tee -a $L
import sys;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import osupdate,v3
from stumfos.common import Stop
from pathlib import Path
try: print("BUILT",osupdate.build(why="lab",packages=True,v3=v3.path()))
except Stop as e: print("STOPPED",e)
P
grep -q '^BUILT' $L && ok "a new system was built beside this one with Fedora's newest packages" || bad "a new system was built beside this one"
t "this system kept running" 'curl -fsS localhost:8888/api/health'; t "the desktop's bar can say a restart is needed" 'python3 -I -c "import sys;sys.path.insert(0,\"/usr/lib/stumf-os\");from stumfos import manager;manager.say_waiting()"; [ -f /run/stumf-os/waiting ]'
echo 'tester:battery staple' | chpasswd; stumf-os history | grep '"title"\|"detail"' | tail -6 | tee -a $L
finish
