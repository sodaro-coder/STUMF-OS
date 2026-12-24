. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 90; sleep 20
say "$(df -h / /var/tmp /tmp /home | tr '\n' '|')"; say "$(free -m | tr '\n' '|')"
s=$(date +%s); as sh -c "flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo" 2>&1 | tail -3 | tee -a $L; say "added $(( $(date +%s)-s )) s"
as sh -c "timeout 400 flatpak search --user --columns=application LibreOffice" 2>&1 | tail -5 | tee -a $L; say "searched $(( $(date +%s)-s )) s"
say "$(df -h / | tr '\n' '|')"; say "$(free -m | tr '\n' '|')"; say "$(du -sh /home/stumf/.local/share/flatpak /var/tmp/flatpak* 2>/dev/null | tr '\n' '|')"
journalctl -b --no-pager -p warning | tail -8 | tee -a $L
as env WAYLAND_DISPLAY=wayland-0 stumf-os record 2>&1 | tail -3 | tee -a $L; sleep 5; ls -la /home/stumf/Videos | tee -a $L
finish
