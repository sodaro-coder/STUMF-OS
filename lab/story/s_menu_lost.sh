. /run/lab/slib.sh
t "this is the old Fedora" '! grep -q stumfos= /proc/cmdline && [ -d /home/tester ]'
rm -f /boot/grub2/custom.cfg /boot/grub2/stumf-os.cfg /boot/grub2/stumf-os.env; sync
t "the startup menu's STUMF OS files are gone" '[ -z "$(ls /boot/grub2 | grep stumf)" ]'
finish
