. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 5
cp /run/lab/unit.py /run/lab/daemon.py /run/lab/sudo_shim.py /usr/lib/stumf-os/stumfos/; restorecon -F /usr/lib/stumf-os/stumfos/*.py; systemctl restart stumf-osd; sleep 2
cat >/run/p.py <<'P'
import sys; sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos.unit import service
b=lambda *p:[x for y in p for x in ("-p",y)]
def say(n,r,ok): print(("PASS " if ok else "FAIL ")+n,"" if ok else (r.returncode,r.stdout[-300:],r.stderr[-300:]))
r=service([],["echo","one"]); say("plain",r,r.stdout=="one\n")
r=service([],["cat"],input=b"two"); say("input",r,r.stdout=="two")
r=service(b("RootDirectory=/run/r","MountAPIVFS=yes","BindReadOnlyPaths=/home/stumf:/opt/v3","PrivateNetwork=yes","DynamicUser=yes","PrivateTmp=yes","MemoryMax=3G","WorkingDirectory=/tmp","Environment=HOME=/tmp A=/tmp/h"),["/usr/bin/python3","-c","import os;print(os.environ['A'],os.listdir('/opt/v3')[:0],os.getuid()>999)"]); say("another system, as nobody",r,r.stdout=="/tmp/h [] True\n")
P
mkdir -p /run/r; mount --bind / /run/r; python3 -I /run/p.py 2>&1 | tee -a $L
as python3 -I - <<'P' 2>&1 | tee -a $L
import subprocess,os
S="/usr/lib/stumf-os/shims/sudo"; h=os.path.expanduser("~/words.txt"); open(h,"w").write("from a file\n")
def say(n,ok,x): print(("PASS " if ok else "FAIL ")+n,"" if ok else x)
x=subprocess.run([S,"touch","/etc/hostname-test"],capture_output=True,text=True); say("touch",x.returncode==0,x)
x=subprocess.run(f"echo piped | {S} tee /etc/one.test; {S} tee /etc/two.test <{h}; {S} cat /etc/two.test >{h}.out; {S} rm /etc/one.test",shell=True,capture_output=True,text=True)
say("words",x.stdout=="piped\nfrom a file\n" and open(h+".out").read()=="from a file\n" and not os.path.exists("/etc/one.test"),x)
x=subprocess.run([S,"cat","/etc/shadow"],capture_output=True,text=True); say("shadow",x.returncode!=0 and "Permission" in x.stderr,x)
x=subprocess.run([S,"sh","-c","echo x >>/usr/lib/stumf-os/stumfos/policy.py"],capture_output=True,text=True); say("rules",x.returncode!=0 and "ead-only" in x.stderr,x)
x=subprocess.run([S,"sh","-c","dd if=/dev/zero of=/dev/sda count=1"],capture_output=True,text=True); say("drive",x.returncode!=0 ,x); print("  ",x.stderr[-200:])
P
ls -la /etc/hostname-test /etc/two.test 2>&1 | while read -r l; do say "  $l"; done
journalctl -b --no-pager -o cat | grep -a "avc.*denied" | sort | uniq -c | sort -rn | head -12 | while read -r l; do say "  A $l"; done
finish
