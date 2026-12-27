. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120; d=$(lsblk -dnpo NAME,SIZE,TRAN | awk '$3=="sata"{print $1}' | head -1); sfdisk -d $d >/run/before; for p in 1 2 3 4; do sha256sum $d$p; done >/run/sums
printf '2\nAj Test\ngood word\nERASE\n' | stumf-os install-pc 2>&1 | grep -q "Nothing was changed" && ok "beside Windows wants the other word" || bad "beside Windows wants the other word"
printf '2\nAj Test\ngood word\nINSTALL\n' | stumf-os install-pc 2>&1 | tee /run/o | tee -a $L; t "it finished" 'grep -q "^DONE" /run/o && grep -q "pick STUMF OS or Windows" /run/o'
sfdisk -d $d | tee -a $L; t "Windows' parts are where they were" "grep '^${d}[1-4] ' /run/before | while read -r l; do sfdisk -d $d | grep -qF \"\$l\" || exit 1; done"
sync; echo 3 >/proc/sys/vm/drop_caches; t "and not one byte of them changed" 'sha256sum --quiet -c /run/sums'
efibootmgr | tee -a $L; finish
