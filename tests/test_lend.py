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

from stumfos import lend, lend_client as C
from stumfos.common import Stop

HERE = Path(__file__).resolve().parent
PROGRAM = os.environ.get("STUMF_PIPE") or str(HERE / "stand_pipe.py")
GB16 = {"total": 16000, "available": 9000, "used": 7000}


class Child(lend.Pipe):
    """The pipe as a child of the test instead of a unit of its own."""

    def __init__(self):
        self.p, self.words = None, ""

    def set(self, words):
        super().set(words)
        if self.p:
            self.p.terminate()
            self.p.wait(5)
            self.p.stdin.close()
            self.p = None
        self.words = words
        if words:
            with open(lend.RUN / "pipe.txt", "w") as f:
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
             mock.patch.object(lend, "refuse", lambda program=None: ""), mock.patch.object(lend, "AFTER", .3)]
        for p in P:
            p.start()
            self.addCleanup(p.stop)
        self.temp, self.mem = 50.0, dict(GB16)
        self.pipe = Child()
        self.L = self.make()
        self.addCleanup(self.clean)

    def make(self):
        L = lend.Lend(self.pipe, "tests.stand_brain", lend.Eyes(self.root, lambda: self.temp, lambda: self.mem), lend.Cage(Path("/nowhere")), PROGRAM, stay=True)
        s = socket.socket(socket.AF_UNIX)
        lend.SOCK.unlink(missing_ok=True)
        s.bind(str(lend.SOCK))
        s.listen(8)
        self.door = s
        threading.Thread(target=L.serve, args=(s,), daemon=True).start()
        return L

    def clean(self):
        C.close()
        self.L.stay, self.L.pair_, self.L.code = False, {}, {}
        self.L.used = -1000
        self.L.worker.end()
        self.L.web.shutdown()
        self.L.web.server_close()
        self.door.close()
        self.pipe.set("")
        shutil.rmtree(self.d, ignore_errors=True)

    def pair(self, who="Aj"):
        return C.pair(lend.code()["code"], who, PROGRAM, self.d / "owner", wait=30)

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


class Pairing(PC):
    def test_the_whole_way(self):
        self.assertEqual(lend.state()["paired"], False)
        dev = self.pair("Aj\u202e|\n x")
        self.assertRegex(dev["token"], "^[0-9a-f]{64}$")
        s = lend.state()
        self.assertEqual((s["paired"], s["who"], s["percent"], s["code_left"], s["came"]), (True, "Aj x", 100, 0, True))
        self.assertIn("--allow " + C._id(PROGRAM, self.d / "owner/stumf-pipe.key"), self.pipe.words)
        r = C.ask(dev, q(say="hello"), 50)
        self.assertEqual((r["ok"], r["text"], r["model"]), (True, "hello share=100", "stand-in"))
        g = C.state(dev)
        self.assertEqual((g["share"], g["done"]["jobs"], g["ai"]["state"]), ({"percent": 100, "why": "idle"}, 1, "ready"))
        self.assertNotIn("folder", g["ai"])                                  # only what the contract names goes out
        self.assertTrue(C.bye(dev)["ok"])
        time.sleep(1.6)
        s = lend.state()
        self.assertEqual((s["paired"], s["percent"]), (False, 0))
        self.assertIn("Aj", s["said"])
        self.assertEqual(sorted(x.name for x in (self.d / "var").iterdir()), [])
        self.assertEqual(C.state(dev, 5)["ok"], False)

    def test_a_code_works_once_and_typing_is_forgiving(self):
        c = lend.code()
        self.assertRegex(c["code"], r"^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
        self.assertEqual(lend.code()["code"], c["code"])
        self.assertNotEqual(lend.code(again=True)["code"], c["code"])
        self.assertEqual(lend.clean("oil0 aaaa-bbbb"), "0110AAAABBBB")
        self.assertEqual(lend.clean("UUUU-AAAA-BBBB"), "")
        code = lend.code()["code"]
        dev = C.pair(code.lower().replace("-", " ").replace("0", "o").replace("1", "l"), "Aj", PROGRAM, self.d / "owner", wait=30)
        self.assertTrue(C.state(dev)["ok"])
        with self.assertRaises(C.Problem):
            C.pair(code, "Eve", PROGRAM, self.d / "eve", wait=2)
        self.assertIn("error", lend.code())                                  # already lends to somebody

    def test_five_wrong_tries_use_the_code_up(self):
        code = lend.code()["code"]
        _, secret = lend.derive(code)
        i, n = "a" * 64, "b" * 32
        good = {"v": 1, "id": i, "who": "Aj", "n": n, "mac": lend.sign(secret, "pair", i, "Aj", n)}
        for bad in ({**good, "mac": "0" * 64}, {**good, "who": "Eve"}, {**good, "id": "c" * 64}, {**good, "extra": 1}):
            self.assertEqual(self.web("POST", "/pair", json.dumps(bad), Content_Type="application/json"), (403, {"ok": False, "why": "wrong"}))
        self.assertGreater(lend.state()["code_left"], 0)
        self.web("POST", "/pair", json.dumps({**good, "mac": None}), Content_Type="application/json")
        self.assertEqual(self.web("POST", "/pair", json.dumps(good), Content_Type="application/json"), (403, {"ok": False, "why": "no code"}))
        self.assertIn("too often", lend.state()["said"])
        self.assertIsNone(self.pipe.p)                                       # and the way in is closed

    def test_a_code_runs_out(self):
        lend.code()
        self.L.code["until"] = time.monotonic() - 1
        time.sleep(1.2)
        self.assertIn("ran out", lend.state()["said"])
        self.assertIsNone(self.pipe.p)

    def test_who_knew_the_code_but_never_came_back_gets_nothing(self):
        self.pair()
        self.L.pair_.update(came=False, since=time.time() - lend.CONFIRM - 5)
        time.sleep(1.2)
        self.assertFalse(lend.state()["paired"])

    def test_another_key_is_turned_away_and_a_restart_keeps_the_pairing(self):
        dev = self.pair()
        eve = {**dev, "key": str(C._key(self.d / "eve.key"))}
        C.close()
        self.assertEqual(C.state(eve, 8)["why"], "away")                     # even with the right password
        C.close()
        self.L.web.shutdown()
        self.L.web.server_close()
        self.L = self.make()
        for _ in range(20):
            if C.state(dev, 10)["ok"]:
                break
            time.sleep(.5)
        self.assertTrue(C.state(dev)["ok"])

    def test_not_on_the_owners_own_pc(self):
        with mock.patch.object(lend, "refuse", lambda program=None: "This is one of the owner's own PCs."):
            self.assertIn("own PCs", lend.code()["error"])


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
    def test_when_somebody_is_there(self):
        E, now = self.L.eyes, time.time()
        self.assertEqual(E.share(now), (100, "idle"))                        # only the sign-in screen
        self.somebody()
        self.assertEqual(E.share(now), (30, "in use"))                       # a desktop that says nothing about itself
        E.told[1] = (1000, now - 299, False)
        self.assertEqual(E.share(now), (30, "in use"))
        self.assertEqual(E.share(now + 2), (100, "idle"))
        E.told[1] = (1000, now - 999, True)                                  # a film or a full screen
        self.assertEqual(E.share(now), (30, "in use"))
        E.told[1] = (1000, now - 999, False)
        d = self.root / "proc/asound/card0/pcm0p/sub0"
        d.mkdir(parents=True)
        (d / "status").write_text("state: RUNNING\n")
        self.assertEqual(E.share(now), (30, "in use"))
        (d / "status").write_text("closed\n")
        self.somebody(CLASS="greeter")
        E.told.clear()
        self.assertEqual(E.share(now), (100, "idle"))
        self.somebody(TYPE="tty", TTY="tty3")
        (self.root / "dev/tty3").touch()
        self.assertEqual(E.share(time.time())[0], 30)
        os.utime(self.root / "dev/tty3", (now - 999, now - 999))
        self.assertEqual(E.share(now)[0], 100)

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
        E, now = self.L.eyes, time.time()
        b = self.root / "sys/class/power_supply/BAT0"
        b.mkdir(parents=True)
        (b / "status").write_text("Discharging\n")
        self.assertEqual(E.share(now), (0, "battery"))
        (b / "status").write_text("Charging\n")
        self.temp = 82
        self.assertEqual(E.share(now), (0, "hot"))
        self.temp = 75
        self.assertEqual(E.share(now), (0, "hot"))
        self.temp = 69
        self.assertEqual(E.share(now), (100, "idle"))
        self.mem["available"] = 700
        self.assertEqual(E.share(now), (0, "memory"))
        self.mem["available"] = 9000
        self.assertEqual(E.share(now + 60), (0, "memory"))
        self.assertEqual(E.share(now + 601), (100, "idle"))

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
        self.L.pause = {"for": "hours", "until": time.time() - 1}
        self.assertEqual(lend.state()["percent"], 100)
        self.assertEqual(lend.pause("start")["pause"], "start")
        self.assertEqual(lend.state()["percent"], 0)
        with mock.patch.object(lend, "boot", lambda: "another"):
            self.assertEqual(lend.state()["percent"], 100)
        self.assertEqual(lend.pause("always")["pause"], "always")
        self.assertEqual(json.loads((self.d / "var/pause.json").read_text()), {"for": "always"})
        for bad in ("soon", 0, -1, 1e9, None):
            self.assertIn("error", lend.pause(bad), bad)
        s = lend.stop()
        self.assertEqual((s["paired"], s["percent"]), (False, 0))
        self.assertEqual(list((self.d / "var").iterdir()), [])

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
        time.sleep(3)
        self.assertEqual(lend.state()["percent"], 100)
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
            d = lend.Duty(cage, g)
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
            for do in ("pause", "resume", "stop", "code", "here"):
                self.assertIn("error", self.L.command({"do": do}, uid, 1), do)
        self.assertTrue(self.L.command({"do": "state"}, 988, 1)["ok"])
        self.assertEqual(self.L.command({"do": "pause"}, 1001, 1)["percent"], 0)          # anybody signed in, not only one account
        self.assertEqual(self.L.command({"do": "resume"}, 1002, 1)["percent"], 100)
        self.assertIn("error", self.L.command({"do": "exec"}, 0, 1))

    def test_it_ends_when_there_is_nothing_to_do(self):
        self.L.stay = False
        self.assertTrue(self.L.tidy())
        self.L.used -= 200
        self.assertFalse(self.L.tidy())

    def test_words(self):
        self.pair("Aj")
        self.assertEqual(lend.state()["text"], "Sharing 100% with Aj. Nobody is at the PC, so it helps with all it has.")
        self.assertEqual(lend.pause()["text"], "Sharing with Aj: paused.")
        with self.assertRaises(Stop):
            lend.main(["sell"])

    def test_the_same_rules_on_both_sides(self):
        for t in ("r8ef ctwc-gcws", "OOOO-IIII-LLLL", "short", "UUUU-UUUU-UUUU"):
            self.assertEqual(lend.clean(t), C.clean(t))
        self.assertFalse(re.search(r"^(from|import) \.", Path(C.__file__).read_text(), re.M))       # STUMF V3 carries this file alone


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    unittest.main()
