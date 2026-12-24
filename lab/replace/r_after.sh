. /run/lab/slib.sh
H=/home/tester; t "after the power cut STUMF OS starts by itself" 'grep -q stumfos= /proc/cmdline'
wait_for 'grep -q "\"phase\": \"done\"" /var/lib/stumf-os/space.json' 1200 && ok "it went on and finished" || bad "it went on and finished"
cat /var/lib/stumf-os/space.json | head -c 3000 | tee -a $L; journalctl -u stumf-os-space --no-pager | tail -25 | tee -a $L
(cd $H && sha256sum -c $S/all.before 2>/dev/null) >/run/now; grep -v ': OK$' /run/now | tee -a $L
for f in "Documents/lease signed.pdf" "Documents/Letters/offer 12.docx" "Downloads/sellers list.csv" "Downloads/Invoice 0042.pdf" "Desktop/logo final.png" "Projects/roof site/index.html" "Projects/roof site/a.css" "Pictures/2025/keep me.jpg" \
  .stumf/config.json .stumf/secret.key .stumf/memory_v3.db .stumf/os/tasks.json .ssh/id_ed25519 .config/gh/hosts.yml STUMF-backup.zip; do t "kept, and the same: $f" "grep -qxF './$f: OK' /run/now"; done
for f in "Documents/old taxes.pdf" "Documents/Letters/party.docx" "Documents/photo.bin" "Downloads/setup.bin" "Desktop/funny.png" "Pictures/2025/beach.jpg" "Projects/other/readme.md" "Music/song.mp3" "Videos/holiday.mkv"; do t "gone: $f" "[ ! -e '$H/$f' ]"; done
t "a damaged file nobody could mend is still where it was" "[ -f $H/.stumf/lost.txt ] && [ -f $H/.stumf/buyers.json.damaged ] && python3 -c 'import json;json.load(open(\"$H/.stumf/buyers.json\"))'"
stumf-os carry | tee -a $L; t "every key and all of STUMF.s data came along, checked before anything was erased" 'stumf-os carry && python3 -I -c "import json;v=\"/var/lib/stumf-os/\";assert json.load(open(v+\"carry-result.json\"))[\"t\"] <= json.load(open(v+\"space.json\"))[\"ended\"]"'
t "his keys are still his alone to read" '[ $(stat -c %a:%U /home/tester/.stumf/secret.key) = 600:tester ] && [ $(stat -c %a /home/tester/.stumf/config.json) = 600 ]'
t "STUMF's file from the old system came along" '[ "$(cat /home/tester/.stumf/voice.onnx)" = voice ]'
t "his own change to STUMF and the released version are both there" '[ -f /home/tester/stumf/STUMF.v2/his-own-change.txt ] && [ -f /home/tester/stumf/STUMF.v2/NEW_VERSION ]'
stumf_up 120 && ok "STUMF answers" || bad "STUMF answers"
t "every counted thing is still there" 'python3 -I -c "import json;r=json.load(open(\"/var/lib/stumf-os/space.json\"))[\"result\"];print(r);assert not r[\"keys_missing\"] and not r[\"databases_missing\"] and not r[\"put_back\"] and r[\"keys\"]>=2 and r[\"databases\"]>=1"'
mkdir -p /run/t; mount LABEL=fedora -o subvolid=5 /run/t; ls /run/t | tee -a $L
t "only STUMF OS and the home folder are on the drive" '[ "$(ls /run/t | tr "\n" " ")" = "home stumfos " ]'
t "the other Linux's room belongs to STUMF OS now" '[ $(btrfs filesystem show LABEL=fedora 2>/dev/null | grep -c devid || btrfs filesystem show /run/t | grep -c devid) = 2 ] || [ $(btrfs filesystem show /run/t | grep -c devid) = 2 ]'
umount /run/t; df -h /home | tee -a $L; t "the room came back" '[ $(df --output=avail -B1G /home | tail -1) -ge 22 ]'
t "Tailscale has the same name, on STUMF OS's own" 'grep -q same-name-everywhere /var/lib/tailscale/tailscaled.state && ! mountpoint -q /var/lib/tailscale && systemctl is-active tailscaled'
finish
