"""The screen settings he chose come back at login, and a damaged or strange file does nothing."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import desk


class Screens(unittest.TestCase):
    def go(self, text):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(desk, "run") as r:
            f = Path(t, "s.json")
            f.write_text(text)
            self.assertEqual(desk.screens(f), 0)
            return [c.args for c in r.call_args_list]

    def test_his_choice(self):
        self.assertEqual(self.go(json.dumps({"HDMI-A-1": {"mode": "1920x1080", "scale": 1.25, "turn": "normal"}})),
                         [("wlr-randr", "--output", "HDMI-A-1", "--mode", "1920x1080", "--scale", "1.25", "--transform", "normal")])

    def test_strange_files(self):
        self.assertEqual(self.go("nonsense"), [])
        self.assertEqual(self.go("[1]"), [])
        self.assertEqual(self.go(json.dumps({"--off": {"scale": 1}, "a b": {}, "DP-1": 3})), [("wlr-randr", "--output", "--off", "--scale", "1")][:0])
        self.assertEqual(self.go(json.dumps({"DP-1": {"mode": "x; rm", "scale": 90, "turn": "up"}})), [("wlr-randr", "--output", "DP-1")])


class Eyes(unittest.TestCase):
    """The key that stops STUMF from looking works with nothing else running."""

    def test_off_and_on(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": t}), mock.patch.object(desk, "run") as r:
            f = Path(t, "stumf-eyes-off")
            self.assertIn("doesn't look", desk.eyes())
            self.assertTrue(f.exists())
            self.assertEqual(r.call_args.args[0], "notify-send")         # no desktop answered, so it's said another way
            desk.eyes("off")
            self.assertTrue(f.exists())
            desk.eyes()
            self.assertFalse(f.exists())
            desk.eyes("on")
            self.assertFalse(f.exists())


class FromPrograms(unittest.TestCase):
    """A folder, picture or film opened from any program lands in the right place, and the windows have buttons that can be hit."""

    def test_desk_files_opens_the_explorer_there(self):
        from stumfos import cli
        with mock.patch.object(desk, "send", return_value={"ok": True}) as s:
            self.assertEqual(cli.main(["desk", "files", "file:///tmp"]), 0)
            self.assertEqual((s.call_args.args, s.call_args.kwargs), (("page",), {"page": "files", "path": "/tmp"}))
            self.assertEqual(cli.main(["desk", "files"]), 0)
            self.assertEqual(s.call_args.kwargs, {"page": "files"})
        with mock.patch.object(desk, "send", return_value={"error": "x"}):
            self.assertEqual(cli.main(["desk", "files"]), 1)

    def test_every_kind_of_file_has_a_program_that_is_in_the_system(self):
        root = Path(__file__).resolve().parent.parent / "image"
        pkgs = {x.split("#")[0].strip() for x in (root / "packages.txt").read_text().splitlines()}
        m = (root / "overlay/etc/xdg/mimeapps.list").read_text()
        self.assertIn("inode/directory=stumf-files.desktop", m)
        self.assertNotIn("x-scheme-handler/http", m)                          # the browser choice stays the PC's own
        for want, pkg in (("mpv.desktop", "mpv"), ("lximage-qt.desktop", "lximage-qt"), ("featherpad.desktop", "featherpad")):
            self.assertIn(want, m)
            self.assertIn(pkg, pkgs)
        self.assertIn("udisks2", pkgs)                                        # without it no USB stick opens
        for f in ("stumf-files", "stumf-page"):
            t = (root / f"overlay/usr/share/applications/{f}.desktop").read_text()
            icon = t.split("Icon=")[1].splitlines()[0]
            self.assertTrue((root / f"overlay/usr/share/icons/hicolor/scalable/apps/{icon}.svg").is_file(), icon)

    def test_window_buttons_are_there_in_both_colours(self):
        d = Path(__file__).resolve().parent.parent / "image/overlay/usr/share/themes/Stumf/openbox-3"
        for b in ("close", "iconify", "max", "max_toggled"):
            for c in ("active", "inactive"):
                self.assertIn("<svg", (d / f"{b}-{c}.svg").read_text())


if __name__ == "__main__":
    unittest.main()
