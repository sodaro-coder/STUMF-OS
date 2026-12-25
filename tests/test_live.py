"""STUMF V3 on the stick: GitHub's own zip is unpacked, and anything else is left alone."""
import os
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from stumfos import live


class Released(unittest.TestCase):
    def test_only_a_stick_marked_after_the_install_tests_installs(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "LiveOS").mkdir()
            here = {"version": "f44-20261224-1200"}
            f = Path(d) / "LiveOS/released.json"
            real = live.read_json
            with mock.patch.object(live, "STICK", Path(d)), mock.patch.object(live, "read_json", lambda p, x=None: here if str(p).endswith("deployment.json") else real(p, x)):
                self.assertFalse(live.released())
                f.write_text('{"version": "f44-20261223-0900"}')
                self.assertFalse(live.released())
                f.write_text("[]")
                self.assertFalse(live.released())
                f.write_text('{"version": "f44-20261224-1200"}')
                self.assertTrue(live.released())


class HalfAnInstall(unittest.TestCase):
    def test_only_one_that_reached_the_startup_menu_counts(self):
        from stumfos import onto
        with tempfile.TemporaryDirectory() as t:
            top = Path(t)
            self.assertFalse(onto.finished(top))
            (top / "stumfos/sys/f44-20260101-0101").mkdir(parents=True)          # stopped while it was copying or testing
            self.assertFalse(onto.finished(top))
            for state, there in (("", True), ("good", True), ("failed", False)):
                (top / "stumfos/state.json").write_text('{"systems": {"f44-20260101-0101": {"how": "install", "state": "%s"}}}' % state)
                self.assertEqual(onto.finished(top), there)


class Login(unittest.TestCase):
    def test_nothing_of_the_old_fedora_runs_before_the_desktop(self):
        here = Path(__file__).resolve().parent.parent
        for t in ((here / "image/overlay/etc/greetd/config.toml").read_text(), (here / "stumfos/live.py").read_text()):
            self.assertIn("source_profile = false", t)        # a ~/.profile that names a missing file would end the login without a word


class TwoZips(unittest.TestCase):
    def test_the_newest_download_wins(self):
        with tempfile.TemporaryDirectory() as t:
            for i, n in enumerate(("STUMF.v2-MAIN-BRANCH (1).zip", "STUMF.v2-MAIN-BRANCH.zip", "Another.zip")):
                (Path(t) / n).write_bytes(b"x")
                os.utime(Path(t) / n, (1000 + i, 1000 + i))
            self.assertEqual([x.name for x in live.packs(Path(t))], ["STUMF.v2-MAIN-BRANCH.zip", "STUMF.v2-MAIN-BRANCH (1).zip", "Another.zip"])


class Clock(unittest.TestCase):
    def test_a_clock_that_shows_local_time_is_read_as_local_time(self):
        import time
        with mock.patch.dict("os.environ", {"TZ": "America/New_York"}):
            for real in (1798119275, 1782900000):                       # winter and summer
                time.tzset()
                shown = real + time.localtime(real).tm_gmtoff
                self.assertAlmostEqual(live.local_clock(shown, shown + .5), real + .5, 3)
                self.assertEqual(live.local_clock(shown, real), 0.0, "the system already knows better")
        time.tzset()


if __name__ == "__main__":
    unittest.main()
