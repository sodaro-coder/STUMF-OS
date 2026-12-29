# Small helpers for scripts that run inside the test machine. Every line goes to the second serial port, where lab/vm.py reads it.
L=/run/lab.log; F=0; N=0
say() { echo "$*"; echo "$*" >>"$L"; }
ok() { N=$((N + 1)); say "PASS $*"; }
bad() { N=$((N + 1)); F=$((F + 1)); say "FAIL $*"; }
t() { local n="$1" o; shift; if o=$(bash -c "$(declare -f as); $*" 2>&1); then ok "$n"; else bad "$n :: $(echo "$o" | tail -3 | tr '\n' ' ' | cut -c1-300)"; fi; }
wait_for() { local c s="${2:-60}"; c="$(declare -f as); $1"; for _ in $(seq 1 "$s"); do bash -c "$c" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
OWNER="$(python3 -I -c 'import json;print(json.load(open("/etc/stumf-os/install.json"))["user"])' 2>/dev/null || echo stumf)"
export OWNER
as() { local u; u=$(id -u "$OWNER"); runuser -u "$OWNER" -- env XDG_RUNTIME_DIR=/run/user/$u DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$u/bus HOME="$(getent passwd "$OWNER" | cut -d: -f6)" "$@"; }
finish() { say "$N checks, $F failed"; [ "$F" = 0 ] && say "@@done ok" || say "@@done failed"; sync; }
# nobody sits in front of a test machine: its first start (stumfos/first.py) counts as seen, unless a script looks at it itself (FIRST=keep)
[ "${FIRST:-}" = keep ] || { stumf-os device seen; as systemctl --user stop stumf-first.service; } >/dev/null 2>&1 &
