"""STUMF V3 on the stick: GitHub's own zip is unpacked, and anything else is left alone."""
import json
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

    def test_the_pc_keeps_the_name_the_old_fedora_answered_to(self):
        """A Fedora nobody named says "fedora", and so does Tailscale: his phone's address hangs on it."""
        from installer.install import old_name
        with tempfile.TemporaryDirectory() as t:
            e = Path(t)
            self.assertEqual(old_name(e), "fedora")
            (e / "os-release").write_text('NAME="Fedora Linux"\nDEFAULT_HOSTNAME="fedora-kde"\n')
            (e / "hostname").write_text("\n# nothing\n")
            self.assertEqual(old_name(e), "fedora-kde")
            (e / "hostname").write_text("beelink\n")
            self.assertEqual(old_name(e), "beelink")

    def test_the_list_of_fonts_isnt_shared_with_the_old_fedora(self):
        """The home folder is shared, and a list Fedora wrote there named fonts that aren't here: the desktop ended (Dec 25)."""
        from stumfos import osupdate
        ours = (Path(__file__).resolve().parent.parent / "image/overlay/etc/fonts/fonts.conf").read_text()
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            (r / "etc/fonts").mkdir(parents=True)
            fedoras = ours.replace("stumf-os/fontconfig<", "fontconfig<").replace("\t<!-- the following element", "\t<cachedir>~/.fontconfig</cachedir>\n\t<!-- the following element")
            (r / "etc/fonts/fonts.conf").write_text(fedoras)
            self.assertTrue(osupdate.own_fonts(r))
            now = (r / "etc/fonts/fonts.conf").read_text()
            self.assertEqual([x.strip() for x in now.splitlines() if "<cachedir" in x], ["<cachedir>/usr/lib/fontconfig/cache</cachedir>", '<cachedir prefix="xdg">stumf-os/fontconfig</cachedir>'])
            self.assertTrue(osupdate.own_fonts(r))                       # a second time changes nothing
            self.assertEqual((r / "etc/fonts/fonts.conf").read_text(), now)
        self.assertEqual([x.strip() for x in ours.splitlines() if "<cachedir" in x][1:], ['<cachedir prefix="xdg">stumf-os/fontconfig</cachedir>'])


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

    def test_the_time_zone_finds_itself_once_and_a_picked_one_stays(self):
        """2026-12-27: his laptop stood on world time. It was offline when it looked, and it never looked again."""
        with tempfile.TemporaryDirectory() as d:
            f, link, ran = Path(d) / "install.json", ["UTC"], []

            def run(*a, **_k):
                ran.append(a[-1])
                link[0] = a[-1]
            with mock.patch.object(live, "INSTALL", f), mock.patch.object(live, "run", run), mock.patch.object(live, "note"), mock.patch.object(live, "is_live", return_value=False), \
                    mock.patch.object(live, "read_json", lambda p, x=None: json.loads(Path(p).read_text()) if Path(p).exists() else x), \
                    mock.patch.object(live.os.path, "realpath", lambda p: "/usr/share/zoneinfo/" + link[0]), mock.patch.object(live, "network_zone", return_value="") as net:
                self.assertEqual(live.find_zone(), 1, "no answer yet: the system asks again")
                net.return_value = "America/New_York"
                self.assertEqual((live.find_zone(), ran), (0, ["America/New_York"]))
                link[0] = "UTC"                                          # his own choice, later
                self.assertEqual((live.find_zone(), len(ran)), (0, 1))
                f.unlink()
                link[0] = "Europe/Berlin"                                # picked before the first look
                self.assertEqual((live.find_zone(), len(ran), json.loads(f.read_text())["zone"]), (0, 1, "Europe/Berlin"))


if __name__ == "__main__":
    unittest.main()
