"""Run by test_windows_power.py: python inside_windows_power.py APP_FOLDER. In here `stumfos` and `power` are the folder that goes to a PC with Windows, and Windows is a made-up PC."""
import hashlib
import http.server
import importlib.util
import io
import json
import os
import random
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
APP = Path(sys.argv.pop(1)).resolve()
sys.path[:] = [str(APP), *[p for p in sys.path if Path(p or ".").resolve() not in (HERE, HERE.parent)]]
from power import hardware, place, tray, win            # noqa: E402

PC = {"quiet": 1000.0, "full": False, "other": False, "charger": None, "memory": {"total": 16000, "available": 9000, "used": 7000}, "heat": None, "sound": False, "counted": False, "held": 100}
UUID = "4c4c4544-0042-3510-8051-b7c04f4d4e32"


def table(version=(3, 2), uuid=UUID, board="PF3XYZ12", chassis=10):
    """What the firmware of a PC says: the head Windows puts before it, then its entries."""
    import uuid as U
    u = U.UUID(uuid).bytes_le if version >= (2, 6) else U.UUID(uuid).bytes
    e = bytes((0, 24)) + bytes(22) + b"A maker\0\0"
    e += bytes((1, 27, 1, 0, 1, 2, 3, 4)) + u + bytes(3) + b"Maker\0A PC\0 1\0serial\0\0"
    e += bytes((2, 15, 2, 0, 1, 2, 3, 4)) + bytes(7) + b"Maker\0Board\0v\0" + board.encode() + b" \0\0"
    e += bytes((3, 22, 3, 0, 1, chassis | 0x80)) + bytes(16) + b"x\0\0" + bytes((127, 4, 4, 0)) + b"\0\0"
    return bytes((0, *version, 0)) + struct.pack("<I", len(e)) + e


class Job:
    """The job object of the made-up Windows: it knows what was put in and what that started."""

    def __init__(self):
        self.own, self.said, self.memory = [], None, 0

    def add(self, pid):
        self.own.append(pid)
        return True

    def limits(self, mb, priority):
        self.memory = mb
        return True

    def rate(self, percent):
        self.said = percent
        return os.environ.get("NO_RATE") is None

    def pids(self):
        under = {}
        for f in Path("/proc").glob("[0-9]*/stat"):
            try:
                under.setdefault(int(f.read_text().rpartition(")")[2].split()[1]), []).append(int(f.parent.name))
            except (OSError, ValueError, IndexError):
                pass
        out = [p for p in self.own if Path(f"/proc/{p}").exists()]
        for p in out:
            out += under.get(p, [])
        return out

    def cpu(self):
        n = 0
        for p in self.pids():
            try:
                w = Path(f"/proc/{p}/stat").read_text().rpartition(")")[2].split()
                n += int(w[11]) + int(w[12])
            except (OSError, IndexError):
                pass
        return n / os.sysconf("SC_CLK_TCK")

    def end(self):
        for p in self.pids():
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        self.own = []


def rest(pid, yes):
    try:
        os.kill(pid, signal.SIGSTOP if yes else signal.SIGCONT)
        return True
    except OSError:
        return False


REG = {}


class Key:
    def __init__(self, at):
        self.at = REG.setdefault(at, {})

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        pass


def look(k, n):
    if n not in k.at:
        raise OSError(2, "no such value")
    return k.at[n], 1


sys.modules["winreg"] = types.SimpleNamespace(HKEY_CURRENT_USER="HKCU", HKEY_LOCAL_MACHINE="HKLM", REG_SZ=1, REG_DWORD=4, CreateKey=lambda h, k: Key(f"{h}\\{k}"), OpenKey=lambda h, k: Key(f"{h}\\{k}"),
                                              CloseKey=lambda k: None, SetValueEx=lambda k, n, _z, _t, v: k.at.__setitem__(n, v), QueryValueEx=look)
REG[r"HKLM\HARDWARE\DESCRIPTION\System\CentralProcessor\0"] = {"ProcessorNameString": "Intel(R) Core(TM) i5-10400 CPU @ 2.90GHz", "~MHz": 2904}
for k, v in {"quiet": lambda: PC["quiet"], "full_screen": lambda: PC["full"], "another_person": lambda: PC["other"], "charger": lambda: PC["charger"], "memory": lambda: dict(PC["memory"]), "cores": lambda: (6, 12), "can": lambda: ["sse4_2", "avx", "avx2"],
             "cards": lambda: [{"name": "NVIDIA GeForce RTX 3060", "vendor": 0x10de, "own_mb": 12115}], "firmware": table, "Sound": lambda: types.SimpleNamespace(on=lambda t: PC["sound"]), "Heat": lambda: lambda: PC["heat"],
             "held": lambda p: PC["held"], "rest": rest, "gentle": lambda p, y: True, "counted": lambda: PC["counted"], "Job": Job, "forgetful_key": lambda n: Key("now\\" + n)}.items():
    setattr(win, k, v)

from power import main                                  # noqa: E402

core = main.core


def load(name):
    s = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


class Reading(unittest.TestCase):
    def test_the_same_pc_as_in_linux(self):
        d = win.smbios(table())
        self.assertEqual(d, {"uuid": UUID, "board": "PF3XYZ12", "chassis": 10})
        self.assertEqual(win.smbios(table((2, 4)))["uuid"], UUID)                                   # older firmware stores it the other way round, and Linux knows that
        self.assertEqual(win.smbios(table(uuid="00000000-0000-0000-0000-000000000000"))["uuid"], "")
        self.assertEqual(win.smbios(table(uuid="ffffffff-ffff-ffff-ffff-ffffffffffff"))["uuid"], "")
        b = b"\x36\x35\x38\x36" + bytes(range(12))                                                  # the bytes as they lie there -> what the Linux kernel prints for them (%pUl)
        raw = bytes((0, 3, 0, 0)) + struct.pack("<I", 29) + bytes((1, 27, 0, 0, 0, 0, 0, 0)) + b + bytes(3) + b"\0\0"
        self.assertEqual(win.smbios(raw)["uuid"], "36383536-0100-0302-0405-060708090a0b")
        self.assertEqual(core.board(d["uuid"], d["board"]), UUID)

    def test_damaged_firmware_never_stops_it(self):
        r, t = random.Random(3), table()
        for _ in range(3000):
            b = bytearray(t[:r.randrange(len(t) + 1)])
            for _ in range(r.randrange(4)):
                if b:
                    b[r.randrange(len(b))] = r.randrange(256)
            win.smbios(bytes(b))

    def test_which_cards_count(self):
        def one(name, vendor, mb):
            g = hardware.graphics([{"name": name, "vendor": vendor, "own_mb": mb}])[0]
            return g["vram_mb"], g["shared"]
        self.assertEqual(one("NVIDIA GeForce RTX 4090", 0x10de, 24142), (24142, False))
        self.assertEqual(one("Intel(R) UHD Graphics 630", 0x8086, 128), (0, True))
        self.assertEqual(one("Intel(R) Arc(TM) B580 Graphics", 0x8086, 12216), (12216, False))
        self.assertEqual(one("AMD Radeon RX 7800 XT", 0x1002, 16304), (16304, False))
        self.assertEqual(one("AMD Radeon(TM) Graphics", 0x1002, 512), (0, True))
        self.assertEqual(one("AMD Radeon 780M Graphics", 0x1002, 8192), (0, True))                  # however much its maker set aside for it
        self.assertEqual(one("Microsoft Hyper-V Video", 0x1414, 9000), (0, True))

    def test_hardware_in_the_words_brain_and_device_know(self):
        from stumfos import device
        d = hardware.read()
        self.assertEqual((d["cpu"], d["cores"], d["threads"], d["ghz"], d["ram_mb"], d["laptop"]), ("Intel Core i5-10400", 6, 12, 2.9, 16000, True))
        self.assertEqual(device.tier(d), "strong")
        self.assertLess(set(d) - {"disk_free_mb"}, {"cpu", "cores", "threads", "ghz", "flags", "ram_mb", "gpus", "disk_free_mb", "laptop", "ac"})
        brain = main.fit()
        self.assertEqual(brain.look()["gpus"], [])                                                   # its program isn't here, so nobody said it can use the card
        self.assertEqual(brain._mode(), "guest")

    def test_heat(self):
        self.assertEqual(win.hottest([3031, 3432], [100, 100]), 3432 / 10 - 273.15)
        self.assertEqual(win.hottest([3031], [60]), 100)
        self.assertIsNone(win.hottest([], []))
        self.assertIsNone(win.hottest([2732], [0]))                                                  # a zone that says nothing sensible


class Parts(unittest.TestCase):
    """The list and what comes down by it."""

    def setUp(self):
        test = self
        self.files = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                b = test.files.get(self.path)
                self.send_response(200 if b is not None else 404)
                self.send_header("Content-Length", str(len(b or b"")))
                self.end_headers()
                self.wfile.write(b or b"")

            def log_message(self, *_a):
                pass
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.at = f"http://127.0.0.1:{self.s.server_port}/"
        for k in ("no_proxy", "NO_PROXY"):
            os.environ[k] = "127.0.0.1"

    def zip(self, name, F):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n, t in F.items():
                z.writestr(n, t)
        self.files["/" + name] = b.getvalue()
        return {"url": self.at + name, "bytes": len(b.getvalue()), "sha256": hashlib.sha256(b.getvalue()).hexdigest()}

    def list(self, v="1.0.1", **more):
        d = {"version": v, "parts": [{"name": "app", "folder": f"app-{v}", **self.zip("a.zip", {f"{place.NAME}.exe": "x", "power/main.py": "y"})}, {"name": "python", "folder": "python-3.13.17", **self.zip("p.zip", {"python313.dll": "x"})},
                                     {"name": "ai", "folder": "ai-b1", **self.zip("i.zip", {"llama-server.exe": "x"})}]}
        d["parts"][0].update(more)
        return d

    def test_a_list_from_somewhere_else(self):
        d = self.list()
        place.look_through(d, True)
        with self.assertRaises(place.Wrong):
            place.look_through(d)                                                                    # outside of a test only from the three places
        for x in ({"folder": "app-1/../../x"}, {"folder": "../app-1"}, {"folder": "app-.."}, {"sha256": ""}, {"bytes": "5"}, {"bytes": 0}, {"url": "https://example.com/x.zip"}, {"url": place.FROM[0] + "../../../x/y.zip"}, {"name": "python"}):
            with self.assertRaises(place.Wrong, msg=str(x)):
                place.look_through({**d, "parts": [{**d["parts"][0], **x}, *d["parts"][1:]]}, True)
        for x in ([], {}, {"version": "1"}, {"version": "1.0.0", "parts": None}, None, {"version": "9.9.9", "parts": []}):
            with self.assertRaises(place.Wrong):
                place.look_through(x, True)

    def test_only_what_was_tested_is_used(self):
        home, p = place.home(), self.list()["parts"][2]
        for bad in ({"sha256": "0" * 64}, {"bytes": p["bytes"] - 1}, {"bytes": p["bytes"] + 1}):
            with self.assertRaises(place.Wrong):
                place.bring({**p, **bad})
            self.assertFalse((home / "ai-b1").exists())
        self.assertEqual(list((home / "data/down").iterdir()), [])
        with self.assertRaises(place.Wrong):
            place.bring(p, lambda: False)
        self.assertEqual((place.bring(p) / "llama-server.exe").read_text(), "x")
        out = {"name": "ai", "folder": "ai-b2", **self.zip("z.zip", {"../../out.txt": "x", "llama-server.exe": "x"})}
        place.bring(out)
        self.assertFalse((home / "out.txt").exists() or (home.parent / "out.txt").exists())
        shutil.rmtree(home / "ai-b1")
        shutil.rmtree(home / "ai-b2")

    def test_an_update(self):
        home = place.home()
        now, new = self.list("1.0.0"), self.list("1.0.1")
        core.save(home / "power.json", now)
        self.files["/power.json"] = json.dumps(new).encode()
        with mock.patch.dict(os.environ, {"STUMF_POWER_LIST": self.at + "power.json"}), mock.patch.object(place.subprocess, "run", return_value=types.SimpleNamespace(returncode=1)) as run:
            with self.assertRaises(place.Wrong):                                                     # it's here, but it doesn't run: the old one stays
                place.update(lambda: True)
            self.assertEqual((place.listed()["version"], (home / "app-1.0.1").exists()), ("1.0.0", False))
            run.return_value.returncode = 0
            x = place.update(lambda: True)
            self.assertEqual((x, place.listed()["version"]), (home / "app-1.0.1" / f"{place.NAME}.exe", "1.0.1"))
            self.assertIsNone(place.update(lambda: True))                                            # nothing newer
            self.files["/power.json"] = json.dumps(now).encode()
            self.assertIsNone(place.update(lambda: True))                                            # never back to an older one
        (home / "app-0.9.0").mkdir()
        (home / "photos").mkdir()
        core.save(home / "power.json", now)
        place.tidy()
        self.assertEqual([(home / x).exists() for x in ("app-0.9.0", "app-1.0.1", "photos", "python-3.13.17")], [False, False, True, True])
        shutil.rmtree(home / "photos")

    def test_what_windows_is_told(self):
        E = place.entries(self.list("1.0.0"), Path(r"C:\Users\O'Neil\AppData\Local\STUMF Power"))
        self.assertEqual(sorted(E), sorted([place.RUN_KEY, place.APP_KEY]))
        self.assertEqual(list(E[place.RUN_KEY]), ["STUMF Power"])
        a = E[place.APP_KEY]
        self.assertEqual((a["DisplayName"], a["DisplayVersion"]), ("STUMF Power", "1.0.0"))
        self.assertIn("-Remove", a["UninstallString"])
        self.assertIn("O''Neil", a["UninstallString"])

    def test_the_menu(self):
        said = []
        act = lambda *a: lambda: said.append(a)                                     # noqa: E731
        words = lambda d: [t for t, _ in tray.items(d, act)]                        # noqa: E731
        self.assertEqual(words({"short": "Sharing 30% with Sam", "paired": True, "why": "in use"}), ["Sharing 30% with Sam", "", "Pause for an hour", "Pause until the next start", "Stop and remove"])
        self.assertEqual(words({"short": "Paused until the next start", "paired": True, "why": "paused"}), ["Paused until the next start", "", "Go on", "Stop and remove"])
        self.assertEqual(words({"short": "Waiting for your STUMF", "paired": False, "why": "off"}), ["Waiting for your STUMF", "", "Stop and remove"])
        tray.items({"short": "", "paired": True, "why": "idle"}, act)[-1][1][0][1]()
        self.assertEqual(said, [("remove",)])


@unittest.skipIf(os.name == "nt", "a real Windows tries the real thing: lab/windows_power.py")
class Running(unittest.TestCase):
    """The whole helper but its icon, linked with an owner through tests/stand_pipe.py, with tests/stand_brain.py as its AI."""

    def setUp(self):
        self.d = place.home()
        for x in ("data", "look"):
            shutil.rmtree(self.d / x, ignore_errors=True)
        (self.d / "look").mkdir()
        (self.d / "data/now").mkdir(parents=True)
        self.was = dict(PC)
        self.addCleanup(lambda: PC.update(self.was))
        self.C = load("../stumfos/lend_client")
        self.addCleanup(self.C.close)
        self.pipe = str(HERE / "stand_pipe.py")
        shutil.copy(self.pipe, APP / "stumf-pipe.exe")
        (APP / "stumf-pipe.exe").chmod(0o755)
        P = [mock.patch.dict(os.environ, {"STUMF_PIPE_TEST_FOLDER": str(self.d / "look"), "STUMF_LEND_TEST_HAS": "1"}), mock.patch.object(core, "AFTER", .3), mock.patch.object(main.Eyes, "HEAT", 1), mock.patch.object(place, "me", lambda *w: [sys.executable, "-W", "ignore", __file__, str(APP), "as", *w])]
        for p in P:
            p.start()
            self.addCleanup(p.stop)
        self.h = main.Helper()
        self.h.sys.start()
        for do in (self.h.lend.serve, self.h._mail):
            threading.Thread(target=do, daemon=True).start()
        self.addCleanup(self.h.stop)

    def link(self):
        w = self.C.new_word()
        d = main.tell({"do": "link", "line": self.C.line(w, self.pipe, self.d / "owner")})
        self.assertTrue(d["ok"] and d["waiting"], d)
        dev = self.wait(lambda: self.C.visit_desk(w, "Sam", self.pipe, self.d / "owner"))
        self.wait(lambda: self.C.state(dev).get("ok"))
        return dev

    def wait(self, f, s=20):
        end = time.monotonic() + s
        while time.monotonic() < end:
            r = f()
            if r:
                return r
            time.sleep(.2)
        self.fail("it took too long")

    def ask(self, dev, **d):
        return self.C.ask(dev, [{"role": "user", "content": json.dumps(d)}], 50)

    def test_the_whole_way(self):
        dev = self.link()
        self.assertEqual((dev["system"], dev["pc"]), ("Windows", core.sign(core.derive(next(iter(self.C._desks)))[1], "pc", UUID)[:16] if self.C._desks and len(next(iter(self.C._desks))) == 12 else dev["pc"]))
        r = self.ask(dev, say="hello")
        self.assertEqual((r["ok"], r["text"]), (True, "hello share=100"), r)
        self.assertEqual(self.h.sys.cage.job.said, 100)
        # somebody comes: their quiet seconds, a film, a sound, a second person at the PC, each counts
        for k, v in (("quiet", 3.0), ("full", True), ("other", True), ("sound", True)):
            with self.subTest(k):
                was, PC[k] = PC[k], v
                self.wait(lambda: self.C.state(dev)["share"] == {"percent": 30, "why": "in use"}, 5)
                self.assertEqual((self.h.sys.cage.job.said, self.h.lend.mine()["short"]), (30, "Sharing 30% with Sam"))
                self.assertEqual(self.h.sys.cage.job.memory, 4800)
                PC[k] = was
                self.wait(lambda: self.C.state(dev)["share"]["percent"] == 100, 5)
        for k, v, why in (("charger", False, "battery"), ("heat", 90.0, "hot")):
            was, PC[k] = PC[k], v
            self.wait(lambda: self.C.state(dev)["share"] == {"percent": 0, "why": why}, 15)
            PC[k] = was
            self.wait(lambda: self.C.state(dev)["share"]["percent"] == 100, 15)
        d = main.tell({"do": "pause", "for": "start"})
        self.assertEqual(d["short"], "Paused until the next start")
        self.assertEqual(self.ask(dev, say="x")["why"], "paused")
        REG.pop("now\\" + place.OWN_KEY)                                                              # Windows forgot it: the PC was started again
        self.wait(lambda: self.ask(dev, say="x")["ok"])
        # nothing it was asked stands anywhere
        self.ask(dev, say="a very private word")
        for f in self.d.rglob("*"):
            if f.is_file() and "data" in f.parts:
                self.assertNotIn(b"private", f.read_bytes(), f)
        self.assertIn("share 30% (in use)", (self.d / "data/log.txt").read_text())
        self.assertNotIn("Sam", (self.d / "data/log.txt").read_text())
        d = main.tell({"do": "stop"})
        self.assertEqual((d["paired"], d["stopped"]), (False, True))
        self.wait(lambda: not self.C.state(dev, 5)["ok"])

    def test_the_share_where_windows_gives_no_limit(self):
        with mock.patch.dict(os.environ, {"NO_RATE": "1"}):
            dev = self.link()
            PC["quiet"] = 2.0
            self.wait(lambda: self.C.state(dev)["share"]["percent"] == 30, 5)
            self.assertFalse(self.h.sys.cage.real)
            out = []
            t = threading.Thread(target=lambda: out.append(self.ask(dev, say="x", burn=5)))
            t.start()
            time.sleep(1.5)
            a, t0 = self.h.sys.cage.cpu(), time.monotonic()
            time.sleep(3)
            used = (self.h.sys.cage.cpu() - a) / (time.monotonic() - t0) / 12                           # the made-up PC has 12 threads, this one fewer: so it's under the limit or at it
            self.assertLess(used, .36)
            t.join()
            self.assertTrue(out[0]["ok"], out)

    def test_the_ai_is_brought_by_a_program_of_its_own(self):
        os.environ["STUMF_LEND_TEST_HAS"] = "0"
        core.save(self.d / "power.json", {"version": "1.0.0", "parts": [{"name": n, "folder": f"{n}-1", "url": place.FROM[0] + "x.zip", "bytes": 5, "sha256": "0" * 64} for n in ("app", "python", "ai")]})
        (self.d / "ai-1").mkdir(exist_ok=True)
        (self.d / "ai-1/llama-server.exe").write_text("x")
        PC["counted"] = True
        dev = self.link()
        self.wait(lambda: "isn't counted" in str(self.C.state(dev)["ai"].get("why")))
        self.assertFalse((self.d / "data/models").exists())
        PC["counted"] = False
        self.h.sys.get.next = 0
        self.wait(lambda: self.C.state(dev)["ai"]["state"] == "ready")
        self.assertTrue((self.d / "data/models/small.gguf").exists())
        self.assertFalse(self.h.sys.get.want)
        self.assertTrue(self.ask(dev, say="x")["ok"])
        main.tell({"do": "stop"})
        self.wait(lambda: not (self.d / "data/models").exists())

    def test_a_stop_ends_every_program(self):
        dev = self.link()
        self.ask(dev, say="x")
        pids = [*self.h.sys.cage.pids(), self.h.sys.way.p.pid]
        self.assertGreater(len(pids), 1)
        self.h.stop()
        self.wait(lambda: not any(Path(f"/proc/{p}/cmdline").exists() and Path(f"/proc/{p}/cmdline").read_bytes() for p in pids), 8)


SERVER = '''import json, os, sys, http.server
a = sys.argv
key = open(a[a.index("--api-key-file") + 1]).read().strip()
assert a[a.index("--host") + 1] == "127.0.0.1"
class H(http.server.BaseHTTPRequestHandler):
    def go(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n) or b"{}")
        ok = self.path == "/health" or self.headers.get("Authorization") == "Bearer " + key
        b = {"status": "ok"} if self.path == "/health" else {"choices": [{"message": {"content": "it works"}}], "usage": {"completion_tokens": 2}, "timings": {"predicted_per_second": 20}} if ok else {"error": {"message": "no"}}
        b = json.dumps(b).encode()
        self.send_response(200 if ok else 401); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = go
    def log_message(self, *_a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", int(a[a.index("--port") + 1])), H).serve_forever()
'''


@unittest.skipIf(os.name == "nt", "a real Windows tries the real thing: lab/windows_power.py")
class Ai(unittest.TestCase):
    """brain.py the way it runs in Windows: 127.0.0.1 with a password made at each start, its program a plain child."""

    def test_it(self):
        brain, d = main.fit(), place.home() / "b"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        s = d / "llama-server.exe"
        s.write_text(f"#!{sys.executable}\n" + SERVER)
        s.chmod(0o755)
        with mock.patch.dict(os.environ, {"STUMF_BRAIN_SERVER": str(s), "STUMF_BRAIN_DIR": str(d / "models"), "XDG_RUNTIME_DIR": str(d / "run"), "STUMF_BRAIN_PLAIN": "1"}), mock.patch.object(brain, "WINDOWS", True):
            m = {**brain.CATALOG[0], "parts": [{**brain.CATALOG[0]["parts"][0], "bytes": 5}], "bytes": 5, "pinned": True}
            with mock.patch.object(brain, "CATALOG", [m]):
                (d / "models").mkdir()
                (d / "models" / m["file"]).write_bytes(b"12345")
                st = brain.ready()
                self.assertEqual((st["state"], st["tok_s"]), ("ready", 20))
                r = brain.ask([{"role": "user", "content": "x"}], 20)
                self.assertEqual((r["text"], r["model"]), ("it works", m["name"]))
                key, port, p = (d / "run/stumf-brain/ai.key").read_text().strip(), brain._plan()["port"], brain._HAND[0]
                self.assertNotIn(key, " ".join(brain._plan()["flags"]))
                import http.client
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("POST", "/v1/chat/completions", "{}")
                self.assertEqual(c.getresponse().status, 401)
                self.assertTrue(brain.share(30))
                brain.stop()
                self.assertIsNotNone(p.poll())
                self.assertFalse(brain.running() or (d / "run/stumf-brain/ai.key").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["as"]:                          # one of the helper's own programs, with the stand-in for the AI
        os.environ["STUMF_BRAIN_DIR"] = main.brain_env(main.now())["STUMF_BRAIN_DIR"]        # the stand-in looks at it when it's loaded
        sys.modules["stumfos.brain"] = importlib.import_module("stumfos").brain = load("stand_brain")
        if sys.argv[2] == "get":
            ready = sys.modules["stumfos.brain"].ready
            sys.modules["stumfos.brain"].ready = lambda tell, **_kw: ready(tell)
        sys.exit(main.main(sys.argv[2:]))
    unittest.main()
