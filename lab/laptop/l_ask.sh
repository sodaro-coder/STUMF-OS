. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120
d=/dev/mmcblk0; lsblk -o NAME,SIZE,FSTYPE,LABEL,RO | tee -a $L; same() { sfdisk -d $d | sha256sum; blockdev --getro $d; }; a=$(same)
t "the laptop's storage is locked" "[ \$(blockdev --getro $d) = 1 ]"
free -m | tee -a $L
printf '\n' | stumf-os install-pc 2>&1 | tee /run/o1 | tail -12 | tee -a $L
t "it finds Windows and whose files are there" 'grep -q "On it now: Windows" /run/o1 && grep -q "Tester.s own files there: 150 MB\|Tester.s own files there: 0.1 GB\|Tester.s own files there: 0.2 GB" /run/o1'
t "the stick itself isn't offered" '[ $(grep -c "The only system, on" /run/o1) = 1 ]'
printf '1\nAj\ngood word\nerase\n' | stumf-os install-pc >/run/o2 2>&1; t "small letters aren't a yes" "grep -q 'Nothing was changed' /run/o2"
printf '"1"\n{"name": "Aj", "password": "good word"}\n""\n' | stumf-os install-pc --window >/run/o3 2>&1; t "the window's own way stops the same, and never repeats the password" "grep -q '\"k\": \"stop\"' /run/o3 && grep -q '\"kind\": \"wipe\"' /run/o3 && ! grep -q 'good word' /run/o3"
# the window, the way he sees it on this screen
as env WAYLAND_DISPLAY=wayland-0 stumf-os open stumf-install-pc 2>&1 | tee -a $L; wait_for "pgrep -f '[i]nstall-pc --window'" 40; sleep 45
say "@@shot window-1"; sleep 3; pkill -f '[s]tumf-os setup'; sleep 3
[ "$a" = "$(same)" ] && ok "all of that changed nothing on the drive" || bad "all of that changed nothing on the drive"
# as STUMF really runs it: a program of his service starts sudo and stays above it
as systemd-run --user --wait --pipe --quiet --unit=stumf-node.service sh -c 'sudo stumf-os install-pc; true' </dev/null >/run/o4 2>&1
tail -6 /run/o4 | tee -a $L
t "nobody could start it as STUMF himself" 'grep -q "Only the owner" /run/o4'
finish
