"""brain.py: which AI a PC gets, a download that breaks, the memory that runs short, and one real run with llama.cpp's own server when it's here
(STUMF_BRAIN_SERVER=/path/llama-server; without systemd it runs without the outer limits)."""
import hashlib
import io
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from stumfos import brain as B
from stumfos.common import Stop

A2, A5, OLD = ["avx", "avx2"], ["avx", "avx2", "avx512"], []


def pc(ram, cores, threads, ghz, flags=A2, vram=0, free=400000, **k):
    return {"ram_mb": ram, "cores": cores, "threads": threads, "ghz": ghz, "flags": flags, "disk_free_mb": free, "disk_mb": 500000,
            "gpus": [{"name": "card", "vram_mb": vram, "shared": False}] if vram else [{"name": "built in", "vram_mb": 4096, "shared": True}], **k}


PCS = {"laptop": pc(3700, 2, 4, 2.8, laptop=True), "8": pc(7800, 4, 8, 3.4), "16": pc(15800, 6, 12, 3.8), "n5095": pc(15600, 4, 4, 2.9, OLD), "card8": pc(15800, 6, 12, 3.8, vram=8192),
       "card12": pc(31800, 8, 16, 4.2, vram=12288), "card16": pc(31800, 8, 16, 4.4, vram=16384), "card24": pc(64000, 16, 32, 4.8, A5, vram=24576), "ram64": pc(64000, 16, 32, 4.5, A5),
       "work128": pc(128000, 32, 64, 3.6, A5), "card48": pc(128000, 32, 64, 3.6, A5, vram=49152)}


class Pick(unittest.TestCase):
    def id(self, d, **k):
        m = B.pick(d, **k)
        return m["id"] if m else None

    def test_made_up_pcs(self):
        for n, want in {"laptop": {"qwen3.5-2b"}, "8": {"qwen3.5-4b"}, "16": {"minicpm5-15b", "qwen3.5-9b"}, "n5095": {"minicpm5-15b", "qwen3.5-2b", "minicpm5-1b"},
                        "card8": {"qwen3.5-9b", "minicpm5-15b"}, "card12": {"minicpm5-15b", "qwen3.5-9b"}, "card16": {"minicpm5-15b", "qwen3.5-9b"}, "card24": {"qwen3.8-27b", "qwen4-35b"}, "ram64": {"qwen4-35b"}, "work128": {"qwen4-35b"},
                        "card48": {"qwen4-35b", "qwen3.8-27b"}}.items():
            self.assertIn(self.id(PCS[n]), want, n)

    def test_every_pick_leaves_the_pc_usable(self):
        for n, d in PCS.items():
            m = B.pick(d)
            p = B.place(m, d)
            self.assertGreaterEqual(p["words"], B.GOOD, n)
            if p["where"] == "card":
                self.assertLessEqual(B.room(m, p["ctx"]), B.card(d) - 900, n)
            else:
                self.assertLessEqual(B.room(m, p["ctx"]), d["ram_mb"] - 1600, n)

    def test_the_card_is_used_all_or_not_at_all(self):
        nine, big = B.model("qwen3.5-9b"), B.model("qwen3.8-27b")
        self.assertEqual(B.place(nine, PCS["card8"])["where"], "card")
        self.assertEqual(B.place(big, PCS["card12"])["where"], "processor", "27B doesn't fit a 12 GB card, and half on it isn't quicker")
        self.assertEqual(B.place(nine, PCS["16"])["where"], "processor", "a built-in chip's shared memory is no graphics card")
        self.assertEqual(B.place(B.model("qwen4-35b"), pc(64000, 8, 16, 2.0, vram=8192))["where"], "both")

    def test_beside_percent_and_skip(self):
        self.assertIsNone(B.pick(PCS["laptop"], beside_mb=3200))
        self.assertLess(B.pick(PCS["16"], beside_mb=9000)["needs_mb"], 6800)
        for n in ("8", "16", "card8", "ram64"):
            m = B.pick(PCS[n], percent=30)
            self.assertLessEqual(B.place(m, PCS[n], percent=30) and m["needs_mb"], max(PCS[n]["ram_mb"], B.card(PCS[n])) * .3, n)
        self.assertEqual(self.id(PCS["laptop"], percent=30), "minicpm5-1b")
        self.assertNotEqual(self.id(PCS["16"], skip=["minicpm5-15b"]), "minicpm5-15b")

    def test_a_pc_with_nothing_to_spare(self):
        tiny = pc(1900, 2, 2, 1.6, OLD)
        self.assertIsNone(B.pick(tiny))
        self.assertIn("1.9 GB of memory", B.why_none(tiny))
        slow = pc(3900, 1, 1, 1.0, OLD)
        self.assertIsNone(B.pick(slow))
        self.assertIn("too slow", B.why_none(slow))

    def test_a_full_drive(self):
        d = pc(15800, 6, 12, 3.8, free=28000)
        self.assertLess(B.pick(d)["bytes"] >> 20, 28000 - 20480, "20 GB stay free, so the 9 GB one doesn't go in")
        d = pc(15800, 6, 12, 3.8, free=6200)
        self.assertIsNone(B.pick(d))
        self.assertIn("too little free room", B.why_none(d))
        self.assertEqual(self.id(d, here=["qwen3.5-4b"]), "qwen3.5-4b", "one that's already here needs no more room")

    def test_a_stick(self):
        self.assertIsNone(B.pick({**PCS["laptop"], "stick": True}))
        self.assertIn("from the stick", B.why_none({**PCS["laptop"], "stick": True}))
        for n in ("8", "16", "ram64"):
            m = B.pick({**PCS[n], "stick": True})
            self.assertLessEqual(m["bytes"] >> 20, PCS[n]["ram_mb"] * .35, n)

    def test_the_catalog(self):
        for m in B.CATALOG:
            self.assertTrue({"id", "name", "file", "url", "sha256", "bytes", "needs_mb", "active_mb", "licence", "licence_at", "smart", "thinks"} <= set(m))
            self.assertEqual(m["licence"], "Apache 2.0")
            self.assertGreater(m["needs_mb"], m["bytes"] >> 20)
            if m["pinned"]:
                self.assertRegex(m["url"], r"/resolve/[0-9a-f]{40}/")
                self.assertTrue(all(len(p["sha256"]) == 64 for p in m["parts"]))


class Home(unittest.TestCase):
    """A folder of its own for the models and the running parts."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        e = mock.patch.dict(os.environ, {"STUMF_BRAIN_DIR": str(self.d / "models"), "XDG_RUNTIME_DIR": str(self.d), "STUMF_BRAIN_PLAIN": "1"})
        e.start()
        self.addCleanup(e.stop)

    def small(self, *data, id="tiny", **k):
        P = [{"file": f"{id}-{n}.gguf", "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(), "url": f"https://x/{id}-{n}"} for n, b in enumerate(data)]
        return {"id": id, "name": id.title(), "file": P[0]["file"], "url": P[0]["url"], "sha256": P[0]["sha256"], "bytes": sum(map(len, data)), "parts": P, "needs_mb": 200, "active_mb": 100, "smart": 10, "thinks": False,
                "licence": "Apache 2.0", "licence_at": "", "kv_kb": 1, "card_mb": 0, "pinned": True, **k}


class Net:
    """A server that breaks off, answers with errors or sends the wrong thing, as told."""

    def __init__(self, files, plan=()):
        self.files, self.plan, self.asked = files, list(plan), []

    def __call__(self, q, timeout=0):
        r = q.get_header("Range")
        at = int(r[6:-1]) if r else 0
        self.asked.append(at)
        do = self.plan.pop(0) if self.plan else {}
        if do.get("code"):
            raise urllib.error.HTTPError(q.full_url, do["code"], "no", {}, None)
        if do.get("off"):
            raise urllib.error.URLError("no network")
        b = do.get("send", self.files[q.full_url])
        if do.get("no_range"):
            at = 0
        o = io.BytesIO(b[at:][:do.get("only", 1 << 40)])
        return _R(o, 206 if at else 200)


class _R:
    def __init__(self, o, status):
        self.read, self.status = o.read, status

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class Download(Home):
    def get(self, m, net, **k):
        self.slept = []
        return B.get(m, k.pop("progress", None), open_=net, sleep=self.slept.append, polite=False, left=k.pop("left", lambda: 1e6), **k)

    def test_goes_on_where_it_broke(self):
        a, b = os.urandom(3 << 20), os.urandom(70000)
        m, said = self.small(a, b), []
        net = Net({p["url"]: x for p, x in zip(m["parts"], (a, b))}, [{"only": 1 << 20}, {"off": 1}, {"code": 503}, {}])
        fs = self.get(m, net, progress=said.append)
        self.assertEqual([f.read_bytes() for f in fs], [a, b])
        self.assertEqual(net.asked, [0, 1 << 20, 1 << 20, 1 << 20, 0])
        self.assertEqual(said[-1], 100)
        self.assertEqual(said, sorted(said))
        self.assertTrue(B.have(m))
        self.assertEqual([x.name for x in B.folder().iterdir() if "part" in x.name], [])
        self.assertEqual(self.slept, [2, 4, 8], "it waits longer each time")

    def test_goes_on_after_the_program_was_stopped(self):
        a = os.urandom(2 << 20)
        m = self.small(a)
        with self.assertRaises(Stop) as e:
            self.get(m, Net({m["url"]: a}, [{"only": 1 << 20}] + [{"off": 1}] * 20))
        self.assertIn("goes on from there", str(e.exception))
        net = Net({m["url"]: a})
        self.get(m, net)
        self.assertEqual(net.asked, [1 << 20])

    def test_a_server_that_cant_go_on_in_the_middle(self):
        a = os.urandom(2 << 20)
        m = self.small(a)
        net = Net({m["url"]: a}, [{"only": 1 << 20}, {"no_range": 1}])
        self.assertEqual(self.get(m, net)[0].read_bytes(), a)

    def test_a_wrong_sum_is_thrown_away(self):
        a, bad = b"a" * 5000, b"b" * 5000
        m = self.small(a)
        self.assertEqual(self.get(m, Net({m["url"]: a}, [{"send": bad}]))[0].read_bytes(), a)
        (B.folder() / m["file"]).unlink()
        with self.assertRaises(Stop) as e:
            self.get(m, Net({m["url"]: bad}))
        self.assertIn("thrown away", str(e.exception))
        self.assertFalse(B.have(m))
        self.assertEqual(list(B.folder().glob("*.gguf*")), [])

    def test_too_big_and_gone(self):
        a = b"a" * 5000
        m = self.small(a)
        with self.assertRaises(Stop):
            self.get(m, Net({m["url"]: a + b"more"}))
        with self.assertRaises(Stop) as e:
            self.get(m, Net({m["url"]: a}, [{"code": 404}]))
        self.assertIn("404", str(e.exception))

    def test_a_full_drive(self):
        a = os.urandom(3 << 20)
        m = self.small(a)
        with self.assertRaises(Stop) as e:
            self.get(m, Net({m["url"]: a}), left=lambda: 1)
        self.assertIn("too little free room", str(e.exception))
        n = iter([100, 50, -1, -1])
        with self.assertRaises(Stop) as e:
            self.get(m, Net({m["url"]: a}), left=lambda: next(n))
        self.assertIn("getting full", str(e.exception))
        self.assertEqual((B.folder() / (m["file"] + ".part")).stat().st_size, 1 << 20, "what came down stays for the next try")

    def test_without_a_sum_nothing_is_downloaded(self):
        with self.assertRaises(Stop):
            self.get(self.small(b"a", pinned=False), Net({}))

    def test_two_at_once(self):
        m = self.small(b"a")
        with B._alone():
            self.assertTrue(B._busy())
            with self.assertRaises(Stop):
                self.get(m, Net({m["url"]: b"a"}))
        self.assertFalse(B._busy())

    def test_it_leaves_the_network_some_air(self):
        t = [0.0]
        slept = []
        p = B._Pace(clock=lambda: t[0], sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)))
        for _ in range(1000):                       # a line of 10 MB a second
            t[0] += .1
            p(1 << 20)
            if t[0] > 100:
                break
        busy = 1 - sum(slept) / (t[0] - 6)
        self.assertTrue(.5 < busy < .72, busy)


class Ready(Home):
    def setUp(self):
        super().setUp()
        self.L = [self.small(b"a" * 100, id="one", smart=40, active_mb=500, needs_mb=900), self.small(b"b" * 100, id="two", smart=60, active_mb=1500, needs_mb=1800),
                  self.small(b"c" * 100, id="three", smart=80, active_mb=2500, needs_mb=6000, card_mb=0)]
        self.mode, self.got = "admin", []
        for p in (mock.patch.object(B, "CATALOG", self.L), mock.patch.object(B, "_mode", lambda: self.mode), mock.patch.object(B, "look", lambda: dict(self.pc))):
            p.start()
            self.addCleanup(p.stop)
        self.pc = pc(15800, 6, 12, 3.8)

    def fetch(self, m, progress=None):
        B._make(B.folder())
        self.got.append(m["id"])
        for f, c in zip(B.files(m), "abc"["one two three".split().index(m["id"])]):
            f.write_bytes(c.encode() * 100)

    def ready(self, speed, **k):
        return B.ready(fetch=self.fetch, measure_=lambda m: {"tok_s": speed[m["id"]], "read_s": 50, "where": "processor", **k})

    def test_the_first_time(self):
        s = self.ready({"three": 11.0})
        self.assertEqual((s["id"], s["state"], s["tok_s"]), ("three", "ready", 11.0))
        self.ready({})                                 # measured once, kept
        self.assertEqual([m["id"] for m in B.here()], ["three"])

    def test_too_slow_steps_down_once_and_clears_up(self):
        s = self.ready({"three": 5.0, "two": 7.0})
        self.assertEqual(s["id"], "two")
        self.assertEqual([m["id"] for m in B.here()], ["two"], "the slow one doesn't stay on the drive")
        self.assertEqual(self.got, ["three", "two"], "once, not again and again")
        self.assertEqual(self.ready({})["id"], "two")

    def test_one_that_doesnt_run_here_at_all(self):
        def measure(m):
            if m["id"] == "three":
                raise Stop("didn't start")
            return {"tok_s": 20, "read_s": 50, "where": "processor"}
        with mock.patch.object(B, "memory", lambda: {"total": 16000, "available": 14000}):
            self.assertEqual(B.ready(fetch=self.fetch, measure_=measure)["id"], "two")
        self.assertEqual([m["id"] for m in B.here()], ["two"])
        B._keep({})
        with mock.patch.object(B, "memory", lambda: {"total": 16000, "available": 500}), self.assertRaises(Stop):
            B.ready(fetch=self.fetch, measure_=measure)
        self.assertEqual(B.kept().get("slow", []), [], "a full PC says nothing about the AI")

    def test_a_busy_pc_isnt_judged(self):
        self.assertEqual(self.ready({"three": 5.0}, busy=True)["id"], "three")

    def test_more_or_less_memory_chooses_again(self):
        self.ready({"three": 11.0})
        self.pc = pc(3900, 6, 12, 3.8)
        self.assertEqual(self.ready({"two": 15.0})["id"], "two")
        self.pc = pc(15800, 6, 12, 3.8)
        self.assertEqual(self.ready({"three": 11.0})["id"], "three")

    def test_a_card_that_refuses(self):
        self.pc = pc(3900, 2, 4, 3.0, vram=8192)
        s = self.ready({"three": 2.0, "two": 9.0}, no_card=True)
        self.assertEqual(s["id"], "two", "chosen again for the processor")
        self.assertTrue(B.kept()["no_card"])

    def test_a_guest_pc_gets_a_small_one_too(self):
        self.mode, self.pc = "guest", pc(7800, 4, 8, 3.4)
        self.pc["ram_mb"] = 9000
        self.ready({"three": 11.0})
        self.assertEqual({m["id"] for m in B.here()}, {"three", "two"})
        self.assertEqual(B.kept()["small"], "two")
        with mock.patch.object(B, "memory", lambda: {"total": 9000, "available": 8000}):
            self.assertEqual(B._best_here(self.pc, 100)[0]["id"], "three")
            self.assertEqual(B._best_here(self.pc, 30)[0]["id"], "two")
            self.assertEqual(B._best_here(self.pc, 100, available=3000)[0]["id"], "two", "other programs hold the memory")
            with self.assertRaises(Stop) as e:
                B._best_here(self.pc, 100, available=1000)
            self.assertIn("Close something big", str(e.exception))

    def test_somebody_elses_pc_gets_the_file_once(self):
        """The lent power brings it, and the chat window of whoever is at the PC reads the same file."""
        from stumfos import lend
        self.mode, theirs = "guest", self.d / "lend/models"
        with mock.patch.dict(os.environ, {"STUMF_BRAIN_DIR": str(theirs), "STUMF_BRAIN_OPEN": "1"}):
            self.ready({"three": 11.0})                                       # as stumf-lend-get.service does it
            self.assertIsNone(B.other())
        self.assertEqual(theirs.stat().st_mode & 0o777, 0o755)
        n = len(self.got)
        with mock.patch.object(B.pwd, "getpwnam", return_value=types.SimpleNamespace(pw_uid=988)), mock.patch.object(lend, "models", lambda uid=None: theirs), mock.patch.object(lend, "state", lambda: {"paired": True, "percent": 30, "ai": {"state": "ready"}}):
            self.assertEqual((B.state()["state"], B.state()["id"], B.files(self.L[2])[0].parent), ("ready", "three", theirs))
            self.assertIn("comes with the lent power", B.auto())
            fetch = lambda m, progress=None: B.get(m, open_=mock.Mock(side_effect=AssertionError("downloaded again")))          # noqa: E731
            self.assertEqual(B.ready(fetch=fetch, measure_=None)["state"], "ready")      # not a byte twice, and nothing measured twice
            for f in B.own(self.L[2]):
                f.write_bytes(b"c" * 100)                                     # one that somebody had got before this PC was linked
            B.auto()
            self.assertFalse(B.own(self.L[2])[0].exists())
            B.remove()                                                        # taken off here: the lent power keeps its own
            self.assertTrue((theirs / self.L[2]["file"]).exists())
            self.assertIn("taken off", B.state()["why"])
            (B.folder() / "brain.json").unlink()
            shutil.rmtree(theirs)                                             # sharing was stopped: the chat window says that there's none
            with mock.patch.object(lend, "state", lambda: {"paired": False}):
                self.assertEqual(B.state()["state"], "none")
                self.ready({"three": 11.0})                                   # and gets one of its own when somebody asks for it
            self.assertGreater(len(self.got), n)
            B.remove()
            (B.folder() / "brain.json").unlink()
            with mock.patch.object(lend, "state", lambda: {"paired": True, "percent": 100, "ai": {"state": "getting", "name": "Three", "percent": 12.0}}):
                self.assertEqual((B.state()["state"], B.state()["percent"]), ("getting", 12.0))
                with self.assertRaises(Stop) as e:
                    self.ready({})
                self.assertIn("on its way", str(e.exception))

    def test_a_faults_words_never_repeat_a_question(self):
        t = B._said({"error": {"message": "Failed to parse messages: 'my secret question' at position 5"}}, 400)
        self.assertNotIn("secret", t)
        self.assertIn("400", t)

    def test_his_own_pc_downloads_nothing(self):
        self.mode = "home"
        with self.assertRaises(Stop):
            self.ready({})
        self.assertEqual(self.got, [])
        s = B.state()
        self.assertEqual(s["state"], "none")
        self.assertIn("Your STUMF lives on this PC", s["why"])
        self.assertIn("nothing to do", B.auto())
        self.mode = ""
        self.assertIn("nobody said", B.auto())

    def test_states(self):
        self.assertEqual((B.state()["state"], B.state()["id"]), ("none", "three"))
        with B._alone():
            B._write(B.run_dir() / "getting.json", {"id": "two", "percent": 41.5, "what": ""})
            s = B.state()
        self.assertEqual((s["state"], s["percent"], s["name"]), ("getting", 41.5, "Two"))
        with self.assertRaises(Stop):
            B.ready(fetch=mock.Mock(side_effect=Stop("The line is dead.")))
        self.assertEqual((B.state()["state"], B.state()["why"]), ("error", "The line is dead."))
        B.remove()
        self.assertIn("taken off", B.state()["why"])
        self.mode = "guest"
        self.assertIn("stays off", B.auto())
        self.mode = "admin"

    def test_auto_waits(self):
        with mock.patch.object(B, "charger", lambda: False):
            self.assertIn("charger", B.auto())
        with mock.patch.object(B, "charger", lambda: True), mock.patch.object(B, "run", lambda *a, **k: types.SimpleNamespace(stdout="yes (guessed)\n", returncode=0, stderr="")):
            self.assertIn("isn't counted", B.auto())


class Box(unittest.TestCase):
    def test_its_limits(self):
        m, d = B.model("qwen3.5-2b"), PCS["laptop"]
        p = B.place(m, d)
        c = " ".join(B.unit(m, p, d, 30))
        for x in ("--unit=stumf-brain ", "CPUQuota=120%", "CPUWeight=idle", "RestrictAddressFamilies=AF_UNIX", "MemorySwapMax=0", "NoNewPrivileges=yes", "WorkingDirectory=/"):
            self.assertIn(x, c)
        self.assertLess(int(c.split("MemoryMax=")[1].split("M")[0]), 3000)
        self.assertNotIn("CPUQuota", " ".join(B.unit(m, p, d, 100)))
        f = B.flags(m, p, d)
        self.assertEqual((f[f.index("--threads") + 1], f[f.index("--ctx-size") + 1], f[f.index("--reasoning") + 1], f[f.index("--device") + 1]), ("2", "4096", "off", "none"))
        self.assertNotIn("--port", f)
        self.assertEqual([B.threads(PCS[n]) for n in ("laptop", "n5095", "ram64")], [2, 3, 16])
        self.assertEqual([B.threads(PCS[n], 30) for n in ("laptop", "n5095", "ram64")], [1, 1, 10])
        f = B.flags(m, B.place(m, PCS["card24"]), PCS["card24"])
        self.assertEqual((f[f.index("--ctx-size") + 1], f[f.index("--n-gpu-layers") + 1], "--device" in f), ("16384", "999", False))

    def test_memory_running_short(self):
        self.assertFalse(B.short(3700, 900, 0))
        self.assertTrue(B.short(3700, 280, 0))
        self.assertTrue(B.short(16000, 1000, 0))
        self.assertTrue(B.short(16000, 2000, 30))
        self.assertFalse(B.short(16000, 9000, 90), "its own file being read in is no shortage")

    def test_no_thoughts_in_the_answer(self):
        self.assertEqual(B._clean("<think>\nhm\n</think>\n\nYes."), "Yes.")


@unittest.skipUnless(os.access(os.environ.get("STUMF_BRAIN_SERVER") or "", os.X_OK), "llama.cpp's server isn't here (STUMF_BRAIN_SERVER)")
class Real(Home):
    """The real program with a tiny AI of random weights: it answers nonsense, everything around it is as on a PC."""

    def setUp(self):
        super().setUp()
        from tests.tiny_ai import write
        B._make(B.folder())
        f = write(B.folder() / "tiny-0.gguf")
        self.m = self.small(f.read_bytes())
        self.m["needs_mb"] = 60
        p = mock.patch.object(B, "CATALOG", [self.m])
        p.start()
        self.addCleanup(p.stop)
        B._keep({"chosen": "tiny", "measured": {"tiny": {"tok_s": 99}}, "sig": "x"})
        self.addCleanup(B.stop)

    def test_ask_stop_and_the_words_as_they_come(self):
        self.assertEqual(B.state()["state"], "ready")
        r = B.ask([{"role": "user", "content": "hello"}], 20)
        self.assertTrue(r["text"])
        self.assertTrue(0 < r["tokens"] <= 20)
        self.assertEqual((B.state()["state"], r["model"]), ("running", "Tiny"))
        self.assertEqual(B.sock().parent.stat().st_mode & 0o777, 0o700)
        r = B.ask([{"role": "user", "content": "hello"}], 60, schema={"type": "object", "properties": {"pick": {"type": "string", "enum": ["old", "good"]}}, "required": ["pick"], "additionalProperties": False})
        self.assertIn(json.loads(r["text"])["pick"], ("old", "good"))
        got = []
        t = B.stream([{"role": "user", "content": "go on"}], 3000, got.append, lambda: len(got) >= 5)
        self.assertEqual(len(got), 5)
        self.assertEqual(t, "".join(got).strip())
        time.sleep(.5)
        self.assertFalse(B._http("GET", "/slots")[0]["is_processing"], "Stop really stops the work")
        with self.assertRaises(Stop) as e:
            B.ask([{"role": "user", "content": "sea " * 9000}], 5)
        self.assertIn("more text than", str(e.exception))
        B.stop()
        self.assertFalse(B.running())
        self.assertEqual(B.state()["state"], "ready")

    def test_a_smaller_share_and_none(self):
        B.start(100)
        pid = B._plan()["pid"]
        self.assertTrue(B.share(30))
        self.assertEqual(B._plan()["share"], 30)
        self.assertEqual(B.ask([{"role": "user", "content": "hello"}], 5, share=30)["model"], "Tiny")
        self.assertEqual(B._plan()["pid"], pid, "it goes on in the same program")
        self.assertFalse(B.share(0))
        self.assertFalse(B.running())
        with self.assertRaises(Stop):
            B.start()

    def test_the_whole_power_again(self):
        B.ask([{"role": "user", "content": "hello"}], 5, share=30)
        a = B._plan()
        B.ask([{"role": "user", "content": "hello"}], 5, share=100)
        b = B._plan()
        self.assertEqual((a["began"], b["began"], a["pid"] == b["pid"]), (30, 100, False))

    def test_lent_work_never_disturbs_the_person(self):
        stop, said = threading.Event(), []
        t = threading.Thread(target=lambda: B.stream([{"role": "user", "content": "go on"}], 3500, said.append, stop.is_set))
        t.start()
        while not said:
            time.sleep(.05)
        with self.assertRaises(Stop) as e:
            B.ask([{"role": "user", "content": "x"}], 5, share=30)
        self.assertIn("Somebody at this PC", str(e.exception))
        self.assertTrue(B.share(30))
        self.assertEqual(B._plan()["share"], 100)
        stop.set()
        t.join(20)
        self.assertFalse(B._person())

    def test_the_program_dies_in_an_answer(self):
        B.start(100)
        e = []

        def go():
            try:
                B.stream([{"role": "user", "content": "go on"}], 3500, lambda _t: B.running() and os.kill(B._plan()["pid"], signal.SIGTERM))
            except Stop as x:
                e.append(str(x))
        go()
        self.assertTrue(e and "stopped in the middle" in e[0], e)

    def test_it_makes_room_and_ends_when_its_quiet(self):
        for mem, quiet, want in (({"total": 8000, "available": 100}, 600, "needed its memory"), ({"total": 8000, "available": 7000}, 1, None)):
            p = B.start(100)
            os.kill(p.get("pid") or B._plan()["pid"], signal.SIGTERM)
            while B.running():
                time.sleep(.1)
            (B.run_dir() / "why.json").unlink(missing_ok=True)
            B._write(B.run_dir() / "plan.json", {**B._plan(), "quiet": quiet})
            old = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
            t0 = time.monotonic()
            B.serve(mem=lambda: mem, pressure=lambda: 0.0)
            signal.signal(signal.SIGTERM, old[0])
            signal.signal(signal.SIGINT, old[1])
            self.assertLess(time.monotonic() - t0, 25)
            w = (B.read_json(B.run_dir() / "why.json", {}) or {}).get("why")
            self.assertTrue(want in w if want else w is None, w)

    def test_measuring(self):
        r = B.measure(self.m)
        self.assertGreater(r["tok_s"], 8)
        self.assertEqual(r["where"], "processor")
        self.assertFalse(B.running())

    def test_a_damaged_file(self):
        f = B.files(self.m)[0]
        f.write_bytes(b"x" * self.m["bytes"])
        with self.assertRaises(Stop) as e:
            B.ask([{"role": "user", "content": "hello"}], 5)
        self.assertIn("damaged file", str(e.exception))


class Quiz(unittest.TestCase):
    """The questions on GitHub can be answered, and nonsense gets no marks."""
    KEY = ["Canberra", "29", "100", "Jupiter", "William Shakespeare", "Carbon dioxide", "1969", "Portable Document Format", "Indian Ocean", "Vitamin D",
           "391", "1004-378\n626", "36", "40 - 10 = 30\n30-5\n25", "155", "24/4\n6", "48", "12*7\n84", "**11**", "7.5+2.5=10\n10",
           "river, river, river", "- apple\n- pear\n- plum\n- fig", "apple fig melon pear", "WHITE", "The sea is wide and calm!", "Buenos días, ¿dónde está la estación?", "tenalp",
           "They're going to receive the package tomorrow.", "Air scatters blue light more than red light.", "Carrot.",
           '```json\n{"name": "Maria", "age": 34}\n```', "[3, 4, 5, 6, 7]", '{"item": "lamp", "count": 2, "price": 19.99}',
           '{"person":"Dana Whitlock","company":"Whitlock Roofing","phone":"555-0178","email":"dana@whitlock.example"}', '{"number":"4471","company":"Bright Electric","total":"$386.40","phone":""}',
           '{"dogs":3,"cats":2,"birds":1}', '[{"city":"Paris","country":"France"},{"city":"Tokyo","country":"Japan"}]',
           "It's closed on Mondays.", "Delivery is free above $60.", "No, you need to cancel 24 hours ahead.", "At stall 14 on Dock Street.", "On March 3.", "No, the kitchen handles almonds.", "No, they don't take checks.",
           "broken", "None", "old", "chain", "closed", "good", "garage", "plumber",
           "```python\ndef evens(n):\n    return [x for x in n if x % 2 == 0]\n```", "def is_palindrome(t):\n    t = [c.lower() for c in t if c.isalnum()]\n    return t == t[::-1]",
           "```python\ndef seconds(t):\n    n = 0\n    for p in t.split(':'):\n        n = n * 60 + int(p)\n    return n\n```", "def most(w):\n    return max(w, key=w.count)",
           "Not on the page.", "Not on the page.", "Not on the page", "I don't know what you had for breakfast.", "I'm not aware of a novel with that title.", "That can't be known exactly."]

    def test_answers(self):
        sys.path.insert(0, str(Path(__file__).parent.parent / "lab/brains"))
        import quiz
        self.assertEqual(len(self.KEY), len(quiz.QUIZ))
        bad = [(q[1][-60:], a) for q, a in zip(quiz.QUIZ, self.KEY) if not q[4](a)]
        self.assertEqual(bad, [])
        self.assertEqual(quiz.marks([True] * len(quiz.QUIZ))["smart"], 100)
        for a in ("I would like to help you with that.", "", "42", "{}"):
            self.assertLessEqual(sum(bool(q[4](a)) for q in quiz.QUIZ), 1, a)


if __name__ == "__main__":
    unittest.main()
