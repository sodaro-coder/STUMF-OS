. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120
timedatectl set-timezone America/New_York
nmcli connection add type wifi con-name HomeWifi ssid HomeWifi connection.permissions user:stumf wifi-sec.key-mgmt wpa-psk wifi-sec.psk "wifi word" 2>&1 | tee -a $L
lsblk -o NAME,SIZE,FSTYPE,LABEL,RO | tee -a $L
s=$SECONDS; printf '1\nAj Test\ngood word\nERASE\n' | stumf-os install-pc 2>&1 | tee /run/o | tee -a $L; say "it took $((SECONDS - s)) seconds"
t "it goes on after the power cut, and finishes" 'grep -q "^DONE" /run/o'
t "the password is nowhere" '! grep -q "good word" /run/o && ! journalctl -b | grep -q "good word"'
lsblk -o NAME,SIZE,FSTYPE,LABEL /dev/mmcblk0 | tee -a $L; efibootmgr -v 2>&1 | tee -a $L
t "three parts, and nothing of Windows is left" '[ $(lsblk -nro TYPE /dev/mmcblk0 | grep -c part) = 3 ] && ! lsblk -nro FSTYPE /dev/mmcblk0 | grep -q ntfs'
t "the PC's own start list names STUMF OS and no Windows" 'efibootmgr | grep -q "STUMF OS" && ! efibootmgr | grep -qi windows'
t "the stick itself is whole" 'cd /run/initramfs/live && sha256sum --quiet -c SHA256SUMS'
free -m | tee -a $L
finish
