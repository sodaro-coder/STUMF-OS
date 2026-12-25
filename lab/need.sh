#!/bin/bash
# The programs a test needs, on GitHub's own machine. Its package servers hang now and then (30 minutes on Dec 25), so each try has an end,
# the second and later ones ask Ubuntu's own servers instead of the ones beside GitHub, and what went wrong is shown.
#     lab/need.sh PACKAGE...
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
log="$(mktemp)"; o=(-o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o Acquire::Retries=2 -o DPkg::Lock::Timeout=60)
for try in 1 2 3 4; do
  { echo "== update"; sudo timeout -k 5 90 apt-get "${o[@]}" update; echo "== install"; } >"$log" 2>&1 </dev/null
  sudo -E timeout -k 5 200 apt-get "${o[@]}" install -y "$@" >>"$log" 2>&1 </dev/null && exit 0
  echo "Try $try didn't work (code $?). Its last words:"; tail -12 "$log" | cut -c1-200
  sudo dpkg --configure -a >/dev/null 2>&1 </dev/null
  grep -rlE 'azure\.archive\.ubuntu\.com|mirror\+file' /etc/apt 2>/dev/null | xargs -r sudo sed -i -E 's#https?://azure\.archive\.ubuntu\.com#http://archive.ubuntu.com#g; s#mirror\+file:[^ ]*#http://archive.ubuntu.com/ubuntu/#g'
  sleep $((try * 3))
done
echo "These couldn't be installed: $*"; exit 1
