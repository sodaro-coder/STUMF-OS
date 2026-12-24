P=$(sed 's/#.*//' /a/packages.txt)
cp -r /etc/yum.repos.d /tmp/r; curl -fsSL https://pkgs.tailscale.com/stable/fedora/tailscale.repo -o /etc/yum.repos.d/ts.repo
D="dnf --installroot=/x --use-host-config --releasever=44 --setopt=install_weak_deps=False --nogpgcheck"
$D -y -q install $P --exclude=grubby >/tmp/l 2>&1 || tail -5 /tmp/l
for x in gammastep wf-recorder "gvfs gvfs-mtp" gvfs-smb NetworkManager-openvpn "ipp-usb sane-airscan" simple-scan "NetworkManager-wwan ModemManager" mesa-va-drivers cryptsetup orca speech-dispatcher fcitx5 gnome-disk-utility mpv blueman system-config-printer google-noto-sans-cjk-vf-fonts "amd-gpu-firmware amd-ucode-firmware brcmfmac-firmware iwlwifi-mld-firmware iwlbluetooth-firmware cirrus-audio-firmware nxpwireless-firmware" nvidia-gpu-firmware; do
 echo "=+= $x :: $($D --assumeno install $x 2>&1 | grep -iE 'total size|after this|Installing:|already' | tr '\n' ' ' | tr -s ' ')"; done
du -xsm /x/usr/* | sort -n | tail -8 | sed 's/^/=+= /'; du -xsm /x/usr/lib64/* | sort -n | tail -14 | sed 's/^/=+= /'
