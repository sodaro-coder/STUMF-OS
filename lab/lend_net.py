#!/usr/bin/env python3
"""Lent power over the real internet, with only the link word between the two sides: no address, no open port, and through relays alone.

    lab/lend_net.py guest WORD      a PC that lends: it waits at the desk and then answers until it's told goodbye
    lab/lend_net.py owner WORD [N]  the other end: links N of them (1), asks, breaks the line, asks again, says goodbye
    lab/lend_net.py both            two PCs at one desk and the owner, all here, with a word made now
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
from stumfos import lend, lend_client as C, lend_core as K  # noqa: E402

PROGRAM = os.environ["STUMF_PIPE"]
bad = []


def t(what, ok, more=""):
    print(("PASS " if ok else "FAIL ") + what + (f"  ({more})" if more else ""), flush=True)
    if not ok:
        bad.append(what)


def guest(word):
    from tests.test_lend import Child
    d = Path(tempfile.mkdtemp())
    lend.VAR, lend.RUN, lend.SOCK = d / "var", d / "run", d / "s"
    lend.refuse = lambda program=None: ""
    os.environ["STUMF_LEND_TEST_HAS"] = "1"
    pipe = Child()
    L = lend.Lend(pipe, "tests.stand_brain", program=PROGRAM, stay=True)
    import socket
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(lend.SOCK))
    s.listen(8)
    threading.Thread(target=L.answer, args=(s,), daemon=True).start()
    lend.link(word)
    end, last, paired = time.time() + 900, "", False
    while time.time() < end:
        x = lend.state()
        now = f"{x.get('short')} | {x.get('pipe')}"
        if now != last:
            print(time.strftime("%T"), "guest:", now, flush=True)
            last = now
        paired = paired or x["paired"]
        if paired and not x["paired"]:
            t("the guest PC was told goodbye and forgot everything", [x.name for x in lend.VAR.iterdir()] == ["number"])
            break
        time.sleep(.3)
    else:
        t("the STUMF with the word came", False)
    pipe.set("")


def owner(word, many=1):
    d, t0, got = Path(tempfile.mkdtemp()), time.time(), []
    while len(got) < many and time.time() - t0 < 700:
        dev = C.visit_desk(word, "Test", PROGRAM, d)
        if dev:
            print(time.strftime("%T"), f"owner: {dev['name']} {dev['pc']} after {time.time() - t0:.0f} s", flush=True)
            got.append(dev)
    t(f"{many} linked with only the word", len(got) == many, f"{time.time() - t0:.0f} s")
    for dev in got[1:]:
        s = came(dev)
        t("the next one answers beside the first", s["ok"] and C.state(got[0])["ok"], json.dumps(s)[:200])
        t("goodbye to it", C.bye(dev)["ok"] or C.bye(dev)["ok"])
    return one(got[0], d) if got else None


def came(dev):
    for _ in range(30):
        s = C.state(dev)
        if s["ok"]:
            break
        time.sleep(1)
    return s


def one(dev, d):
    said = lambda x: C._way(x["pipe"], x["key"]).about.get(x["id"], "")          # noqa: E731
    s = came(dev)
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
        t("20 questions", True, f"middle {sorted(S)[10] * 1000:.0f} ms, slowest {max(S) * 1000:.0f} ms, {said(dev)}")
    t("through a relay alone, so neither side learns the other's address", said(dev) == "connected through a relay", said(dev))
    big = "x" * 150_000
    r = C.ask(dev, [{"role": "user", "content": json.dumps({"say": big})}], 20)
    t("150 KB there and back", r["ok"] and big in r["text"], r.get("why", ""))
    C.close()
    a = time.time()
    ok = False
    while time.time() - a < 90 and not ok:
        ok = C.state(dev)["ok"]
    t("after the line was cut it's found again", ok, f"{time.time() - a:.0f} s")
    eve = {**dev, "key": str(C._key(d / "eve.key"))}
    t("another key with the right password is turned away", C.state(eve)["why"] == "away", said(eve))
    C.close()
    t("goodbye", C.bye(dev)["ok"] or C.bye(dev)["ok"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "both":
        w = K.new_word()
        G = [subprocess.Popen([sys.executable, __file__, "guest", w]) for _ in range(2)]
        owner(w, 2)
        bad += ["guest" for g in G if g.wait(60)]
    elif what == "guest":
        guest(sys.argv[2])
    else:
        owner(sys.argv[2], *map(int, sys.argv[3:]))
    print(f"{len(bad)} failed", flush=True)
    sys.exit(bool(bad))
