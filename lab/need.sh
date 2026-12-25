#!/bin/bash
# The programs a test needs, on GitHub's own machine. Its package servers hang now and then (30 minutes on Dec 25), so each try gets two minutes.
#     lab/need.sh PACKAGE...
for try in 1 2 3 4; do
  sudo timeout -k 5 60 apt-get -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 update -qq >/dev/null 2>&1
  sudo timeout -k 5 150 apt-get -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o DPkg::Lock::Timeout=60 install -y -qq "$@" >/dev/null 2>&1 && exit 0
  echo "The package servers don't answer, try $try"; sudo dpkg --configure -a >/dev/null 2>&1; sleep $((try * 5))
done
echo "These couldn't be installed: $*"; exit 1
