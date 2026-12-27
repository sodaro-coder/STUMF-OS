"""One look for everything that comes with the system: the same dark blue and cyan, readable, the same three buttons, and nothing of it on STUMF's own windows."""
import configparser
import importlib.util
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from stumfos import apps

ROOT = Path(__file__).resolve().parents[1]
OVER = ROOT / "image/overlay"
THEME = OVER / "usr/share/themes/Stumf"


def light(c):
    v = [int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + .05) / (y + .05)


class Look(unittest.TestCase):
    def read_well(self, words, on, least=4.5):
        self.assertGreaterEqual(contrast(words, on), least, f"{words} on {on}")

    def test_words_in_programs_are_readable(self):
        for v in ("3.0", "4.0"):
            css = (THEME / f"gtk-{v}/gtk.css").read_text()
            pairs = 0
            for rule in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
                bg = re.search(r"background(?:-color)?:\s*(#\w{6})", rule[1])
                fg = re.search(r"(?<!-)color:\s*(#\w{6})", re.sub(r"[\w-]+-color:[^;]*;", "", rule[1]))
                if bg and fg and "disabled" not in rule[0]:
                    pairs += 1
                    self.read_well(fg[1], bg[1])
            self.assertGreater(pairs, 8)
            named = dict(re.findall(r"@define-color (\w+) (#\w{6});", css))
            for a, b in (("theme_fg_color", "theme_bg_color"), ("theme_text_color", "theme_base_color"), ("theme_selected_fg_color", "theme_selected_bg_color")):
                self.read_well(named[a], named[b])

    def test_a_program_that_asks_for_the_dark_one_gets_the_same(self):       # GTK 4 with "prefer dark" looks for gtk-dark.css and falls back to grey without it
        for v in ("3.0", "4.0"):
            self.assertIn('@import url("gtk.css");', (THEME / f"gtk-{v}/gtk-dark.css").read_text())

    def test_frames_and_terminal_are_readable(self):
        rc = dict(ln.split(": ", 1) for ln in (THEME / "openbox-3/themerc").read_text().splitlines() if ": " in ln)
        self.read_well(rc["window.active.label.text.color"], rc["window.active.title.bg.color"])
        self.read_well(rc["window.inactive.label.text.color"], rc["window.inactive.title.bg.color"])
        self.read_well(rc["menu.items.text.color"], rc["menu.items.bg.color"])
        self.read_well(rc["menu.items.active.text.color"], rc["menu.items.active.bg.color"])
        foot = dict(ln.split("=", 1) for ln in (OVER / "etc/xdg/foot/foot.ini").read_text().splitlines() if "=" in ln)
        for k in ("foreground", "urls", *(f"regular{n}" for n in range(1, 8)), *(f"bright{n}" for n in range(8))):
            self.read_well(foot[k], foot["background"])
        self.read_well(foot["selection-foreground"], foot["selection-background"])

    def test_every_frame_has_the_three_buttons(self):
        self.assertIn("<layout>icon:iconify,max,close</layout>", (OVER / "etc/xdg/labwc/rc.xml").read_text())
        c = configparser.ConfigParser()
        c.read(OVER / "usr/share/glib-2.0/schemas/90_stumf-os.gschema.override")
        self.assertEqual(c["org.gnome.desktop.wm.preferences"]["button-layout"], "':minimize,maximize,close'")
        self.assertEqual((c["org.gnome.desktop.interface"]["gtk-theme"], c["org.gnome.desktop.interface"]["color-scheme"]), ("'Stumf'", "'prefer-dark'"))
        self.assertIn("glib-compile-schemas", (ROOT / "image/build.sh").read_text())           # without it the file does nothing
        self.assertIs(json.loads((OVER / "etc/chromium/master_preferences").read_text())["browser"]["custom_chrome_frame"], False)

    def test_the_colors_reach_programs_but_not_stumfs_own_windows(self):
        s = OVER / "usr/lib/stumf-os/session"
        self.assertIn("export QT_QPA_PLATFORMTHEME=gtk3", (s / "start").read_text())
        self.assertRegex((s / "ready").read_text(), r"dbus-update-activation-environment --systemd[^\n]*\\\n[^\n]*QT_QPA_PLATFORMTHEME")     # programs are started by the session's services
        self.assertNotIn("GTK_THEME", (s / "start").read_text())                               # it takes the whole look away from programs made with libadwaita
        self.assertIn("platformthemes/libqgtk3.so", (ROOT / "image/slim_qt.sh").read_text())

    def test_a_program_from_flathub_keeps_its_own_look(self):
        for line, off in (("/usr/bin/flatpak run org.kde.okular", True), ("featherpad", False)):
            with mock.patch.object(apps.shutil, "which", return_value=""), mock.patch.object(apps.subprocess, "Popen") as p, mock.patch.object(apps.subprocess, "run"):
                apps.start({"id": "x", "name": "x", "exec": line, "terminal": False, "icon": "", "file": "", "dir": ""})
            self.assertEqual(p.call_args[0][0][:3] == ["env", "-u", "QT_QPA_PLATFORMTHEME"], off)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "needs the screen toolkit")
class Windows(unittest.TestCase):
    """The installer on a small laptop. Every page and every word asked for is the business of test_setup.py; this is only about seeing them whole."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from stumfos import setup_ui
        cls.app, cls.ui = QApplication.instance() or QApplication([]), setup_ui

    def test_it_fits_above_the_edge_of_a_small_screen(self):
        from PySide6.QtCore import QRect
        for w, h in ((1366, 768), (1280, 720), (1024, 768), (1920, 1080)):
            with mock.patch.object(self.ui.Setup, "screen", lambda _s: mock.Mock(availableGeometry=lambda: QRect(0, 0, w, h))):
                x = self.ui.Setup()
            self.assertLessEqual(x.height() + 50 + 40, h)                    # STUMF's bar, and the frame with its title
            self.assertLess(x.width(), w)

    def test_a_long_name_keeps_its_end_and_an_and_sign(self):
        n = "Pictures/R&D/" + "a long folder name " * 9 + "/last"
        b = self.ui.Name(n)
        b.resize(300, 30)
        b.show()
        self.app.processEvents()
        t = b.text().replace("&&", "&")
        self.assertTrue(t.endswith("/last") and t.startswith("Pictures/R") and len(t) < len(n), t)
        self.assertEqual((b.accessibleName(), b.toolTip()), (n, n))
        self.assertEqual(self.ui.button("Tom & Jerry", lambda: None).text(), "Tom && Jerry")

    def test_the_two_ways_sound_different_to_a_screen_reader(self):
        from PySide6.QtWidgets import QPushButton
        x = self.ui.Setup()
        drive = {"model": "Drive", "size": 5e11, "holds": ["Windows 11"], "room": 6e10}
        x.place({"list": [dict(drive, way="alone"), dict(drive, way="beside")]})
        names = [b.accessibleName() for b in x.findChildren(QPushButton) if b.text() == "Choose this"]
        self.assertEqual([("is erased" in n, "Nothing is erased" in n) for n in names], [(True, False), (True, True)])


if __name__ == "__main__":
    unittest.main()
