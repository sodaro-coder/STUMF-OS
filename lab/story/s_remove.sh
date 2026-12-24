. /run/lab/slib.sh
t "this is Fedora" '! grep -q stumfos= /proc/cmdline'; mkdir -p /run/t; mount LABEL=fedora -o subvolid=5 /run/t; v=$(ls /run/t/stumfos/sys | head -1); cp -r /run/t/stumfos/sys/$v/usr/lib/stumf-os /run/inst; umount /run/t
python3 -I /run/inst/installer/install.py --remove --yes 2>&1 | tee -a $L; [ "${PIPESTATUS[0]}" = 0 ] && ok "STUMF OS came off" || bad "STUMF OS came off"
finish
