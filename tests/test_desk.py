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


if __name__ == "__main__":
    unittest.main()
