import tempfile
import unittest
import xml.dom.minidom as X
from pathlib import Path

from stumfos import inputs

BASE = (Path(__file__).resolve().parents[1] / "image/overlay/etc/xdg/labwc/rc.xml").read_text()


class Inputs(unittest.TestCase):
    def pads(self, t):
        return {d.getAttribute("category"): {c.tagName: c.firstChild.data for c in d.childNodes if c.nodeType == 1} for d in X.parseString(t).getElementsByTagName("device")}

    def test_a_touchpad_scrolls_with_the_fingers_and_a_wheel_as_always(self):
        p = self.pads(inputs.rc(BASE, inputs.DEFAULTS, {"touchpad": True, "mouse": False}))
        self.assertEqual((p["touchpad"]["naturalScroll"], p["default"]["naturalScroll"], p["touchpad"]["tapButtonMap"]), ("yes", "no", "lrm"))
        self.assertIn("ydotoold virtual device", p)
        p = self.pads(inputs.rc(BASE, {**inputs.DEFAULTS, "touch_natural": False, "mouse_natural": True}, {"touchpad": True, "mouse": True}))
        self.assertEqual((p["touchpad"]["naturalScroll"], p["default"]["naturalScroll"]), ("no", "yes"))

    def test_the_three_finger_tap_is_only_taken_while_no_mouse_is_there(self):
        for d, n in (({"touchpad": True, "mouse": False}, 2), ({"touchpad": True, "mouse": True}, 0), ({"touchpad": False, "mouse": True}, 0)):
            self.assertEqual(inputs.rc(BASE, inputs.DEFAULTS, d).count('button="Middle"'), n, d)
        self.assertNotIn("Middle", inputs.rc(BASE, {**inputs.DEFAULTS, "tap3": False}, {"touchpad": True, "mouse": False}))

    def test_the_shortcuts(self):
        t = inputs.rc(BASE, {**inputs.DEFAULTS, "ask": "C-A-s", "talk": "W-F9"}, {"touchpad": False, "mouse": False})
        self.assertIn('<keybind key="C-A-s"><action name="Execute" command="/usr/lib/stumf-os/session/wish ask"/>', t)
        self.assertIn('<keybind key="W-F9"><action name="Execute" command="/usr/lib/stumf-os/session/wish talk"/>', t)
        self.assertEqual(len(inputs.taken(t)), len(set(inputs.taken(t))), "no key does two things")
        self.assertIn("W-space", inputs.taken(BASE))
        for bad in ("a", "W-", "W-evil\"/>", "space"):
            self.assertIsNone(inputs.KEY.match(bad), bad)

    def test_which_devices_are_there(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)

            def dev(n, name, bus, tag):
                e = t / "sys" / f"event{n}"
                (e / "device/id").mkdir(parents=True)
                (e / "dev").write_text(f"13:{64 + n}\n")
                (e / "device/id/bustype").write_text(bus + "\n")
                (e / "device/name").write_text(name + "\n")
                (t / "udev").mkdir(exist_ok=True)
                (t / "udev" / f"c13:{64 + n}").write_text(f"E:ID_INPUT=1\nE:{tag}=1\n")
            see = lambda: inputs.devices(t / "udev", t / "sys")       # noqa: E731
            dev(1, "ASUE1403 Touchpad", "0018", "ID_INPUT_TOUCHPAD")
            dev(2, "ASUE1403 Mouse", "0018", "ID_INPUT_MOUSE")
            dev(3, "ydotoold virtual device", "0003", "ID_INPUT_MOUSE")
            self.assertEqual(see(), {"touchpad": True, "mouse": False})
            dev(4, "Logitech USB Receiver", "0003", "ID_INPUT_MOUSE")
            self.assertEqual(see(), {"touchpad": True, "mouse": True})


if __name__ == "__main__":
    unittest.main()
