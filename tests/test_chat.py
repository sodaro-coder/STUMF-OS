"""The chat window (chat.py) with a stand-in for the AI."""
import os
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

from stumfos.common import Stop

READY = {"id": "a", "name": "Tiny", "state": "ready", "tok_s": 9.0, "percent": 100, "why": ""}


@unittest.skipUnless(QApplication, "PySide6 isn't here")
class Window(unittest.TestCase):
    def setUp(self):
        from stumfos import chat
        self.chat, self.app = chat, QApplication.instance() or QApplication([])
        self.app.setFont(QFont("Noto Sans"))
        self.asked, self.fetched, self.hold = [], [], threading.Event()
        me = self

        class AI:
            words = ["**Yes", "**, ", "it is `so", "`."]

            def state(self):
                return READY

            def fetch_apart(self):
                me.fetched.append(1)

            def stream(self, m, n, say, halt):
                me.asked.append(m)
                for w in self.words:
                    say(w)
                while me.hold.is_set() and not halt():
                    time.sleep(.01)
        self.ai = AI()
        self.w = chat.Chat(self.ai, watch=False)
        self.w.show()
        self.w.show_state(READY)
        self.addCleanup(self.w.close)

    def until(self, f):
        end = time.time() + 5
        while not f() and time.time() < end:
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(f())

    def test_a_question_and_its_answer(self):
        self.w.box.setPlainText("Is it?")
        self.assertTrue(self.w.go.isEnabled())
        self.w.press()
        self.assertEqual(self.w.go.text(), "Stop")
        self.until(lambda: not self.w.busy)
        self.assertEqual(self.w.talk, [{"role": "user", "content": "Is it?"}, {"role": "assistant", "content": "**Yes**, it is `so`."}])
        t = self.w.findChildren(self.chat.Answer)[0].toPlainText()
        self.assertEqual(t, "Yes, it is so.")
        self.w.send("And now?")
        self.until(lambda: not self.w.busy)
        self.assertEqual([m["role"] for m in self.asked[1]], ["system", "user", "assistant", "user"])
        self.w.new()
        self.assertEqual(self.w.talk, [])

    def test_stop(self):
        self.hold.set()
        self.w.send("Go on")
        self.until(lambda: self.w.words)
        self.w.press()
        self.until(lambda: not self.w.busy)
        self.assertEqual(self.w.go.text(), "Send")

    def test_a_plain_reason_when_it_cant(self):
        def stream(*_a):
            raise Stop("No memory now.")
        self.ai.stream = stream
        self.w.send("Hello")
        note = self.w.now[1]
        self.until(lambda: not self.w.busy)
        self.assertEqual((note.text(), self.w.talk), ("No memory now.", []))

    def test_states(self):
        self.w.show_state({**READY, "state": "getting", "percent": 41.4})
        self.assertIn("41%", self.w.what.text())
        self.assertFalse(self.w.box.isEnabled())
        self.assertFalse(self.w.get.isVisible())
        self.w.show_state({"id": "", "name": "", "state": "none", "why": "Too little memory."})
        self.assertEqual((self.w.why.text(), self.w.get.isVisible()), ("Too little memory.", False))
        self.w.show_state({**READY, "state": "none", "why": "It isn't here yet."})
        self.assertTrue(self.w.get.isVisible())
        self.w.get.click()
        self.until(lambda: self.fetched)

    def test_half_written_signs_are_never_shown(self):
        for t, want in (("a **bo", "a **bo**"), ("a **", "a "), ("use `ls", "use `ls`"), ("one\n\n**two**", "one\n\n**two**"), ("```\nx = 1", "```\nx = 1\n```"), ("done", "done"), ("x\n\n- ", "x\n\n")):
            self.assertEqual(self.chat.tidy(t).rstrip(" "), want.rstrip(" "), t)

    def test_a_long_talk_is_cut_at_its_start(self):
        self.w.talk = [{"role": r, "content": "x" * 3000} for r in ("user", "assistant") * 4] + [{"role": "user", "content": "last"}]
        m = self.w.fitting()
        self.assertEqual((m[0]["role"], m[1]["role"], m[-1]["content"]), ("system", "user", "last"))
        self.assertLess(sum(len(x["content"]) for x in m[1:]), 7100)


if __name__ == "__main__":
    unittest.main()
