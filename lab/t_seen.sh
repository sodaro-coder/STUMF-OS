# Only: does it get to the desktop. For any build, old ones too.
echo "=+= up $(uname -r) $(cut -d' ' -f1 /proc/uptime) s"; free -m | head -2
for _ in $(seq 60); do pgrep -f "stumf-desktop|plain|labwc|kwin" >/dev/null && break; sleep 1; done; sleep 25
echo "@@shot desktop"; sleep 3; echo "@@done ok"
