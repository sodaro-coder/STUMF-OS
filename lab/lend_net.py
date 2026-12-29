#!/usr/bin/env python3
"""Lent power over the real internet, with only a code between the two sides: no address, no open port.

    lab/lend_net.py guest CODE      a PC that lends: it waits for the code and then answers until it's told goodbye
    lab/lend_net.py owner CODE      the other end: pairs, asks, breaks the line, asks again, says goodbye
    lab/lend_net.py both            both here, with a code made now
STUMF_PIPE says where stumf-pipe is. The AI is a stand-in: this is about the way there."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stumfos import lend, lend_client as C  # noqa: E402

PROGRAM = os.environ["STUMF_PIPE"]
bad = []


def t(what, ok, more=""):
    print(("PASS " if ok else "FAIL ") + what + (f"  ({more})" if more else ""), flush=True)
    if not ok:
        bad.append(what)


def guest(code):
    from tests.test_lend import Child
    d = Path(tempfile.mkdtemp())
    lend.VAR, lend.RUN, lend.SOCK = d / "var", d / "run", d / "s"
    lend.refuse, lend.new_code = (lambda program=None: ""), (lambda: code)
    os.environ["STUMF_LEND_TEST_HAS"] = "1"
    pipe = Child()
    L = lend.Lend(pipe, "tests.stand_brain", program=PROGRAM, stay=True)
    import socket
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(lend.SOCK))
    s.listen(8)
    threading.Thread(target=L.serve, args=(s,), daemon=True).start()
    lend.code()
    end, last, paired = time.time() + 900, "", False
    while time.time() < end:
        x = lend.state()
        now = f"{x.get('text')} | {x.get('pipe')}"
        if now != last:
            print(time.strftime("%T"), "guest:", now, flush=True)
            last = now
        paired = paired or x["paired"]
        if paired and not x["paired"]:
            t("the guest PC was told goodbye and forgot everything", not list(lend.VAR.iterdir()))
            break
        time.sleep(.3)
    else:
        t("somebody came with the code", False)
    pipe.set("")


def owner(code):
    d = Path(tempfile.mkdtemp())
    t0 = time.time()
    try:
        dev = C.pair(code, "Test", PROGRAM, d, wait=600)
    except C.Problem as e:
        return t("pairing with only the code", False, str(e))
    t("pairing with only the code", True, f"{time.time() - t0:.0f} s, {dev['name']}")
    for _ in range(30):
        s = C.state(dev)
        if s["ok"]:
            break
        time.sleep(1)
    t("its state comes over the lasting way", s["ok"], json.dumps(s)[:300])
    S = []
    for k in range(20):
        a = time.time()
        r = C.ask(dev, [{"role": "user", "content": json.dumps({"say": f"answer {k}"})}], 20)
        S.append(time.time() - a)
        if not r["ok"] or f"answer {k}" not in r["text"]:
            t(f"question {k}", False, json.dumps(r))
            break
    else:
        time.sleep(6)
        t("20 questions", True, f"middle {sorted(S)[10] * 1000:.0f} ms, slowest {max(S) * 1000:.0f} ms, {C._way(dev).said}")
    big = "x" * 150_000
    r = C.ask(dev, [{"role": "user", "content": json.dumps({"say": big})}], 20)
    t("150 KB there and back", r["ok"] and big in r["text"], r.get("why", ""))
    C.close(dev)
    a = time.time()
    ok = False
    while time.time() - a < 90 and not ok:
        ok = C.state(dev)["ok"]
    t("after the line was cut it's found again", ok, f"{time.time() - a:.0f} s")
    eve = {**dev, "key": str(C._key(d / "eve.key"))}
    C.close(dev)
    t("another key with the right password is turned away", C.state(eve)["why"] == "away", C._way(eve).said)
    C.close()
    t("goodbye", C.bye(dev)["ok"] or C.bye(dev)["ok"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "both":
        c = lend.new_code()
        g = subprocess.Popen([sys.executable, __file__, "guest", c])
        owner(c)
        bad += ["guest"] if g.wait(60) else []
    else:
        {"guest": guest, "owner": owner}[what](lend.clean(sys.argv[2]))
    print(f"{len(bad)} failed", flush=True)
    sys.exit(bool(bad))
