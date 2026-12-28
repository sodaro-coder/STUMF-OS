"""One look for everything that comes with the system: the same dark blue and cyan, readable, the same three buttons, and nothing of it on STUMF's own windows."""
import configparser
import importlib.util
import json
import os
import re
import sys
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
        self.assertRegex((s / "ready").read_text(), r"(?m)^systemctl --user import-environment .*QT_QPA_PLATFORMTHEME")     # programs are started by the session's services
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

    TALK = """import json, sys
def out(**d): print("\\x01" + json.dumps(d), flush=True)
def ask(kind, **m):
    out(k="ask", kind=kind, **m); a = json.loads(sys.stdin.readline() or '""'); out(k="say", t=f"heard {kind}: {'account' if isinstance(a, dict) else a}"); return a
P = {"model": "Drive", "size": 1e11, "way": "alone", "holds": ["Windows 11"]}
out(k="say", t="Looking at this PC's drives."); ask("place", list=[P]); ask("who", least=4); out(k="say", t="Drive (100 GB), account aj.")
out(k="say", t="Everything on this drive goes for good.")
if ask("wipe", place=P, name="aj", word="ERASE", tell=["On it now: Windows 11."]) != "ERASE": out(k="stop", t="Nothing was changed."); sys.exit(1)
out(k="work", t="Installing STUMF OS"); [out(k="say", t=f"{i}/5 step") for i in range(1, 6)]; out(k="done", t="Take the stick out.")
"""

    def test_the_whole_install_goes_through_the_window(self):
        """2026-12-27, the owner's laptop: what the installer said after the account came on a page without a line for it, so the last question was
        never shown, the account was asked for again, and that second time was taken for a no."""
        import time
        from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
        x = self.ui.Setup([sys.executable, "-c", self.TALK])
        x.show()

        def page(want):
            end = time.time() + 20
            while x.pages.currentWidget().findChildren(QLabel)[0].text() != want and time.time() < end:
                self.app.processEvents()
                self.app.sendPostedEvents(None, 52)              # pages that are gone are really gone
                time.sleep(.01)
            w = x.pages.currentWidget()
            self.assertEqual(w.findChildren(QLabel)[0].text(), want, x.said)
            return w, {b.text(): b for b in w.findChildren(QPushButton)}, w.findChildren(QLineEdit)
        _, b, _ = page("Where should STUMF OS go?")
        b["Choose this"].click()
        b["Choose this"].click()                                  # a second press isn't an answer to the next question
        _, b, e = page("Who uses this PC?")
        for f, t in zip(e, ("Aj", "good word", "good word")):
            f.setText(t)
        b["Go on"].click()
        _, b, e = page("Last look")
        self.assertFalse(b["Erase and install"].isEnabled())
        e[0].setText("ERASE")
        b["Erase and install"].click()
        page("STUMF OS is on this PC")
        self.assertEqual([s for s in x.said if s.startswith("heard")], ["heard place: 1", "heard who: account", "heard wipe: ERASE"])
        self.assertIn("5/5 step", x.said)

    def test_a_line_that_cant_be_shown_never_hides_the_next_question(self):
        x = self.ui.Setup()
        with mock.patch.object(x.p, "readAllStandardOutput", lambda: b'\x01{"k": "say", "t": "x"}\n\x01{"k": "ask", "kind": "who"}\n'), mock.patch.object(self.ui.traceback, "print_exc"):
            real, x.got = x.got, lambda d: 1 / 0 if d["k"] == "say" else real(d)
            x.read()
        self.assertEqual(x.pages.currentWidget().findChildren(self.ui.QLabel)[0].text(), "Who uses this PC?")

    def test_the_two_ways_sound_different_to_a_screen_reader(self):
        from PySide6.QtWidgets import QPushButton
        x = self.ui.Setup()
        drive = {"model": "Drive", "size": 5e11, "holds": ["Windows 11"], "room": 6e10}
        x.place({"list": [dict(drive, way="alone"), dict(drive, way="beside")]})
        names = [b.accessibleName() for b in x.findChildren(QPushButton) if b.text() == "Choose this"]
        self.assertEqual([("is erased" in n, "Nothing is erased" in n) for n in names], [(True, False), (True, True)])


if __name__ == "__main__":
    unittest.main()
