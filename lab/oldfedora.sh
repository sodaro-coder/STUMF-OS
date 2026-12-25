#!/bin/bash
# Makes a disk laid out exactly like a normal Fedora install (UEFI, ext4 /boot, btrfs with "root" and "home"), with an owner, his files,
# a Wi-Fi, a Tailscale name and a running STUMF stand-in, so installing beside it can be tested for real. Runs inside a Fedora container
# with /dev from the host.      lab/oldfedora.sh OUT.img
set -euo pipefail
out="$1"; here="$(cd "$(dirname "$0")" && pwd)"; m=/mnt/old
rm -f "$out"; truncate -s 40G "$out"
printf 'label: gpt\nsize=600M,type=U\nsize=1G,type=L\nsize=32G,type=L\ntype=L\n' | sfdisk -q "$out"
l=$(losetup -fP --show "$out"); trap 'umount -R $m 2>/dev/null || true; losetup -d $l' EXIT
for _ in $(seq 20); do [ -b "${l}p3" ] && break; sleep .3; done
[ -b "${l}p3" ] || for p in 1 2 3 4; do mknod "${l}p$p" b $(tr ':' ' ' </sys/block/$(basename $l)/$(basename $l)p$p/dev); done
mkfs.vfat -F32 -n EFI "${l}p1" >/dev/null; mkfs.ext4 -qF "${l}p2"; mkfs.btrfs -qf -L fedora "${l}p3"
# another Linux on a part of its own, right behind Fedora
mkfs.ext4 -qF -L mint "${l}p4"; mkdir -p $m; mount "${l}p4" $m; mkdir -p $m/usr/lib $m/home/tester/Documents; printf 'NAME="Linux Mint"\nPRETTY_NAME="Linux Mint 22"\n' >$m/usr/lib/os-release; head -c 5000000 /dev/urandom >$m/home/tester/Documents/other.bin; umount $m
mkdir -p $m; mount "${l}p3" $m; btrfs -q subvolume create $m/root; btrfs -q subvolume create $m/home; umount $m
mount -o subvol=root,compress=zstd:1 "${l}p3" $m; mkdir -p $m/{home,boot}; mount -o subvol=home "${l}p3" $m/home; mount "${l}p2" $m/boot; mkdir -p $m/boot/efi; mount "${l}p1" $m/boot/efi
E=$(blkid -s UUID -o value "${l}p1"); B=$(blkid -s UUID -o value "${l}p2"); R=$(blkid -s UUID -o value "${l}p3")
mkdir -p $m/etc/kernel $m/etc/default
cat >$m/etc/fstab <<F
UUID=$R / btrfs subvol=root,compress=zstd:1 0 0
UUID=$B /boot ext4 defaults 1 2
UUID=$E /boot/efi vfat umask=0077,shortname=winnt 0 2
UUID=$R /home btrfs subvol=home,compress=zstd:1 0 0
F
echo "root=UUID=$R rootflags=subvol=root ro console=tty0" >$m/etc/kernel/cmdline
printf 'GRUB_TIMEOUT=5\nGRUB_DISTRIBUTOR="Fedora Linux"\nGRUB_DEFAULT=saved\nGRUB_DISABLE_SUBMENU=true\nGRUB_TERMINAL_OUTPUT="console"\nGRUB_CMDLINE_LINUX=""\nGRUB_ENABLE_BLSCFG=true\n' >$m/etc/default/grub
dnf -y -q --installroot=$m --releasever=44 --use-host-config --setopt=install_weak_deps=False install fedora-release-common systemd systemd-pam systemd-udev systemd-resolved kernel-core kernel-modules-core btrfs-progs dosfstools e2fsprogs \
  grub2-efi-x64 shim-x64 grub2-tools grubby efibootmgr dracut dracut-config-generic sudo passwd shadow-utils util-linux iproute python3 python3-cryptography git-core NetworkManager tailscale selinux-policy-targeted policycoreutils rsync smartmontools curl dnf5 glibc-langpack-en firewalld >/tmp/old-dnf.log 2>&1 || { tail -20 /tmp/old-dnf.log; exit 1; }
for d in dev proc sys; do mount --rbind /$d $m/$d; mount --make-rslave $m/$d; done
kv=$(ls $m/usr/lib/modules | sort -V | tail -1)
chroot $m dracut -f --no-hostonly --add-drivers "ahci sd_mod btrfs" --omit "plymouth" /boot/initramfs-$kv.img $kv >/dev/null 2>&1
[ -f $m/boot/vmlinuz-$kv ] || cp $m/usr/lib/modules/$kv/vmlinuz $m/boot/vmlinuz-$kv
mkdir -p $m/boot/loader/entries; echo 0123456789abcdef0123456789abcdef >$m/etc/machine-id
rm -f $m/boot/loader/entries/*.conf
cat >$m/boot/loader/entries/0123456789abcdef0123456789abcdef-$kv.conf <<F
title Fedora Linux ($kv) 44
version $kv
linux /vmlinuz-$kv
initrd /initramfs-$kv.img
options root=UUID=$R ro rootflags=subvol=root console=tty0 enforcing=1
grub_users \$grub_users
grub_arg --unrestricted
grub_class fedora
F
chroot $m grub2-editenv - create; chroot $m grub2-mkconfig -o /boot/grub2/grub.cfg >/dev/null 2>&1
printf 'search --no-floppy --root-dev-only --fs-uuid --set=dev %s\nset prefix=($dev)/grub2\nexport $prefix\nconfigfile $prefix/grub.cfg\n' "$B" >$m/boot/efi/EFI/fedora/grub.cfg
mkdir -p $m/boot/efi/EFI/BOOT; cp $m/boot/efi/EFI/fedora/shimx64.efi $m/boot/efi/EFI/BOOT/BOOTX64.EFI; cp $m/boot/efi/EFI/fedora/{grubx64,mmx64}.efi $m/boot/efi/EFI/BOOT/ ; cp $m/boot/efi/EFI/fedora/grub.cfg $m/boot/efi/EFI/BOOT/
# the owner, his files, his network, his Tailscale name
chroot $m useradd -m -G wheel -c "Test Owner" tester; echo 'tester:correct horse' | chroot $m chpasswd; echo oldbox >$m/etc/hostname; ln -sf ../usr/share/zoneinfo/America/New_York $m/etc/localtime
h=$m/home/tester; mkdir -p $h/Documents $h/.stumf $h/stumf $h/.config/systemd/user/default.target.wants $m/var/lib/tailscale $m/etc/NetworkManager/system-connections $m/var/lib/systemd/linger
head -c 3000000 /dev/urandom >$h/Documents/photo.bin; echo "my notes" >$h/Documents/notes.txt; echo '{"port": 8888, "update_branch": "stable"}' >$h/.stumf/config.json; echo '{"node":"same-name-everywhere"}' >$m/var/lib/tailscale/tailscaled.state; chmod 600 $m/var/lib/tailscale/tailscaled.state
printf '[connection]\nid=HomeWifi\ntype=wifi\n[wifi]\nssid=HomeWifi\n[wifi-security]\nkey-mgmt=wpa-psk\npsk=not-a-real-one\n[ipv4]\nmethod=auto\n' >$m/etc/NetworkManager/system-connections/HomeWifi.nmconnection; chmod 600 $m/etc/NetworkManager/system-connections/*
touch $m/var/lib/systemd/linger/tester
g() { git -c user.name=x -c user.email=x@x -c init.defaultBranch=stable -c safe.directory='*' "$@"; }
g init -q --bare $m/srv/v3.git; g init -q $h/stumf/STUMF.v2; cp -r "$here"/standin/. $h/stumf/STUMF.v2/
(cd $h/stumf/STUMF.v2 && g add -A && g commit -qm "first" && g branch -M stable && g branch MAIN-BRANCH && g push -q $m/srv/v3.git stable MAIN-BRANCH && g remote add origin /srv/v3.git && g fetch -q $m/srv/v3.git '+refs/heads/*:refs/remotes/origin/*')
printf '[Unit]\nDescription=STUMF\n[Service]\nWorkingDirectory=%%h/stumf/STUMF.v2\nExecStart=/usr/bin/python3 stumf.py\nRestart=always\nRestartSec=2\n[Install]\nWantedBy=default.target\n' >$h/.config/systemd/user/stumf.service
ln -s ../stumf.service $h/.config/systemd/user/default.target.wants/
# what a Fedora that was used for a while leaves in the home folder, and what once kept the owner out of his desktop: a list of fonts STUMF OS
# doesn't have, and a .profile that names a file that's gone
dnf -y -q install fontconfig google-noto-serif-vf-fonts google-noto-sans-vf-fonts >/dev/null 2>&1; fc-cache -f; mkdir -p $h/.cache/fontconfig
cp /usr/lib/fontconfig/cache/*.cache-* $h/.cache/fontconfig/; fc-list | grep -q NotoSerif || { echo "no Noto Serif in this Fedora"; exit 1; }
printf 'export PATH="$HOME/.local/bin:$PATH"\n. "$HOME/.cargo/env"\n' >$h/.profile
chroot $m chown -R tester:tester /home/tester /srv/v3.git
systemctl --root=$m enable NetworkManager systemd-resolved tailscaled firewalld >/dev/null 2>&1; systemctl --root=$m set-default multi-user.target >/dev/null 2>&1
umount -l $m/dev $m/proc $m/sys
chroot $m setfiles -F /etc/selinux/targeted/contexts/files/file_contexts / /home /boot 2>/dev/null || true
sync; echo "old Fedora: kernel $kv"
