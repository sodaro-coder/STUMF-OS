. /run/lab/slib.sh
stumf_up 200; g() { runuser -u tester -- git -C /home/tester/stumf/STUMF.v2 -c user.name=x -c user.email=x@x "$@"; }
push() { d=$(mktemp -d); git clone -q -b stable /srv/v3.git $d 2>/dev/null || git -c safe.directory='*' clone -q -b stable "$R" $d; (cd $d && eval "$1" && git add -A && git -c user.name=x -c user.email=x@x commit -qm "$2" && git -c safe.directory='*' push -q origin stable); chown -R tester:tester "$R"; }
R=/home/tester/v3.git; [ -d $R ] || { mkdir -p /run/t; mount LABEL=fedora -o subvol=root,ro /run/t; cp -a /run/t/srv/v3.git $R; umount /run/t; }
g remote set-url origin $R; git config --global --add safe.directory '*'
a=$(g rev-parse HEAD); push 'echo 2 >two.txt' "a good change"
stumf-os update --now --v3-only 2>&1 | tail -3 | tee -a $L; b=$(g rev-parse HEAD)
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
as python3 - <<'P' | tee -a $L
import json,subprocess
r=lambda *a:subprocess.run(["/usr/lib/stumf-os/shims/sudo",*a],capture_output=True,text=True)
def say(n,ok,x=""): print(("PASS " if ok else "FAIL ")+n+(" :: "+str(x)[:300] if not ok else ""))
x=r("systemctl","restart","chronyd"); say("STUMF restarts a service without asking",x.returncode==0,x)
x=r("touch","/etc/hostname-test"); say("STUMF changes a settings file as administrator",x.returncode==0,x)
import os
S="/usr/lib/stumf-os/shims/sudo"; h=os.path.expanduser("~/words.txt"); open(h,"w").write("from a file\n")
x=subprocess.run(f"echo piped | {S} tee /etc/one.test; {S} tee /etc/two.test <{h}; {S} cat /etc/two.test >{h}.out; {S} rm /etc/one.test",shell=True,capture_output=True,text=True)
say("words come and go through pipes and files",x.stdout=="piped\nfrom a file\n" and open(h+".out").read()=="from a file\n" and not os.path.exists("/etc/one.test"),x)
x=r("cat","/etc/shadow"); say("but can't read the passwords",x.returncode!=0 and "tester" not in x.stdout,x)
x=r("sh","-c","dd if=/dev/zero of=/dev/sda count=1"); say("or write to a drive, even through a shell",x.returncode!=0,x)
x=r("sh","-c","echo x >>/etc/sudoers.d/x; echo x >>/usr/lib/stumf-os/stumfos/policy.py"); say("or change his own rules",x.returncode!=0,x)
x=r("sh","-c","ls /boot/* /sysroot 2>/dev/null; mount /dev/sda2 /mnt"); say("or touch the startup menu",x.returncode!=0,x)
for c in (["mkfs.ext4","/dev/sda1"],["passwd","root"],["firewall-cmd","--panic-on"],["systemctl","stop","stumf-osd"],["grub2-mkconfig"],["useradd","evil"]):
    x=r("-n",*c); say("and "+" ".join(c)+" asks for the password",x.returncode!=0 and "password" in x.stderr,x)
P
F=$(grep -c '^FAIL' $L); N=$(grep -c '^PASS\|^FAIL' $L)
finish
