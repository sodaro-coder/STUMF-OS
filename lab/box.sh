# STUMF's admin jobs, as STUMF himself asks for them: the harmless ones work, and what must stay out of reach does because the box holds,
# not because nothing starts at all.
as python3 -I - <<'P' 2>&1 | tee -a $L
import os,subprocess
S="/usr/lib/stumf-os/shims/sudo"; h=os.path.expanduser("~/words.txt")
def r(*a,**k): return subprocess.run([S,*a],capture_output=True,text=True,**k)
def say(n,ok,x=""): print(("PASS " if ok else "FAIL ")+n+(" :: "+str(x)[-400:] if not ok else ""))
def no(n,x,*words): say(n,x.returncode not in (0,226,1000) and any(w in x.stderr for w in words),x)
x=r("systemctl","restart","chronyd"); say("STUMF restarts a service without asking",x.returncode==0,x)
x=r("touch","/etc/hostname-test"); say("STUMF changes a settings file as administrator",x.returncode==0 and os.path.exists("/etc/hostname-test"),x)
open(h,"w").write("from a file\n")
x=subprocess.run(f"echo piped | {S} tee /etc/one.test; {S} tee /etc/two.test <{h}; {S} cat /etc/two.test >{h}.out; {S} rm /etc/one.test /etc/two.test /etc/hostname-test",shell=True,capture_output=True,text=True)
say("words come and go through pipes and files",x.stdout=="piped\nfrom a file\n" and open(h+".out").read()=="from a file\n" and not os.path.exists("/etc/one.test"),x)
x=r("cat","/etc/shadow","/etc/gshadow"); say("but the passwords aren't there for him",x.returncode in (0,1) and x.stdout=="",x)
x=r("sh","-c","dd if=/dev/zero of=/dev/sda count=1 || dd if=/dev/zero of=/dev/vda count=1; ls /dev | grep -c '^[sv]da' >&2; exit 5"); say("or write to a drive, even through a shell",x.returncode==5 and x.stderr.strip().endswith("0"),x)
x=r("sh","-c","echo x >>/etc/sudoers.d/x"); no("or give himself more rights",x,"Read-only")
x=r("sh","-c","echo x >>/usr/lib/stumf-os/stumfos/policy.py"); no("or change his own rules",x,"Read-only")
x=r("sh","-c","sed -i s/enforcing/disabled/ /etc/selinux/config"); no("or switch Fedora's protection off",x,"Read-only","Device or resource busy")
x=r("sh","-c","mount -t tmpfs x /mnt"); no("or mount anything",x,"ermission denied","not permitted","must be superuser")
x=r("sh","-c","find /boot /var/lib/tailscale /run/user -mindepth 1; echo end"); say("or see the startup menu, Tailscale's key or anyone's session",x.stdout=="end\n",x)
for c in (["mkfs.ext4","/dev/sda1"],["passwd","root"],["firewall-cmd","--panic-on"],["systemctl","stop","stumf-osd"],["grub2-mkconfig"],["useradd","evil"],["stumf-os","space","confirm"]):
    x=r("-n",*c); say("and "+" ".join(c)+" asks for the password",x.returncode!=0 and "password" in x.stderr,x)
P
F=$(grep -c '^FAIL' $L); N=$(grep -c '^PASS\|^FAIL' $L)
