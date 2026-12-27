"""PC Doctor's administrator half on a made-up PC: presets go on and off without leaving anything behind, and heat is held."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import tune
from stumfos.common import Stop

FILES = {"proc/sys/vm/swappiness": "120", "proc/sys/vm/vfs_cache_pressure": "100", "proc/sys/vm/dirty_bytes": "0", "proc/sys/vm/dirty_background_bytes": "0", "proc/sys/vm/dirty_ratio": "20", "proc/sys/vm/dirty_background_ratio": "10",
         "proc/sys/net/ipv4/tcp_congestion_control": "cubic", "sys/kernel/mm/transparent_hugepage/enabled": "always [madvise] never", "sys/block/mmcblk0/queue/scheduler": "none [mq-deadline] bfq",
         "sys/block/mmcblk0/queue/read_ahead_kb": "128", "sys/block/mmcblk0boot0/queue/scheduler": "[none]", "sys/block/zram0/queue/scheduler": "none", "sys/devices/system/cpu/intel_pstate/max_perf_pct": "100"}


class Tune(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.r = Path(self.t.name)
        for f, v in FILES.items():
            (self.r / f).parent.mkdir(parents=True, exist_ok=True)
            (self.r / f).write_text(v)
        self.mode = "balanced"

        def write(p, v):                       # the kernel answers a choice with brackets, and empties the twin of a setting
            f = self.r / p
            if "[" in FILES.get(p, ""):
                words = FILES[p].replace("[", "").replace("]", "").split()
                if v not in words:
                    raise OSError(22, "Invalid argument")
                v = " ".join(f"[{w}]" if w == v else w for w in words)
            if p.endswith("_ratio"):
                (self.r / p.replace("_ratio", "_bytes")).write_text("0")
            f.write_text(str(v))

        def run(*c, **_k):
            if c[:2] == ("powerprofilesctl", "set"):
                self.mode = c[2]
            out = {"get": self.mode, "list": "performance balanced power-saver"}.get(c[1], "") if c[0] == "powerprofilesctl" else ""
            return subprocess.CompletedProcess(c, 0 if c[0] == "powerprofilesctl" else 127, out, "")
        self.p = [mock.patch.object(tune, "ROOT", self.r), mock.patch.object(tune, "_write", write), mock.patch.object(tune, "run", run), mock.patch.object(tune, "STATE", self.r / "tune.json"), mock.patch.object(tune, "HELD", self.r / "tune-held"),
                  mock.patch.object(tune, "note"), mock.patch.object(tune, "memory", return_value={"total": 3800}), mock.patch.object(tune.WATCH, "on")]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.t.cleanup()

    def all(self):
        return {k: v for k, v in ((k.id, k.now()) for k in tune.KNOBS) if v is not None}

    def test_drives_that_differ_get_their_own_back(self):
        for f, v in (("scheduler", "[none] mq-deadline bfq"), ("read_ahead_kb", "4096")):
            FILES[f"sys/block/sda/queue/{f}"] = v
            self.addCleanup(FILES.pop, f"sys/block/sda/queue/{f}")
            (self.r / "sys/block/sda/queue").mkdir(parents=True, exist_ok=True)
            (self.r / f"sys/block/sda/queue/{f}").write_text(v)
        files = [f"sys/block/{d}/queue/{f}" for d in ("sda", "mmcblk0") for f in ("scheduler", "read_ahead_kb")]
        before = [(self.r / f).read_text() for f in files]
        tune.apply("max")
        self.assertEqual({tune.BY["drive"].now(), tune.BY["ahead"].now()}, {"bfq", "2048"})
        tune.apply("work")
        self.assertTrue(all(x["ok"] for x in tune.back()["done"]))
        self.assertEqual([(self.r / f).read_text() for f in files], before)
        self.assertEqual(tune.put({"../etc/shadow": "x", "proc/sys/vm/swappiness": "1"}), "")
        self.assertEqual((self.r / "proc/sys/vm/swappiness").read_text(), "120")

    def test_every_preset_goes_on_at_once_and_back_leaves_nothing(self):
        before = self.all()
        self.assertEqual(before["drive"], "mq-deadline")
        for name in ("work", "gaming", "ai", "max"):
            r = tune.apply(name)
            self.assertTrue(all(x["ok"] for x in r["done"]), r)
            now = self.all()
            for k, v in tune.wanted(name).items():
                if k in now:
                    self.assertEqual(now[k], v, (name, k))
            self.assertEqual(tune.state()["preset"], name)
        tune.apply("normal")
        self.assertEqual(self.all(), before)

    def test_from_one_to_the_next_nothing_of_the_first_stays(self):
        tune.apply("ai")
        self.assertEqual(self.all()["pages"], "always")
        tune.apply("gaming")                                        # it says nothing about big pages
        self.assertEqual(self.all()["pages"], "madvise")

    def test_the_way_back_survives_a_restart(self):
        tune.apply("max")
        tune.again()                                                # the processor's mode is still the quick one after a restart
        tune.back()
        self.assertEqual(self.mode, "balanced")

    def test_only_what_it_knows(self):
        for name, own in (("turbo", None), ("own", {"shell": "x"}), ("own", {"squeeze": "9999"}), ("own", {"drive": "; rm"})):
            with self.assertRaises(Stop):
                tune.apply(name, own)
        self.assertEqual(self.all()["squeeze"], "120")
        r = tune.apply("own", {"drive": "kyber", "squeeze": "180"})  # a value this drive doesn't have is said, the rest goes on
        self.assertEqual([(x["id"], x["ok"]) for x in r["done"]], [("drive", False), ("squeeze", True)])

    def test_heat_is_held_and_given_back(self):
        w = tune.Watch()
        top = lambda: int((self.r / "sys/devices/system/cpu/intel_pstate/max_perf_pct").read_text())  # noqa: E731
        for _ in range(3):
            w.step(90)
        self.assertEqual((w.held, top()), (90, 90))
        for _ in range(60):
            w.step(95)
        self.assertEqual(top(), tune.FLOOR)
        for _ in range(8):
            w.step(65)
        self.assertEqual(top(), tune.FLOOR + 10)
        w.free()
        self.assertEqual((w.held, top()), (100, 100))
        self.assertEqual(w.step(None), 100)

    def test_a_held_speed_is_given_back_after_the_helper_was_started_again(self):
        top = self.r / "sys/devices/system/cpu/intel_pstate/max_perf_pct"
        top.write_text("90")                                         # the owner's PC never went above 90
        w = tune.Watch()
        for _ in range(9):
            w.step(95)
        self.assertEqual(int(top.read_text()), 63)
        again = tune.Watch()
        self.assertEqual(again.held, 70)
        again.on(False)                                              # Normal, or Workspace, right after the new start
        self.assertEqual((again.held, top.read_text(), (self.r / "tune-held").exists()), (100, "90", False))

    def test_what_didnt_go_back_can_be_tried_again(self):
        tune.apply("max")
        with mock.patch.object(tune.BY["squeeze"], "_w", side_effect=OSError(5, "no")):
            self.assertFalse(all(x["ok"] for x in tune.back()["done"]))
        self.assertEqual(self.all()["squeeze"], "150")
        tune.back()
        self.assertEqual(self.all()["squeeze"], "120")


if __name__ == "__main__":
    unittest.main()
