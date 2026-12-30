"""Lent power (stumfos/lend.py) and its other end (stumfos/lend_client.py), on made-up PCs: pairing, the door, the share, pausing, and what is never written down.
With STUMF_PIPE=/path/to/stumf-pipe everything goes through the real program; without it through tests/stand_pipe.py."""
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import lend, lend_client as C, lend_core as K
from stumfos.common import Stop

HERE = Path(__file__).resolve().parent
REAL = bool(os.environ.get("STUMF_PIPE"))
PROGRAM = os.environ.get("STUMF_PIPE") or str(HERE / "stand_pipe.py")
WORD = "R8EF-CTWC-GCWS"
GB16 = {"total": 16000, "available": 9000, "used": 7000}


class Child(lend.Pipe):
    """The pipe as a child of the test instead of a unit of its own."""

    def __init__(self):
        self.p, self.words = None, ""

    def set(self, words):
        super().set(words)
        self.go(words, lend.RUN / "pipe.txt")

    def go(self, words, says):
        if self.p:
            self.p.terminate()
            self.p.wait(5)
            self.p.stdin.close()
            self.p = None
        self.words = words
        if words:
            with open(says, "w") as f:
                self.p = subprocess.Popen([PROGRAM, *words.split()], stderr=f, stdin=subprocess.PIPE)          # it ends when the test does, however that happens


class PC(unittest.TestCase):
    """One guest PC in a folder, with nobody at it, and one owner beside it."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="lend-"))
        self.root = self.d / "root"
        for x in ("var", "run", "owner", "root/run/systemd/sessions", "root/dev", "look"):
            (self.d / x).mkdir(parents=True)
        P = [mock.patch.object(lend, "VAR", self.d / "var"), mock.patch.object(lend, "RUN", self.d / "run"), mock.patch.object(lend, "SOCK", self.d / "s"),
             mock.patch.dict(os.environ, {"STUMF_PIPE_TEST_FOLDER": str(self.d / "look"), "STUMF_LEND_TEST_HAS": "1"}),
             mock.patch.object(lend, "refuse", lambda program=None: ""), mock.patch.object(K, "AFTER", .3)]
        for p in P:
            p.start()
            self.addCleanup(p.stop)
        self.temp, self.mem = 50.0, dict(GB16)
        self.pipe = Child()
        self.L = self.make()
        self.addCleanup(self.clean)

    def make(self):
        L = lend.Lend(self.pipe, "tests.stand_brain", lend.Eyes(self.root, lambda: self.temp, lambda: self.mem), lend.Cage(Path("/proc/none")), PROGRAM, stay=True)
        s = socket.socket(socket.AF_UNIX)
        lend.SOCK.unlink(missing_ok=True)
        s.bind(str(lend.SOCK))
        s.listen(8)
        self.door = s
        threading.Thread(target=L.answer, args=(s,), daemon=True).start()
        return L

    def clean(self):
        C.close()
        self.L.stay, self.L.link_, self.L.pair_, self.L.desk = False, {}, {}, {}
        self.L.used = -1e9
        self.L.worker.end()
        self.L.web.shutdown()
        self.L.web.server_close()
        self.door.close()
        self.pipe.set("")
        shutil.rmtree(self.d, ignore_errors=True)

    def visit(self, who="Sam", folder="owner", wait=20):
        """STUMF looks at the desk until somebody is there."""
        end = time.time() + wait
        while time.time() < end:
            dev = C.visit_desk(WORD, who, PROGRAM, self.d / folder)
            if dev:
                return dev
            time.sleep(.2)
        return None

    def pair(self, who="Sam"):
        r = lend.link(WORD)
        self.assertTrue(r["ok"], r)
        dev = self.visit(who)
        self.assertTrue(dev, "nobody was at the desk")
        self.come(dev)
        return dev

    def come(self, dev):
        """The first word over the lasting way."""
        end = time.time() + 20
        while not C.state(dev, 10)["ok"]:
            self.assertLess(time.time(), end, "the lasting way never opened")
            time.sleep(.1)

    def somebody(self, **more):
        (self.root / "run/systemd/sessions/2").write_text("UID=1000\nCLASS=user\nSTATE=active\nSEAT=seat0\nTYPE=wayland\n" + "".join(f"{k}={v}\n" for k, v in more.items()))

    def web(self, method, path, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", self.L.port, timeout=30)
        c.request(method, path, body, {k.replace("_", "-"): v for k, v in h.items()})
        r = c.getresponse()
        t = r.read()
        c.close()
        return r.status, json.loads(t or b"{}")


def q(**d):
    return [{"role": "user", "content": json.dumps(d)}]


class Linking(PC):
    def test_the_whole_way(self):
        self.assertEqual((lend.state()["paired"], lend.state()["short"]), (False, "Not sharing"))
        r = lend.link(WORD)
        self.assertEqual((r["paired"], r["waiting"], r["short"]), (False, True, "Waiting for your STUMF"))
        dev = self.visit("Sam\u202e|\n x")
        self.assertRegex(dev["token"], "^[0-9a-f]{64}$")
        self.come(dev)
        s = lend.state()
        self.assertEqual((s["paired"], s["who"], s["percent"], s["waiting"], s["came"], s["short"]), (True, "Sam x", 100, False, True, "Sharing 100% with Sam x"))
        self.assertIn("--allow " + C.own_id(PROGRAM, self.d / "owner"), self.pipe.words)
        self.assertIn("--relay-only", self.pipe.words)
        self.assertEqual(sorted(x.name for x in (self.d / "var").iterdir()), ["key", "number", "paired.json"])      # the word isn't kept once it has done its work
        r = C.ask(dev, q(say="hello"), 50)
        self.assertEqual((r["ok"], r["text"], r["model"]), (True, "hello share=100", "stand-in"))
        self.assertTrue(set(r) <= {"ok", "text", "tokens", "secs", "model", "used_s"}, r)
        with mock.patch.object(self.L.cage, "cpu", side_effect=[2.0, 5.5]):
            self.assertEqual(C.ask(dev, q(say="hello"), 50)["used_s"], 3.5)
        with mock.patch.object(self.L.cage, "cpu", return_value=0.0):
            self.assertNotIn("used_s", C.ask(dev, q(say="hello"), 50), "a system that can't count says nothing")
        g = C.state(dev)
        self.assertEqual((g["share"], g["done"]["jobs"], g["ai"]["state"]), ({"percent": 100, "why": "idle"}, 3, "ready"))
        self.assertEqual((g["v"], g["pc"], g["system"]), (2, dev["pc"], "STUMF OS"))
        self.assertNotIn("folder", g["ai"])                                  # only what the contract names goes out
        self.assertTrue(C.bye(dev)["ok"])
        time.sleep(1.6)
        s = lend.state()
        self.assertEqual((s["paired"], s["percent"], s["stopped"]), (False, 0, False))
        self.assertIn("Sam", s["text"])
        self.assertEqual(sorted(x.name for x in (self.d / "var").iterdir()), ["number"])
        self.assertEqual(C.state(dev, 5)["ok"], False)

    def test_typing_is_forgiving_and_a_line_brings_the_id(self):
        self.assertRegex(lend.new_word(), r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
        for t in ("r8ef ctwc-gcws", " R8EFCTWCGCWS ", "r8ef\u2013ctwc\u2013gcws", "R8EF.CTWC.GCWS"):
            self.assertEqual((lend.clean(t), C.clean(t)), ("R8EFCTWCGCWS",) * 2, t)
        for t in ("oil0 aaaa-bbbb", "OOOO-IIII-LLLL", "short", "UUUU-UUUU-UUUU", "R8EF-CTWC-GCW\u00e9", "", None):
            self.assertEqual(lend.clean(t), C.clean(t))
        self.assertEqual((lend.clean("oil0 aaaa-bbbb"), lend.clean("UUUU-AAAA-BBBB")), ("0110AAAABBBB", ""))
        self.assertEqual([lend.shown(x) for x in ("r8", "r8efc", "r8ef-ctwcgcw")], ["R8", "R8EF-C", "R8EF-CTWC-GCW"])
        i = "ab" * 32
        self.assertEqual(lend.read_line(f"\ufeffhello\r\nstumf LINK r8ef-ctwc-gcws {i.upper()}\r\n"), ("R8EFCTWCGCWS", i))
        self.assertEqual(lend.read_line(WORD), ("R8EFCTWCGCWS", ""))
        self.assertEqual(lend.read_line(lend.line(WORD, i)), ("R8EFCTWCGCWS", i))
        for t in ("", "STUMF link", "Dear Sir, welcome to it", "STUMF link R8EF-CTWC-GCWS 1234"):
            self.assertEqual(lend.read_line(t), ("", ""), t)
        self.assertIn("12 letters", lend.link("R8EF-CTWC")["error"])
        self.assertEqual(lend.read_line(C.line(WORD, PROGRAM, self.d / "owner")), ("R8EFCTWCGCWS", C.own_id(PROGRAM, self.d / "owner")))
        self.assertIn("ok", lend.link(C.line(WORD, PROGRAM, self.d / "owner")))
        self.assertIn("--allow", self.pipe.words)
        self.assertIsNone(self.visit("Eve", "eve", 1))                       # another STUMF that found the word
        self.assertTrue(self.visit())

    def test_nobody_at_the_desk(self):
        self.assertIsNone(C.visit_desk(WORD, "Sam", PROGRAM, self.d / "owner", 5))
        with self.assertRaises(C.Problem):
            C.visit_desk("R8EF", "Sam", PROGRAM, self.d / "owner")
        self.assertTrue(lend.link("AAAA-BBBB-CCCC").get("waiting"))                                        # a wrong word: nobody comes, and after a while it says so
        self.assertIsNone(C.visit_desk(WORD, "Sam", PROGRAM, self.d / "owner", 5))
        self.assertIn("up to 5 minutes", lend.state()["text"])
        self.L.desk["since"] -= K.LONGER + 1
        self.assertIn("type it again", lend.state()["text"])
        self.assertTrue(lend.link(WORD)["waiting"])
        self.assertTrue(self.visit())

    def test_a_pc_steps_away_from_the_desk_and_comes_back(self):
        lend.link(WORD)
        with mock.patch.object(K, "AWAY", (1.5, 1.6)):
            self.L.desk["until"] = 0
            time.sleep(1)
            self.assertEqual((self.pipe.p, lend.state()["waiting"]), (None, True))
            time.sleep(1.8)
            self.assertIsNotNone(self.pipe.p)
        self.assertTrue(self.visit())

    def test_five_wrong_tries_close_the_desk_for_a_minute(self):
        lend.link(WORD)
        _, secret = K.derive(WORD)
        i, n = "a" * 64, "b" * 32
        good = {"v": 2, "id": i, "who": "Sam", "n": n, "mac": K.sign(secret, "pair", i, "Sam", n)}
        for bad in ({**good, "mac": "0" * 64}, {**good, "who": "Eve"}, {**good, "v": 1}, {**good, "extra": 1}):
            self.assertEqual(self.web("POST", "/pair", json.dumps(bad), Content_Type="application/json"), (403, {"ok": False, "why": "wrong"}))
        self.assertTrue(self.L.desk["sits"])
        self.web("POST", "/pair", json.dumps({**good, "mac": None}), Content_Type="application/json")
        self.assertEqual(self.web("POST", "/pair", json.dumps(good), Content_Type="application/json"), (403, {"ok": False, "why": "not waiting"}))
        self.assertIsNone(self.pipe.p)                                       # the way in is closed
        self.L.desk["until"] -= K.REST                                       # and opens again by itself
        self.assertTrue(self.visit())

    def test_who_knew_the_word_but_never_came_back_gets_nothing(self):
        lend.link(WORD)
        self.assertTrue(self.visit())
        self.assertTrue(lend.state()["paired"])
        time.sleep(.5)
        self.L.opened -= K.CONFIRM + 5
        time.sleep(1.2)
        s = lend.state()
        self.assertEqual((s["on"], s["paired"], s["waiting"], s["percent"]), (True, False, True, 0), s)
        self.come(self.visit())                                              # the word is still good
        self.assertFalse((lend.VAR / "link.json").exists())

    def test_another_key_is_turned_away_and_a_restart_keeps_the_pairing(self):
        dev = self.pair()
        eve = {**dev, "key": str(C._key(self.d / "eve.key"))}
        C.close()
        self.assertEqual(C.state(eve, 8)["why"], "away")                     # even with the right password
        C.close()
        self.again()
        self.come(dev)

    def again(self):
        """The service ends and starts, as at a start of the PC."""
        self.L.web.shutdown()
        self.L.web.server_close()
        self.door.close()
        self.L.stay, self.L.link_, self.L.pair_, self.L.desk, self.L.used = False, {}, {}, {}, -1e9
        self.L = self.make()

    def test_waiting_goes_on_after_a_restart(self):
        lend.link(WORD)
        self.again()
        self.assertTrue(lend.state()["waiting"])
        self.come(self.visit())

    def test_the_same_pc_is_the_same_device(self):
        (lend.RUN / "board").write_text("4C4C4544-0042-3510-8052-b4c04f4d3232".lower())
        a = self.pair()
        lend.stop()
        self.assertTrue(lend.state()["stopped"])
        self.assertIn("stopped on this PC", lend.tell(do="link", line=WORD, by_hand=False)["error"])       # not by itself
        b = self.pair()                                                      # by hand it is
        self.assertFalse(lend.state()["stopped"])
        _, secret = K.derive(WORD)
        self.assertEqual({a["pc"], b["pc"]}, {K.sign(secret, "pc", "4c4c4544-0042-3510-8052-b4c04f4d3232")[:16]})
        self.assertNotEqual((a["id"], a["token"]), (b["id"], b["token"]))    # but nobody can connect the two
        self.assertEqual(K.board("4C4C4544-0042-3510-8052-B4C04F4D3232", "x"), "4c4c4544-0042-3510-8052-b4c04f4d3232")
        for u in ("03000200-0400-0500-0006-000700080009", "ffffffff-ffff-ffff-ffff-ffffffffffff", "00000000-0000-0000-0000-000000000000", "", "Not Settable"):
            self.assertEqual(K.board(u, "PF2ABC9X"), "PF2ABC9X", u)
            self.assertEqual(K.board(u, "To be filled by O.E.M."), "")
            self.assertEqual(K.board(u, "Default string"), "")

    def test_one_at_a_time_and_other_words(self):
        dev = self.pair()
        self.assertIn("already shares its power with Sam", lend.link("AAAA-BBBB-CCCC")["error"])
        self.assertTrue(C.state(dev)["ok"])                                  # a new word changes nothing for who is linked
        self.assertIsNone(C.visit_desk(WORD, "Sam", PROGRAM, self.d / "owner", 5))

    def test_several_wait_at_one_desk(self):
        other = self.d / "two"

        class Folder(lend.Linux):
            folder, short = other / "var", other / "run"

        class Way(Child):
            def set(self, words):
                self.go(words, other / "pipe.txt")
        pipe = Way()
        with mock.patch.object(lend, "Linux", Folder):
            two = lend.Lend(pipe, "tests.stand_brain", lend.Eyes(self.root, lambda: 50, lambda: self.mem), lend.Cage(Path("/proc/none")), PROGRAM, stay=True)
        with mock.patch.object(K, "SITS", 5 if REAL else 1), mock.patch.object(K, "AWAY", (3, 5) if REAL else (.3, .8)):
            lend.link(WORD)
            two.link(WORD)
            t = threading.Thread(target=two.serve, daemon=True)
            t.start()
            got = [self.visit(wait=60), self.visit(wait=60)]
        self.assertEqual(len({d["id"] for d in got}), 2)
        self.assertTrue(self.L.pair_ and two.pair_)
        two.stay, two.link_, two.pair_, two.used = False, {}, {}, -1e9
        t.join(5)
        two.web.shutdown()
        two.web.server_close()
        pipe.set("")

    def test_a_full_drive(self):
        lend.link(WORD)
        real = K.save

        def full(f, d, private=False):
            if f.parent == lend.VAR:
                raise OSError(28, "No space left on device")
            real(f, d, private)
        with mock.patch.object(K, "save", full):
            with self.assertRaises(C.Problem):
                C.visit_desk(WORD, "Sam", PROGRAM, self.d / "owner")
            self.assertTrue(lend.state()["waiting"])
        dev = self.visit()
        self.come(dev)
        with mock.patch.object(K, "save", full):
            self.assertTrue(C.ask(dev, q(say="x"), 10)["ok"])
            self.assertEqual(lend.pause(1)["why"], "paused")                 # whoever sits there can always pause and stop it
            self.assertFalse(lend.stop()["paired"])
            self.assertIn("full", lend.link(WORD)["error"])
        self.assertEqual([x for x in lend.VAR.iterdir() if x.name.startswith(".")], [])

    def test_not_on_the_owners_own_pc(self):
        with mock.patch.object(lend, "refuse", lambda program=None: "This is one of the owner's own PCs."):
            self.assertIn("own PCs", lend.link(WORD)["error"])


class TheDoor(PC):
    def setUp(self):
        super().setUp()
        self.dev = self.pair()
        self.h = {"Authorization": "Bearer " + self.dev["token"]}

    def test_only_with_the_password(self):
        self.assertEqual(self.web("GET", "/state")[0], 401)
        self.assertEqual(self.web("GET", "/state", Authorization="Bearer " + "0" * 64)[0], 401)
        self.assertEqual(self.web("POST", "/bye", "{}", Content_Type="application/json")[0], 401)
        self.assertEqual(self.web("GET", "/state", **self.h)[0], 200)
        for f in self.d.rglob("*"):                                          # the PC keeps only its fingerprint
            if f.is_file() and "owner" not in f.parts:
                self.assertNotIn(self.dev["token"].encode(), f.read_bytes(), f)

    def test_a_web_page_in_the_guests_browser_gets_nothing(self):
        j = {"Content_Type": "application/json", **self.h}
        for h in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Referer": "https://evil.example/"}, {"Sec_Fetch_Site": "cross-site"}, {"Host": "evil.example"}, {"Cookie": "a=b"}):
            self.assertEqual(self.web("POST", "/ask", "{}", **{**j, **h})[0], 403, h)
        self.assertEqual(self.web("POST", "/ask", "{}", **{**self.h, "Content_Type": "text/plain"})[0], 400)
        c = http.client.HTTPConnection("127.0.0.1", self.L.port, timeout=5)
        c.request("OPTIONS", "/ask", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        r = c.getresponse()
        self.assertEqual((r.status, r.getheader("Access-Control-Allow-Origin")), (501, None))
        c.close()

    def test_questions_that_arent(self):
        ok = {"id": "1", "messages": q(say="x"), "max_tokens": 10}
        for bad, why in (({**ok, "max_tokens": 1501}, "bad max_tokens"), ({**ok, "max_tokens": True}, "bad max_tokens"), ({**ok, "messages": []}, "bad messages"), ({**ok, "messages": [{"role": "tool", "content": ""}]}, "bad messages"),
                         ({**ok, "messages": [{"role": "user", "content": [{"image": 1}]}]}, "bad messages"), ({**ok, "model": "/etc/passwd"}, "bad question"), ({**ok, "schema": "x"}, "bad schema"),
                         ({**ok, "messages": [{"role": "user", "content": "x" * 180001}]}, "too much text"), ({k: v for k, v in ok.items() if k != "id"}, "bad question")):
            self.assertEqual(self.web("POST", "/ask", json.dumps(bad), Content_Type="application/json", **self.h), (400, {"ok": False, "why": why}))
        for raw in ("[]", "{", '{"id": NaN}', "[" * 100000, "x" * 200001, b"\xff\xfe"):
            self.assertEqual(self.web("POST", "/ask", raw, Content_Type="application/json", **self.h)[0], 400)
        self.assertEqual(self.web("GET", "/ask", **self.h)[0], 404)
        self.assertEqual(self.web("GET", "/state/../ask", **self.h)[0], 404)

    def test_too_often(self):
        got = {self.web("GET", "/state", Authorization="Bearer x")[0] for _ in range(35)}
        self.assertEqual(got, {401, 429})
        for _ in range(230):
            self.web("GET", "/state")
        self.assertEqual(self.web("GET", "/state", **self.h)[0], 200)        # somebody else's noise doesn't lock out the right one
        self.assertIn(429, {self.web("GET", "/state", **self.h)[0] for _ in range(240)})

    def test_one_at_a_time_and_the_same_question_isnt_done_twice(self):
        R = {}
        T = [threading.Thread(target=lambda k=k, i=i: R.update({k: C.ask(self.dev, q(sleep=1.5, say=k), 10, id=i)})) for k, i in (("a", "1"), ("b", "2"), ("c", "1"))]
        for t in T:
            t.start()
            time.sleep(.4)
        [t.join() for t in T]
        self.assertEqual((R["a"]["ok"], R["b"]["why"], R["c"]["text"]), (True, "busy", "a share=100"))
        self.assertEqual(C.state(self.dev)["done"]["jobs"], 1)

    def test_nothing_of_a_question_is_ever_written_down(self):
        words = "secret-words-of-a-question"
        self.assertTrue(C.ask(self.dev, q(say=words), 10)["ok"])
        self.assertEqual(C.ask(self.dev, q(fail=1, say=words), 10)["why"], "fault")
        for f in self.d.rglob("*"):
            if f.is_file():
                self.assertNotIn(words.encode(), f.read_bytes(), f)
        self.assertEqual(json.loads((self.d / "var/done.json").read_text())["jobs"], 1)

    def test_its_ai_can_end_and_comes_back(self):
        self.assertTrue(C.ask(self.dev, q(say="1"), 10)["ok"])
        self.L.worker.p.kill()
        time.sleep(.3)
        self.assertTrue(C.ask(self.dev, q(say="2"), 10)["ok"])


class TheShare(PC):
    def share_at(self, now):
        with mock.patch.object(lend, "ticks", lambda: now):
            return self.L.sys.share(now)

    def test_when_somebody_is_there(self):
        E, now, share = self.L.eyes, lend.ticks(), self.share_at
        self.assertEqual(share(now), (100, "idle"))                          # only the sign-in screen
        self.somebody()
        self.assertEqual(share(now), (30, "in use"))                       # a desktop that says nothing about itself
        E.told[1] = (1000, now - 299, False)
        self.assertEqual(share(now), (30, "in use"))
        self.assertEqual(share(now + 2), (100, "idle"))
        E.told[1] = (1000, now - 999, True)                                  # a film or a full screen
        self.assertEqual(share(now), (30, "in use"))
        E.told[1] = (1000, now - 999, False)
        d = self.root / "proc/asound/card0/pcm0p/sub0"
        d.mkdir(parents=True)
        (d / "status").write_text("state: RUNNING\n")
        self.assertEqual(share(now), (30, "in use"))
        (d / "status").write_text("closed\n")
        self.somebody(CLASS="greeter")
        E.told.clear()
        self.assertEqual(share(now), (100, "idle"))
        self.somebody(TYPE="tty", TTY="tty3")
        (self.root / "dev/tty3").touch()
        self.assertEqual(share(now)[0], 30)
        os.utime(self.root / "dev/tty3", (time.time() - 999,) * 2)
        self.assertEqual(share(now)[0], 100)

    def test_an_ai_too_big_for_the_smaller_share_goes_at_once(self):
        with mock.patch.dict(os.environ, {"STUMF_LEND_TEST_BIG": "1"}):
            dev, R = self.pair(), []
            t = threading.Thread(target=lambda: R.append(C.ask(dev, q(sleep=20), 10)))
            t.start()
            time.sleep(1.5)
            self.somebody()
            t0 = time.time()
            t.join(6)
            self.assertLess(time.time() - t0, 2.5)
            self.assertEqual((R[0]["ok"], R[0]["why"]), (False, "in use"))
            self.assertEqual(C.ask(dev, q(say="x"), 10)["text"], "x share=30")

    def test_battery_heat_and_memory(self):
        E, now, share = self.L.eyes, lend.ticks(), self.share_at
        b = self.root / "sys/class/power_supply/BAT0"
        b.mkdir(parents=True)
        (b / "status").write_text("Discharging\n")
        self.assertEqual(share(now), (0, "battery"))
        (b / "status").write_text("Charging\n")
        self.temp = 82
        self.assertEqual(share(now), (0, "hot"))
        self.temp = 75
        self.assertEqual(share(now), (0, "hot"))
        self.temp = 69
        self.assertEqual(share(now), (100, "idle"))
        self.mem["available"] = 700
        self.assertEqual(share(now), (0, "memory"))
        self.mem["available"] = 9000
        self.assertEqual(share(now + 60), (0, "memory"))
        self.assertEqual(share(now + 601), (100, "idle"))

    def test_a_pause_ends_what_is_being_worked_on(self):
        dev = self.pair()
        R = []
        t = threading.Thread(target=lambda: R.append(C.ask(dev, q(burn=20), 10)))
        t.start()
        time.sleep(1.2)
        t0 = time.time()
        s = lend.pause(2)
        t.join(5)
        self.assertLess(time.time() - t0, 2)
        self.assertEqual((R[0]["ok"], R[0]["why"], s["percent"], s["why"]), (False, "paused", 0, "paused"))
        self.assertAlmostEqual(s["until"], time.time() + 7200, delta=10)
        self.assertEqual(C.ask(dev, q(say="x"), 10)["why"], "paused")
        self.assertEqual(C.state(dev)["share"], {"percent": 0, "why": "paused"})
        self.assertEqual(lend.resume()["percent"], 100)
        self.assertTrue(C.ask(dev, q(say="x"), 10)["ok"])

    def test_three_ways_to_pause(self):
        self.pair()
        lend.pause(1)
        self.assertEqual(lend.state()["percent"], 0)
        with mock.patch.object(K.time, "time", lambda t=time.time: t() + 99999):             # setting the clock changes nothing
            self.assertEqual(lend.state()["percent"], 0)
        self.L.pause["ticks"] = lend.ticks() - 1
        self.assertEqual(lend.state()["percent"], 100)
        self.L.pause = {"for": "hours", "boot": "an earlier start", "ticks": 5, "until": time.time() - 1, "secs": 3600}
        self.assertEqual(lend.state()["percent"], 100)
        self.L.pause = {"for": "hours", "boot": "an earlier start", "ticks": 5, "until": time.time() + 9e6, "secs": 3600}
        self.assertAlmostEqual(lend.state()["until"], time.time() + 3600, delta=9)
        self.assertEqual(lend.pause("start")["pause"], "start")
        self.assertEqual(lend.state()["percent"], 0)
        with mock.patch.object(lend, "boot", lambda: "another"):
            self.assertEqual(lend.state()["percent"], 100)
        self.assertEqual(lend.pause("always")["pause"], "always")
        self.assertEqual(json.loads((self.d / "var/pause.json").read_text())["for"], "always")
        for bad in ("soon", 0, -1, 1e9, None):
            self.assertIn("error", lend.pause(bad), bad)
        s = lend.stop()
        self.assertEqual((s["paired"], s["percent"], s["stopped"]), (False, 0, True))
        self.assertEqual(sorted(x.name for x in (self.d / "var").iterdir()), ["number", "stopped"])

    def test_a_touch_is_told_within_two_seconds_while_an_answer_is_written(self):
        """Measured, by the session's own watcher and a worker that would use every processor: how much it gets before and after."""
        run_dir = self.d / "session"
        run_dir.mkdir()
        self.somebody(UID=os.getuid())
        quiet = run_dir / "stumf-quiet"
        quiet.touch()
        os.utime(quiet, (time.time() - 900, time.time() - 900))
        dev, n, cage = self.pair(), os.cpu_count(), self.L.cage
        w = subprocess.Popen([sys.executable, "-m", "stumfos.lend", "here"], cwd=HERE.parent, env={**os.environ, "STUMFOS_LEND_RUN": str(lend.RUN), "STUMFOS_LEND_SOCK": str(lend.SOCK), "XDG_RUNTIME_DIR": str(run_dir)})
        self.addCleanup(lambda: (w.terminate(), w.wait()))
        time.sleep(max(0, 340 - lend.ticks()))                               # nobody can be away for 5 minutes on a computer that started 3 minutes ago (GitHub's)
        end = time.time() + 45
        while (s := lend.state())["percent"] != 100 and time.time() < end:
            time.sleep(.1)
        self.assertEqual(s["percent"], 100, (s, self.L.pc.told if hasattr(self.L, "pc") else ""))
        threading.Thread(target=lambda: C.ask(dev, q(burn=14), 10), daemon=True).start()
        time.sleep(2)

        def used(secs):
            a, t = cage.cpu(), time.monotonic()
            time.sleep(secs)
            return (cage.cpu() - a) / (time.monotonic() - t) / n * 100
        full = used(2)
        quiet.unlink()                                                       # somebody touches the mouse
        t0 = time.monotonic()
        while lend.state()["percent"] != 30 and time.monotonic() - t0 < 5:
            time.sleep(.05)
        self.assertLess(time.monotonic() - t0, 2)
        time.sleep(.3)
        part = used(4)
        print(f"\n  of all {n} processors: {full:.0f}% with nobody there, {part:.1f}% with somebody", end=" ", flush=True)
        self.assertLessEqual(part, 34)
        if full > 85:                                                        # else this computer is busy with something else, which goes first
            self.assertGreaterEqual(part, 24)


class TheCage(unittest.TestCase):
    def test_what_the_kernel_is_told(self):
        """Into a folder instead of the real cgroup; that the kernel does it is tried by lab/lend_share.sh."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        c = lend.Cage(d, 8)
        self.assertTrue(c.real)
        self.assertEqual(((d / "cgroup.subtree_control").read_text(), c.enter()), ("+cpu +memory", str(d / "work/cgroup.procs")))
        f = lambda n: (d / "work" / n).read_text()                           # noqa: E731
        (d / "work/memory.current").write_text(str(2000 << 20))
        self.assertTrue(c.set(100, 16000))
        self.assertEqual((f("cpu.max"), f("memory.max")), ("max 100000", str(12000 << 20)))
        self.assertTrue(c.set(30, 16000))
        self.assertEqual((f("cpu.max"), f("memory.max")), ("240000 100000", str(4800 << 20)))
        (d / "work/memory.current").write_text(str(5000 << 20))
        self.assertFalse(c.set(30, 16000))                                   # holds more than its share: it has to go
        c.sleep(True)
        self.assertEqual(f("cgroup.freeze"), "1")
        c.end()
        self.assertEqual((f("cgroup.kill"), f("cgroup.freeze")), ("1", "0"))


class Graphics(unittest.TestCase):
    def test_the_chips_time_is_kept_to_its_share(self):
        """A made-up chip that works in pieces of 90 ms whenever its program is awake, and finishes a piece also while that sleeps."""
        class Fake:
            real, cpus, percent, asleep = True, 4, 30, False

            def pids(self):
                return [1]

            def sleep(self, yes):
                self.asleep = yes

            def awake(self):
                return True
        for counted in (True, False):
            cage, t, work, left = Fake(), 0.0, 0.0, 0.0
            g = mock.Mock(used=lambda pids, now: work if counted else None, awake=lambda: True)
            d = K.Duty(cage, g)
            while t < 60:
                if left <= 0 and not cage.asleep:
                    left = .09
                if left > 0:
                    work += .01
                    left -= .01
                t += .01
                if round(t * 100) % 4 == 0:
                    d.step(t)
            share = work / t * 100
            self.assertTrue(27 <= share <= (32 if counted else 38), (counted, share))

    def test_reads_the_kernels_own_count(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        for x in ("fd", "fdinfo"):
            (d / "7" / x).mkdir(parents=True)
        for f, c in (("3", 1), ("4", 1), ("5", 2)):
            (d / "7/fd" / f).symlink_to("/dev/dri/renderD128")
            (d / "7/fdinfo" / f).write_text(f"pos:\t0\ndrm-driver:\ti915\ndrm-client-id:\t{c}\ndrm-engine-render:\t{c}500000000 ns\ndrm-engine-capacity-video:\t2\ndrm-engine-copy:\t100 ns\n")
        g = lend.Graphics(d)
        self.assertAlmostEqual(g.used([7], 10), 4.0)                         # client 1 once, client 2 once
        (d / "7/fd/6").symlink_to("/dev/null")
        for f in "345":
            (d / "7/fd" / f).unlink()
        self.assertEqual(g.used([7], 20), 0.0)
        (d / "7/fd/3").symlink_to("/dev/dri/renderD128")
        (d / "7/fdinfo/3").write_text("drm-driver:\tother\n")
        self.assertIsNone(g.used([7], 30))


class Rest(PC):
    def test_the_file_of_the_ai_is_fetched_by_its_own_unit(self):
        with mock.patch.dict(os.environ, {"STUMF_LEND_TEST_HAS": "0"}):
            self.pair()
            for _ in range(80):
                lend.state()
                if (lend.RUN / "want").exists():
                    break
                time.sleep(.1)
            self.assertTrue((lend.RUN / "want").exists())
            with mock.patch.dict(os.environ, {}), mock.patch.dict(sys.modules):
                sys.modules.pop("tests.stand_brain", None)
                lend.get("tests.stand_brain")
            self.assertTrue((lend.VAR / "models/small.gguf").exists())
            self.assertFalse((lend.RUN / "want").exists())
            self.assertEqual(json.loads((lend.RUN / "get.json").read_text())["state"], "here")

    def test_a_pause_stops_the_download_too(self):
        with mock.patch.dict(os.environ, {"STUMF_LEND_TEST_HAS": "0", "STUMF_LEND_TEST_SLOW": "1"}):
            dev = self.pair()
            while not (lend.RUN / "want").exists():
                time.sleep(.1)
            p = subprocess.Popen([sys.executable, "-c", "from stumfos import lend; lend.get('tests.stand_brain')"], cwd=HERE.parent, env={**os.environ, "STUMFOS_LEND_VAR": str(lend.VAR), "STUMFOS_LEND_RUN": str(lend.RUN)})
            end = time.time() + 10
            while C.state(dev)["ai"].get("percent", 0) < 25 and time.time() < end:
                time.sleep(.1)
            self.assertEqual(C.state(dev)["ai"]["state"], "getting")
            self.assertEqual(C.ask(dev, q(say="x"), 10)["why"], "no ai")
            lend.pause(1)
            self.assertEqual(p.wait(5), 0)
            self.assertFalse((lend.VAR / "models/small.gguf").exists())

    def test_only_people_may_change_it(self):
        self.pair()
        for uid in (988, 65534):
            for do in ("pause", "resume", "stop", "link", "here", "leave"):
                self.assertIn("error", self.L.from_desktop({"do": do}, uid, 1), do)
        self.assertTrue(self.L.from_desktop({"do": "state"}, 988, 1)["ok"])
        self.assertEqual(self.L.from_desktop({"do": "pause"}, 1001, 1)["percent"], 0)          # anybody signed in, not only one account
        self.assertEqual(self.L.from_desktop({"do": "resume"}, 1002, 1)["percent"], 100)
        self.assertIn("error", self.L.from_desktop({"do": "exec"}, 0, 1))

    def test_it_ends_when_there_is_nothing_to_do(self):
        self.L.stay = False
        self.assertTrue(self.L.tidy())
        self.L.used -= 200
        self.assertFalse(self.L.tidy())

    def test_what_root_hands_over_at_the_start(self):
        """The unit's first step: the number of the board and the stick's link line, written as the service's own account."""
        import types
        from stumfos import common, device
        did = []
        (self.d / "sys").mkdir()
        (self.d / "sys/link").write_text(f"STUMF link {WORD}\n")
        with mock.patch.object(common, "RUN", self.d / "sys"), mock.patch.object(common, "VAR", self.d / "sysvar"), mock.patch.object(device, "_number", return_value="f" * 64), mock.patch.object(lend, "is_live", return_value=True), mock.patch("pwd.getpwnam", return_value=types.SimpleNamespace(pw_uid=988, pw_gid=987)), \
                mock.patch.object(os, "setgroups", lambda x: did.append(x)), mock.patch.object(os, "setgid", lambda x: did.append(x)), mock.patch.object(os, "setuid", lambda x: did.append((x, (lend.RUN / "board").exists()))):
            lend.prepare()
        self.assertEqual(did, [[], 987, (988, False)])                       # it writes nothing there before it is that account
        self.assertEqual(((lend.RUN / "board").stat().st_mode & 0o777, (self.d / "sys/link").exists()), (0o600, False))
        self.assertTrue((lend.RUN / "board").read_text())
        self.L.web.shutdown()
        self.L.web.server_close()
        self.door.close()
        self.L.stay, self.L.link_, self.L.used = False, {}, -1e9
        self.L = self.make()
        for _ in range(50):
            if lend.state()["waiting"]:
                break
            time.sleep(.05)
        self.assertTrue(lend.state()["waiting"])
        self.assertFalse((lend.RUN / "stick").exists())
        lend.stop()
        (lend.RUN / "stick").write_text(f"STUMF link {WORD}\n")
        self.assertIn("stopped on this PC", self.L.command({"do": "link", "line": WORD, "by_hand": False})["error"])

    def test_the_mark_of_the_session_and_a_clock_that_jumps(self):
        d = self.d / "s2"
        d.mkdir()
        w = lend.Quiet(d)
        self.assertEqual(w.now(), 0)
        (d / "stumf-quiet").touch()
        self.assertAlmostEqual(w.now(), 30, delta=1)
        with mock.patch.object(lend.time, "time", lambda: 9e9):
            self.assertLess(w.now(), 32)                                     # the clock was set: still only a moment
        with mock.patch.object(lend, "ticks", lambda t=lend.ticks(): t + 400):
            self.assertGreater(w.now(), 400)
        (d / "stumf-quiet").unlink()
        self.assertEqual(w.now(), 0)

    def test_words(self):
        self.pair()
        s = lend.state()
        self.assertEqual((s["short"], s["text"]), ("Sharing 100% with Sam", "Nobody is at this PC, so it shares all of its power."))
        self.assertRegex(lend.pause()["short"], r"^Paused until \d+:\d\d [AP]M$")
        self.assertEqual(lend.pause("start")["short"], "Paused until the next start")
        with self.assertRaises(Stop):
            lend.main(["sell"])

    def test_the_way_ends_when_nobody_uses_it(self):
        """Hundreds of PCs cost nothing in between: one program for all of them, and none after ten quiet minutes."""
        with mock.patch.object(C, "IDLE", 1):
            dev = self.pair()
            w = C._way(dev["pipe"], dev["key"])
            first = w.p
            self.assertTrue(C.state(dev)["ok"])
            self.assertIs(w.p, first)
            first.wait(5)
            self.assertIsNone(w.p)
            self.assertTrue(C.state(dev)["ok"])                              # and it's there again when it's needed

    def test_the_client_stands_alone(self):
        t = Path(C.__file__).read_text()
        self.assertFalse(re.search(r"^(from|import) \.", t, re.M))           # STUMF V3 carries this file alone
        self.assertEqual(len(re.findall(r"text=True(?!, errors=\"replace\")", t)), 0)
        self.assertFalse(re.search(r"^from \.(?!common import Stop)|^import (fcntl|pwd|grp|resource)", Path(K.__file__).read_text(), re.M))      # and Windows lend_core.py



class Slow(unittest.TestCase):
    def test_one_letter_at_a_time_doesnt_hold_the_other_pc(self):
        """A PC that answers forever, a letter every tenth of a second: each piece comes in time, the whole never does."""
        import socket
        s = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(s.close)

        def drip():
            c, _ = s.accept()
            with c:
                c.recv(4096)
                try:
                    c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 100000\r\n\r\n")
                    while True:
                        c.sendall(b" ")
                        time.sleep(.1)
                except OSError:
                    pass
        threading.Thread(target=drip, daemon=True).start()
        way = mock.Mock(open=lambda: s.getsockname()[1])
        t = time.monotonic()
        self.assertEqual(C._talk(way, "x", "GET", "/state", None, "", 1.0), (0, {}))
        self.assertLess(time.monotonic() - t, 3)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    unittest.main()
