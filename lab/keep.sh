#!/bin/bash
# Puts a test run's pictures and logs on the `lab` branch, so anyone (and the next AI) can look at them without signing in to download.
#     lab/keep.sh FOLDER NAME        the ten newest runs of a kind stay
set -euo pipefail
from="$1"; name="$2"; kind="${name%-*}"
[ -d "$from" ] || { echo "nothing to keep"; exit 0; }
sudo apt-get update -qq; sudo apt-get install -y -qq imagemagick >/dev/null 2>&1
git config user.name sodaro-coder; git config user.email "$(git log -1 --format=%ae main 2>/dev/null || git log -1 --format=%ae)"
for try in 1 2 3; do
  git fetch -q origin lab 2>/dev/null && git checkout -q -B lab origin/lab || { git checkout -q --orphan lab; git rm -rqf . ; }
  mkdir -p "$name"
  (cd "$from" && find . -name '*.png' -o -name '*.log' -o -name '*.json' -o -name '*.txt') | while read -r f; do
    mkdir -p "$name/$(dirname "$f")"
    case "$f" in
      *.png) convert "$from/$f" -quality 86 "$name/${f%.png}.jpg" ;;
      *) tail -c 400000 "$from/$f" | tr -d '\000' >"$name/$f" ;;
    esac
  done
  ls -d "$kind"-* | sort -t- -k2 -n | head -n -10 | xargs -r git rm -rq --ignore-unmatch
  git add -A "$name"; git commit -qm "Test results: $name"
  git push -q origin lab && exit 0
  sleep $((try * 3)); git checkout -q main
done
exit 1
