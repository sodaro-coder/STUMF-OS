#!/bin/bash
# Lent power with its real units, account and limits, on a computer with systemd that may be changed (GitHub's own, or a test PC): what the kernel really
# gives it while nobody and while somebody is there, how fast that changes, and what it can't reach. The AI is a stand-in that wants every processor.
#     sudo lab/lend_share.sh /path/to/stumf-pipe
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"; pipe="${1:?where is stumf-pipe}"; o="$here/image/overlay"; bad=0; n="$(nproc)"
t() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; bad=$((bad+1)); fi; }
[ -e /usr/lib/stumf-os/deployment.json ] || {          # not STUMF OS itself: its files for this part, as the image has them
  install -d /usr/lib/stumf-os; cp -r "$here/stumfos" /usr/lib/stumf-os/; install -D -m 0755 "$pipe" /usr/lib/stumf-os/bin/stumf-pipe; install -m 0755 "$o/usr/bin/stumf-os" /usr/bin/stumf-os
  cp "$o"/usr/lib/systemd/system/{stumf-lend*,stumflend.slice} /etc/systemd/system/
  install -d /etc/sysusers.d; grep stumf-lend "$o/usr/lib/sysusers.d/stumf-os.conf" >/etc/sysusers.d/stumf-lend.conf; systemd-sysusers; }
mkdir -p /etc/systemd/system/stumf-lend.service.d
cp "$here/tests/stand_brain.py" /usr/lib/stumf-os/stumfos/brain.py; chmod -R a+rX /usr/lib/stumf-os
printf '[Service]\nEnvironment=STUMF_LEND_TEST_HAS=1\n' >/etc/systemd/system/stumf-lend.service.d/test.conf
install -d /var/lib/stumf-os; [ -e /var/lib/stumf-os/device.json ] || { mine=1; echo '{"mode": "guest", "name": "STUMF OS PC 01234567", "id": "01234567"}' >/var/lib/stumf-os/device.json; }
systemctl daemon-reload; systemctl start stumf-lend.socket stumf-lend.path
trap 'systemctl stop lend-hog 2>/dev/null; rm -f /run/systemd/sessions/lendtest /usr/lib/stumf-os/stumfos/brain.py; rm -rf /etc/systemd/system/stumf-lend.service.d; stumf-os lend stop; [ -z "${mine:-}" ] || rm -f /var/lib/stumf-os/device.json' EXIT
word="$(cd "$here" && python3 -c 'from stumfos import lend_core; print(lend_core.new_word())')"; said="$(stumf-os lend link "$word")"; echo "$said"
t "it waits for its STUMF, in a service that runs as its own account" 'grep -q "^Waiting for" <<<"$said" && [ "$(stat -c %U /proc/$(systemctl show -P MainPID stumf-lend)/)" = stumf-lend ]'
t "the number of its board is only for that account" '[ "$(stat -c "%U %a" /run/stumf-lend/board)" = "stumf-lend 600" ]'
w="$(mktemp -d)"
cat >"$w/own.py" <<'P'
import json, os, sys, threading, time
sys.path.insert(0, sys.argv[1])
from stumfos import lend, lend_client as C
from tests.test_lend import q
bad = 0
def t(what, ok, more=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", what, f"  ({more})" if more else "", flush=True)
end, dev = time.monotonic() + 300, None
while not dev and time.monotonic() < end:
    dev = C.visit_desk(sys.argv[2], "Test", sys.argv[3], sys.argv[4])
t("somebody was at the desk", dev)
while not C.state(dev)["ok"] and time.monotonic() < end: time.sleep(1)
t("paired through the real units", C.state(dev)["ok"], json.dumps(lend.state())[:400])
p = json.loads(C.ask(dev, q(probe=1), 10).get("text") or "{}")
t("the AI's corner: not root, no internet, no home folder, can't write outside, can't read passwords", p and p["uid"] and not any(p[k] for k in ("internet", "homes", "root", "write", "shadow")), json.dumps(p))
cage = lend.Path("/sys/fs/cgroup/stumflend.slice/stumf-lend.service/work")
t("it has a cgroup of its own that the service may change by itself", (cage / "cpu.max").exists() and "/work" in p.get("cgroup", ""))
n = os.cpu_count()
def used(secs):
    f = lambda: int((cage / "cpu.stat").read_text().split()[1]) / 1e6
    a, b = f(), time.monotonic(); time.sleep(secs); return (f() - a) / (time.monotonic() - b) / n * 100
session = lend.Path("/run/systemd/sessions/lendtest")
def somebody(yes):
    session.parent.mkdir(exist_ok=True)
    session.write_text("UID=4242\nCLASS=user\nSTATE=active\nSEAT=seat0\nTYPE=wayland\n") if yes else session.unlink(missing_ok=True)
R = []
threading.Thread(target=lambda: R.append(C.ask(dev, q(burn=75), 10)), daemon=True).start()
time.sleep(3); a = used(5)
t("nobody there, nothing else to do: all of it", a > 88, f"{a:.1f}% of {n} processors")
somebody(True); t0 = time.monotonic()
while "max" in (cage / "cpu.max").read_text() and time.monotonic() - t0 < 5: time.sleep(.02)
d = time.monotonic() - t0
t("somebody comes in the middle of an answer: less within 2 seconds", d < 2, f"{d:.2f} s, now {(cage / 'cpu.max').read_text().strip()}")
time.sleep(.5); b = used(8)
t("somebody there: 30%", 27 <= b <= 32, f"{b:.1f}%")
os.system(f"systemd-run --quiet --collect --unit=lend-hog --slice=user.slice sh -c 'for i in $(seq {2 * n}); do while :; do :; done & done; wait'")
time.sleep(2); c = used(10)
t("somebody there who wants every processor himself: still 30%", 26 <= c <= 32, f"{c:.1f}%")
os.system("systemctl stop lend-hog"); somebody(False); time.sleep(1.5); e = used(4)
t("gone again: all of it", e > 88, f"{e:.1f}%")
t0 = time.monotonic(); s = lend.pause("always")
while not R and time.monotonic() - t0 < 5: time.sleep(.02)
t("paused in the middle of an answer: it ends at once", R and R[0].get("why") == "paused" and time.monotonic() - t0 < 2 and not (cage / "cgroup.procs").read_text().split(), f"{time.monotonic() - t0:.2f} s {R}")
os.system("systemctl restart stumf-lend"); time.sleep(4)
t("paused stays paused after the service starts again, and the other PC sees it", any(C.state(dev).get("share", {}).get("why") == "paused" or time.sleep(1) for _ in range(30)))
lend.resume()
t("and goes on", C.ask(dev, q(say="again"), 10).get("text", "").startswith("again"))
r = os.popen("journalctl -b -u stumf-lend -u stumf-lend-pipe -u stumf-lend-get --no-pager -o cat").read()
t("nothing of a question in the log", "burn" not in r and "again" not in r, f"{len(r)} letters")
t("goodbye", C.bye(dev)["ok"]); time.sleep(3)
t("nothing is left", not set(os.listdir("/var/lib/stumf-lend")) - {"number"}, str(os.listdir("/var/lib/stumf-lend")))
sys.exit(bad)
P
python3 "$w/own.py" "$here" "$word" "$pipe" "$w"; bad=$((bad+$?))
stumf-os lend link "$word" >/dev/null; systemctl restart stumf-lend; sleep 2
t "waiting goes on after a start of the service" 'stumf-os lend state | grep -q "^Waiting for"'
stumf-os lend stop; t "stopped here, the stick's line doesn't start it again" 'install -d /run/stumf-os && echo "STUMF link $word" >/run/stumf-os/link && systemctl restart stumf-lend.path stumf-lend && sleep 3 && [ ! -e /run/stumf-os/link ] && stumf-os lend state | grep -q "^Not sharing"'
t "the way there closed with it" '! systemctl -q is-active stumf-lend-pipe'
[ "$bad" = 0 ] || journalctl -b -u stumf-lend -u stumf-lend-pipe -u stumf-lend-get -u stumf-lend.socket --no-pager | tail -40
echo "$bad failed on $n processors"; exit "$((bad > 0))"
