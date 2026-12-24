. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 100; sleep 12
p() { "$@" 2>&1 | tail -${N:-12} | tee -a $L; }
p cat /var/lib/stumf-os/history.jsonl; p systemctl --no-pager -l status stumf-os-live; N=20 p lsblk -f; p dmsetup ls; p ls /home/stumf/stumf/STUMF.v2 
p systemctl --user -M stumf@ is-active stumf-desktop stumf-desktop-basic
say "== as he would"; cd /home/stumf
printf '\n\n' | runuser -u stumf -- timeout 60 script -qec "cd; sudo stumf-os live-setup; echo ended \$?; ls stumf/STUMF.v2 | head -3; journalctl --user -n 3" /dev/null >/run/x 2>&1; p cat /run/x; tail -1 /var/lib/stumf-os/history.jsonl | tee -a $L
finish
