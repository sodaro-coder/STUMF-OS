"""The window of lent power (stumfos/lend_ui.py) with the real service behind it: the code, who came with it, the pause, the end."""
import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    from stumfos import lend_ui
except ImportError:                              # the screen toolkit isn't on this computer
    lend_ui = None
from stumfos import lend, lend_client as C
from tests.test_lend import PROGRAM, PC


@unittest.skipUnless(lend_ui, "no screen toolkit here")
class Window(PC):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.out = []
        self.w = lend_ui.page(None, self.out.append)
        self.w.resize(900, 640)
        self.w.show()

    def words(self):
        return " | ".join(x.text() for x in self.w.pages.currentWidget().findChildren(QLabel))

    def until(self, what, seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            if what in self.words():
                return
            time.sleep(.02)
        self.fail(f"{what!r} never came: {self.words()}")

    def press(self, t):
        b = next(x for x in self.w.pages.currentWidget().findChildren(QPushButton) if x.text() == t and not x.isHidden())
        b.click()

    def test_the_whole_way(self):
        self.until("Type it on your phone: STUMF, Devices, Add a PC.")
        code = lend.code()["code"]
        self.assertIn(code, self.words())
        self.until("Good for 29:5")
        dev = C.pair(code, "Aj", PROGRAM, self.d / "owner", wait=30)
        self.until("Aj gets this PC's power")
        self.assertIn("100%", self.words())
        self.press("Pause for an hour")
        self.until("Paused until")
        self.assertEqual(C.state(dev)["share"]["why"], "paused")
        self.press("Go on")
        self.until("Nobody is at the PC")
        self.press("End it for good")
        self.until("Sharing again takes a new code")
        self.press("Back")
        self.until("Aj gets it")
        C.bye(dev)
        self.until("Aj doesn't use this PC any more")
        self.press("Done")
        self.assertEqual(self.out[0]["paired"], False)

    def test_later_and_why_not(self):
        self.until("Type it on your phone")
        self.press("Later")
        end = time.time() + 5
        while lend.state()["code_left"] and time.time() < end:
            time.sleep(.05)
        self.assertEqual((lend.state()["code_left"], len(self.out)), (0, 1))      # a code nobody looks at any more isn't left open
        lend.refuse = lambda program=None: "This is one of the owner's own PCs."
        w = self.w = lend_ui.page(None, self.out.append)
        self.until("one of the owner's own PCs")
        w.close()


if __name__ == "__main__":
    unittest.main()
