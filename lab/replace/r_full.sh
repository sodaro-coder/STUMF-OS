. /run/lab/slib.sh
# A PC like the owner's: papers in five places, some of them STUMF's, a second Fedora in the same file system, and almost no room
H=/home/tester; u() { runuser -u tester -- "$@"; }
t "this is the old Fedora" '! grep -q stumfos= /proc/cmdline && [ -d /home/tester ]'
mkdir -p $H/stumf-git; mv /srv/v3.git $H/stumf-git/v3.git; chown -R tester: $H/stumf-git; git config --global --add safe.directory '*'
u git -C $H/stumf/STUMF.v2 remote set-url origin $H/stumf-git/v3.git
(cd $H/stumf/STUMF.v2 && echo mine >his-own-change.txt && u git add -A && u git -c user.name=x -c user.email=x@x commit -qm "his own change")
d=$(mktemp -d); git clone -q -b stable $H/stumf-git/v3.git $d; (cd $d && echo v3 >NEW_VERSION && git add -A && git -c user.name=x -c user.email=x@x commit -qm "the released version" && git push -q origin stable); chown -R tester: $H/stumf-git
cp /run/lab/fullstumf.py /tmp/full.py; chmod 644 /tmp/full.py; u python3 /tmp/full.py $H
u python3 - <<'P'
import json,sqlite3
from pathlib import Path
h=Path.home()
def w(p,x="x"):
    p=h/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(x)
for p in ("Documents/lease signed.pdf","Documents/old taxes.pdf","Documents/Letters/offer 12.docx","Documents/Letters/party.docx","Downloads/sellers list.csv","Downloads/setup.bin","Downloads/Invoice 0042.pdf","Desktop/logo final.png","Desktop/funny.png",
          "Pictures/2025/beach.jpg","Pictures/2025/keep me.jpg","Projects/roof site/index.html","Projects/roof site/a.css","Projects/other/readme.md","Music/song.mp3",".ssh/id_ed25519",".config/gh/hosts.yml","STUMF-backup.zip"): w(p,"content of "+p)
c=json.loads((h/".stumf/config.json").read_text())
c.update({"groq_api_key":"gsk_not-a-real-one","telegram_token":"not-a-real-one","lease_file":"/home/tester/Documents/lease signed.pdf","watch":"~/Projects/roof site","logo":"file:///home/tester/Desktop/logo%20final.png"})
(h/".stumf/config.json").write_text(json.dumps(c));(h/".stumf/config.json").chmod(0o600)
(h/".stumf/secret.key").chmod(0o600)
w(".stumf/os/tasks.json",json.dumps({"text":"Send /home/tester/Documents/Letters/offer 12.docx to them"}))
d=sqlite3.connect(h/".stumf/memory_v3.db");d.execute("create table if not exists facts (id integer, text text)")
d.executemany("insert into facts values (?,?)",[(1,"The numbers are in ~/Downloads/sellers list.csv."),(2,"He sent Invoice 0042.pdf to the roofer")]+[(i,"fact %d"%i) for i in range(3,500)]);d.commit()
P
u touch $H/.stumf/day.jsonl; chattr +m $H/.stumf/day.jsonl       # not compressed, so one changed byte on the drive is one changed letter
u python3 - <<'P'
import json
from pathlib import Path
h=Path.home();t=json.dumps({"buyers":[{"name":"buyer %d"%i,"about":"a line that takes room on the drive"} for i in range(900)]})
b=h/"stumf-backups/20261223-010101/data";b.mkdir(parents=True);(b/"buyers.json").write_text(t);(h/".stumf/buyers.json").write_text(t)
(h/".stumf/day.jsonl").write_text("".join(json.dumps({"n":i,"said":"something"})+"\n" for i in range(900)))
(h/".stumf/lost.txt").write_text("a line that was only ever here\n"*900)
P
mkdir -p /opt/stumf-voice; echo voice >/opt/stumf-voice/voice.onnx; u ln -s /opt/stumf-voice/voice.onnx $H/.stumf/voice.onnx
top=/run/t; mkdir -p $top; mount LABEL=fedora -o subvolid=5 $top
btrfs -q subvolume create $top/root00; mkdir -p $top/root00/usr/lib; sed 's/^PRETTY_NAME=.*/PRETTY_NAME="Fedora Linux 42 (Workstation)"/' /usr/lib/os-release >$top/root00/usr/lib/os-release; head -c 300000000 /dev/urandom >$top/root00/usr/big
btrfs -q subvolume create $top/home00; mkdir -p $top/home00/tester/Documents; echo x >$top/home00/tester/.bashrc; head -c 40000000 /dev/urandom >$top/home00/tester/Documents/older.bin
free=$(( $(df --output=avail -B1 / | tail -1) )); u mkdir -p $H/Videos; fallocate -l $(( free - 5000000000 )) "$H/Videos/holiday.mkv"; chown tester: "$H/Videos/holiday.mkv"; sync
(cd $H && find . -path ./.lab -prune -o -type f ! -path './.stumf/starts.log' ! -path './stumf/*' ! -name holiday.mkv ! -path './.cache/*' -print0 | sort -z | xargs -0 sha256sum) >$S/all.before
df -h / | tee -a $L; t "there's less room than STUMF OS needs" '[ $(df --output=avail -B1G / | tail -1) -lt 8 ]'
umount $top; finish
