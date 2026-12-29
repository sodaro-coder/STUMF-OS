"""Where the link word is typed (stumfos/lend_ui.py), with the real service behind it."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel

    from stumfos import lend_ui
except ImportError:                              # the screen toolkit isn't on this computer
    lend_ui = None
from unittest import mock

from stumfos import daemon, lend
from tests.test_lend import WORD, PC


@unittest.skipUnless(lend_ui, "no screen toolkit here")
class TheWord(PC):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.out = []
        self.w = self.page(False)

    def page(self, live):
        w = lend_ui.page(None, lambda: self.out.append(1), live)
        w.resize(700, 260)
        w.show()
        self.addCleanup(w.close)
        return w

    def words(self):
        return " | ".join(x.text() for x in self.w.findChildren(QLabel) if x.isVisibleTo(self.w))

    def until(self, what, seconds=10):
        end = time.time() + seconds
        while not what():
            self.assertLess(time.time(), end, self.words())
            self.app.processEvents()
            time.sleep(.02)

    def test_typing(self):
        f = self.w.f
        QTest.keyClicks(f, "r8ef ctw")
        self.assertEqual((f.text(), f.cursorPosition(), self.w.go.isEnabled()), ("R8EF-CTW", 8, False))
        self.assertIn("5 more", self.words())
        QTest.keyClicks(f, "cgcws")
        self.assertEqual((f.text(), self.w.go.isEnabled()), (WORD, True))
        QTest.keyClicks(f, "7")
        self.assertIn("1 too many", self.words())
        self.assertFalse(self.w.go.isEnabled())
        for _ in range(9):
            QTest.keyClick(f, Qt.Key.Key_Backspace)
        self.assertEqual(f.text(), "R8EF")
        QTest.keyClicks(f, "ol")
        self.assertEqual(f.text(), "R8EF-01")                                # read as they're meant
        f.setCursorPosition(2)
        QTest.keyClicks(f, "9")
        self.assertEqual((f.text(), f.cursorPosition()), ("R89E-F01", 3))    # the cursor stays where it is typed
        for t, x in (("u", "Is it a V?"), ("!", "\u201c!\u201d")):
            f.setText(t)
            f.typed(t)
            self.assertIn(x, self.words())
        i = "ab" * 32
        f.setText(f"STUMF link {WORD} {i}")                                  # the whole line, pasted
        f.typed(f.text())
        self.assertEqual((f.text(), f.line(), self.w.go.isEnabled()), (WORD, f"STUMF link {WORD} {i}", True))
        QTest.keyClick(f, Qt.Key.Key_Backspace)
        QTest.keyClicks(f, "s")
        self.assertEqual(f.line(), f"STUMF link {WORD}")                     # another word is another STUMF's, as far as anybody knows

    def test_it_links_itself_in_the_background(self):
        QTest.keyClicks(self.w.f, WORD)
        QTest.keyClick(self.w.f, Qt.Key.Key_Return)
        self.until(lambda: self.out)
        self.assertTrue(lend.state()["waiting"])
        self.come(self.visit())
        self.assertEqual(lend.state()["short"], "Sharing 100% with Sam")

    def test_the_stick(self):
        self.assertNotIn("stick", self.words() + self.w.keep.text() * self.w.keep.isVisibleTo(self.w))
        for on in (True, False):
            self.w, self.out = self.page(True), []
            self.w.keep.setChecked(on)
            with mock.patch.object(lend, "is_live", return_value=True), mock.patch.object(daemon, "ask", return_value={"ok": True}) as a:
                QTest.keyClicks(self.w.f, WORD)
                self.w.go.click()
                self.until(lambda: self.out)
            a.assert_called_once_with("device", timeout=60, stopped=False, **({"link": f"STUMF link {WORD}"} if on else {}))
        with mock.patch.object(lend, "is_live", return_value=True), mock.patch.object(daemon, "ask", return_value={"ok": False, "error": "The stick can't be written to."}):
            QTest.keyClicks(self.w.f, WORD)
            self.w.go.click()
            self.until(lambda: "can't be written" in self.words())           # said, and linked all the same
        self.assertEqual(len(self.out), 2)

    def test_a_no_is_said(self):
        with mock.patch.object(lend, "refuse", lambda program=None: "This is one of the owner's own PCs."):
            QTest.keyClicks(self.w.f, WORD)
            self.w.go.click()
            self.until(lambda: "own PCs" in self.words())
        self.assertEqual((self.out, self.w.f.text(), self.w.go.isEnabled()), ([], WORD, True))


if __name__ == "__main__":
    unittest.main()
