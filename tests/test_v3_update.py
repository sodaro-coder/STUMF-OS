"""A STUMF V3 that can't start, or that his own launcher took back: noticed soon, and never written down as installed."""
import tempfile
import types
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

from stumfos import v3
from stumfos.common import Stop


class Update(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.head, self.clock, self.n = "old", [1000.0], [0]
        self.said, self.undone = [], []

        def git(*a, **k):
            if a[:2] == ("rev-parse", "HEAD"):
                return types.SimpleNamespace(returncode=0, stdout=self.head + "\n", stderr="")
            if a[0] == "merge-base":
                return types.SimpleNamespace(returncode=0 if a[2] == self.head else 1, stdout="", stderr="")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        def api(p, body=None, timeout=30):
            if p.endswith("apply"):
                self.head = "new"
                return {"ok": True}
            return {"error": "STUMF isn't answering (URLError)."} if self.down() else {"busy": False}

        def as_owner(*c, **k):
            return types.SimpleNamespace(stdout=f"{self.n[0]}\nactivating\n", returncode=0)

        def sleep(s):
            self.clock[0] += s
            self.tick()
        p = [mock.patch.object(v3, "git", git), mock.patch.object(v3, "api", api), mock.patch.object(v3, "look", lambda: {"behind": 1, "fits": {"ok": True}}),
             mock.patch.object(v3, "installed", lambda: {"head": "old"}), mock.patch.object(v3, "INSTALL", Path(t.name) / "none"), mock.patch.object(v3, "VAR", Path(t.name)), mock.patch.object(v3, "STATE", Path(t.name) / "state"),
             mock.patch.object(v3, "settings", lambda: {"home_snapshots": False, "channel": "stable"}), mock.patch.object(v3, "only_one", lambda _n: nullcontext()),
             mock.patch.object(v3, "undo", lambda auto=False: self.undone.append(auto)), mock.patch.object(v3, "note", lambda *a, **k: self.said.append(a)),
             mock.patch.object(v3.health, "as_owner", as_owner), mock.patch.object(v3.health, "stumf_says", lambda *a: None if self.head == "new" and self.down() else {"ok": True}),
             mock.patch.object(v3.time, "sleep", sleep), mock.patch.object(v3.time, "time", lambda: self.clock[0])]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        self.down, self.tick = (lambda: False), (lambda: None)

    def test_a_good_one(self):
        self.assertEqual(v3.install(), "new")
        self.assertEqual(len(self.said), 1)
        self.assertGreaterEqual(self.clock[0] - 1000, v3.WATCH_S)

    def test_one_that_crashes_is_taken_back_within_minutes(self):
        self.down = lambda: self.head == "new"
        self.tick = lambda: self.n.__setitem__(0, self.n[0] + 1)
        with self.assertRaisesRegex(Stop, "keeps stopping"):
            v3.install()
        self.assertEqual(self.undone, [True])
        self.assertLess(self.clock[0] - 1000, 120)
        self.assertFalse(self.said)

    def test_one_his_own_launcher_took_back_isnt_called_installed(self):
        self.tick = lambda: setattr(self, "head", "old") if self.clock[0] > 1060 else None
        with self.assertRaisesRegex(Stop, "by himself"):
            v3.install()
        self.assertFalse(self.said + self.undone)

    def test_taken_back_before_his_restart_was_seen_is_said_at_once(self):
        self.down = lambda: True                                 # a slow PC: his updater never answers in time
        real = v3.api
        with mock.patch.object(v3, "api", lambda p, *a, **k: real(p, *a, **k) if p.endswith("apply") else {"busy": True}), \
                mock.patch.object(v3, "took_back", lambda: "errors started right after it was installed"):
            self.tick = lambda: setattr(self, "head", "old") if self.clock[0] > 1060 else None
            with self.assertRaisesRegex(Stop, "errors started right after"):
                v3.install()
        self.assertLess(self.clock[0] - 1000, 120)


if __name__ == "__main__":
    unittest.main()
