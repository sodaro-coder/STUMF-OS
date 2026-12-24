gh run download 51598365966 -n story-install -D /tmp/a || gh api repos/sodaro-coder/STUMF-OS/actions/runs/51598365966/artifacts --jq '.artifacts[].name'
find /tmp/a -name '*.log' | head -30 | sed 's/^/=+= /'; cat $(find /tmp/a -path '*04-install*' -name test.log) | sed 's/^/=+= /'
