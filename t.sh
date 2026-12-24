. /run/lab/lib.sh
wait_for 'pgrep -u stumf labwc' 200; sleep 15
r() { as env WAYLAND_DISPLAY=wayland-0 HOME=/home/stumf "$@"; }
for a in "-D -c libvpx -r 24 -p deadline=realtime -p cpu-used=8 -p b=3M" "-D -c libvpx --no-dmabuf" "-D"; do
 say "== $a"; r timeout -k 4 -s INT 6 wf-recorder -y -f /home/stumf/a.webm $a >/run/x 2>&1; tail -12 /run/x | tee -a $L; ls -la /home/stumf/a.webm | tee -a $L; ffprobe -v error -show_entries stream=codec_name,nb_read_packets -count_packets /home/stumf/a.webm | tr '\n' ' ' | tee -a $L;  rm -f /home/stumf/a.webm; done
as journalctl --user -b -u stumf-os-record --no-pager | tail -5 | tee -a $L; ffmpeg -hide_banner -encoders 2>/dev/null | grep -i "264\|vp8\|vp9\|vaapi\|av1" | tee -a $L
finish
