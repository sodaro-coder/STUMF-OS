"""Lent power, in a window or inside another one (the first start and the guest desktop's settings): the code to type on the phone, who gets the power, what is
shared in plain words, and the pause. The work is done by lend.py's service, which this only asks.

    page(parent, done)     a widget; done(state) is called when whoever is there has finished with it or wants to do it later
    main()                 the same as a window of its own (`stumf-os lend window`)"""
from __future__ import annotations

import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from .setup_ui import CSS, button, label, scroll       # first: it knows where the screen toolkit is

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from . import lend

TITLE = "Sharing power"
MORE = """QLabel#code { font-family: "JetBrains Mono", "Noto Sans Mono", monospace; font-weight: 700; color: #ffffff; } QLabel#big { font-size: 46px; font-weight: 700; }
QFrame#codebox { background: #04141c; border: 2px solid #22cdf0; border-radius: 18px; } QLabel#k { color: #9fc3cf; font-size: 16px; }"""


class Asked(QObject):
    """An answer of the service comes back into the window's own thread; the window never stands still for it."""
    got = Signal(object, object)


def facts(who: str) -> List[List[str]]:
    return [["When", "Nobody at the PC for 5 minutes: all it has. Somebody at it: 30%. On its battery, too warm or short of memory: nothing."],
            ["What", "The processor, the graphics chip, memory (at most 30% of it while somebody is at the PC), and room on the drive for an AI's file."],
            ["For what", f"Public text, like web pages. {who} sends it over the internet, encrypted. It isn't kept on this PC."],
            ["Never", f"Your files, pictures, passwords and what's on the screen. {who} can't see or open anything here."],
            ["You notice", "While it helps, the fan can be louder and the PC uses more electricity."]]


class Page(QWidget):
    def __init__(self, parent: Optional[QWidget], done: Callable[[Dict[str, Any]], Any]):
        super().__init__(parent)
        self.done, self.state, self.shown, self.now = done, {}, "", {}      # type: ignore[var-annotated]
        self.code, self.until, self.busy = "", 0.0, False
        self.setStyleSheet(CSS.replace("QWidget#w", "QWidget#unused") + MORE)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        v.addWidget(self.pages)
        self.asked = Asked(self)
        self.asked.got.connect(lambda f, d: f(d))
        self.wait("One moment", "The part that shares this PC's power starts.")
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.step)
        self.tick.start(1000)
        self.ask(lend.state, self.first)

    # ---- talking with the service
    def ask(self, f: Callable[[], Dict[str, Any]], then: Callable[[Dict[str, Any]], None]) -> None:
        self.busy = True

        def go() -> None:
            d = f()
            try:
                self.asked.got.emit(then, d)
            except RuntimeError:                              # the window was closed meanwhile
                pass
        threading.Thread(target=go, daemon=True).start()

    def first(self, d: Dict[str, Any]) -> None:
        self.busy = False
        self.state = d
        self.sharing() if d.get("paired") else self.fresh(False)

    def fresh(self, again: bool) -> None:
        self.ask(lambda: lend.code(again), self.coded)

    def coded(self, d: Dict[str, Any]) -> None:
        self.busy = False
        if d.get("error"):
            return self.sorry(str(d["error"]))
        self.code, self.until = str(d["code"]), time.monotonic() + int(d["left"])
        self.show_code()

    def step(self) -> None:
        """Every second: the time left, and whether somebody came with the code."""
        if self.shown == "code":
            self.clock()
        if not self.busy and self.shown in ("code", "sharing"):
            self.ask(lend.state, self.told)

    def told(self, d: Dict[str, Any]) -> None:
        self.busy = False
        was, self.state = self.state, d
        if d.get("paired"):
            if self.shown != "sharing":
                self.sharing(True)
            else:
                self.live()
        elif self.shown == "sharing":
            self.over(str(d.get("said") or f"{was.get('who') or 'Nobody'} no longer gets this PC's power."))
        elif self.shown == "code":
            if not d.get("code_left"):
                self.over(str(d.get("said") or "The code ran out. Make a new one."))
            elif "net" in self.now:
                off = str(d.get("pipe") or "").startswith("offline")
                self.now["net"].setText("This PC isn't on the internet yet. Join a Wi-Fi or plug in a cable, the code stays the same." if off else "Waiting for you to type it." if d.get("pipe") else "")
                self.now["net"].setObjectName("red" if off else "dim")
                self.now["net"].setStyleSheet("color: #ff9c92;" if off else "")

    # ---- pages
    def put(self, name: str, *parts: Any, title: str, sub: str = "", buttons: Any = ()) -> None:
        self.shown, self.now = name, {}
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        v.addWidget(label(title, "h"))
        if sub:
            v.addWidget(label(sub, "dim"))
        for x in parts:
            if x is None:
                v.addStretch(1)
            elif isinstance(x, QWidget):
                v.addWidget(x)
            else:
                v.addLayout(x)
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addStretch(1)
        for b in buttons:
            h.addWidget(b)
        v.addLayout(h)
        old = self.pages.currentWidget()
        self.pages.addWidget(w)
        self.pages.setCurrentWidget(w)
        if old:
            self.pages.removeWidget(old)
            old.deleteLater()
        for b in buttons[-1:]:
            if name == "code":                                # Enter must not throw the code on the screen away
                w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                w.setFocus()
            else:
                b.setFocus()

    def wait(self, title: str, sub: str = "") -> None:
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setAccessibleName(title)
        self.put("wait", None, bar, None, title=title, sub=sub)

    def show_code(self) -> None:
        box = QFrame()
        box.setObjectName("codebox")
        v = QVBoxLayout(box)
        low = self.window().height() < 600                    # a small laptop
        v.setContentsMargins(20, *((8, 20, 10) if low else (22, 20, 18)))
        v.setSpacing(8 if low else 16)
        c = QLabel(self.code)
        c.setObjectName("code")
        c.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c.setAccessibleName("The code: " + " ".join(self.code.replace("-", ", ")))
        c.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        room = (self.window().width() or 1000) - 160
        c.setStyleSheet(f"font-size: {max(34, min(48 if low else 76, int(room / 9.6)))}px; letter-spacing: 3px;")
        bar = QProgressBar()
        bar.setRange(0, lend.GOOD_FOR)
        bar.setTextVisible(False)
        t = label("", "dim")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for x in (c, bar, t):
            v.addWidget(x)
        net = label("", "dim")
        self.put("code", None, box, label("Type it on your phone: STUMF, Devices, Add a PC.", "s"), net,
                 label("Whoever types it gets this PC's processor and graphics chip while they aren't needed here. Nobody gets to see anything on this PC, and whoever sits at it can pause or end this at any time."), None,
                 title="Share this PC's power", sub="This code connects it with one STUMF. It works once.",
                 buttons=(button("Later", self.later), button("New code", lambda: self.fresh(True))))
        self.now.update(bar=bar, time=t, net=net)
        self.clock()

    def clock(self) -> None:
        s = max(0, int(self.until - time.monotonic()))
        if "time" in self.now:
            self.now["bar"].setValue(s)
            self.now["bar"].setAccessibleName(f"{s // 60} minutes left")
            self.now["time"].setText(f"Good for {s // 60}:{s % 60:02d} more")

    def later(self) -> None:
        lend_cancel = lend.cancel
        threading.Thread(target=lend_cancel, daemon=True).start()
        self.finish()

    def finish(self) -> None:
        self.tick.stop()
        self.shown = "finished"
        self.done(self.state)

    def sharing(self, new: bool = False) -> None:
        d = self.state
        who = str(d.get("who") or "Somebody")
        top = QFrame()
        top.setObjectName("card")
        h = QHBoxLayout(top)
        h.setContentsMargins(26, 16, 26, 16)
        h.setSpacing(24)
        big, text = label("", "big"), label("")
        big.setWordWrap(False)
        text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h.addWidget(big)
        h.addWidget(text, 1)
        self.rest = QWidget()
        r = QHBoxLayout(self.rest)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(10)
        self.holds: List[QPushButton] = [button("Pause for an hour", lambda: self.do(lambda: lend.pause(1)), "small"), button("Until the next start", lambda: self.do(lambda: lend.pause("start")), "small", "Pause until the next start"),
                                         button("Until I switch it on", lambda: self.do(lambda: lend.pause("always")), "small", "Pause until I switch it on again"), button("Go on", lambda: self.do(lend.resume), "go")]
        for b in self.holds:
            r.addWidget(b)
        r.addStretch(1)
        card = QFrame()
        card.setObjectName("card")
        g = QGridLayout(card)
        g.setContentsMargins(26, 16, 26, 16)
        g.setHorizontalSpacing(24)
        g.setVerticalSpacing(10)
        g.setColumnStretch(1, 1)
        for n, (k, t) in enumerate(facts(who)):
            a = label(k, "k")
            a.setAlignment(Qt.AlignmentFlag.AlignTop)
            a.setWordWrap(False)
            g.addWidget(a, n, 0)
            g.addWidget(label(t), n, 1)
        inside = QWidget()
        v = QVBoxLayout(inside)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        for x in (top, self.rest, card, label('The bar at the bottom of the screen always shows "Sharing power" with the percent right now. Pausing and ending are there too, without a password.', "dim")):
            v.addWidget(x)
        v.addStretch(1)
        self.put("sharing", scroll(inside), title=f"{who} gets this PC's power" if new else TITLE, sub="It's connected. This is what it means:" if new else f"{who} gets it.",
                 buttons=(button("End it for good", self.sure), button("Done", self.finish, "go")))
        self.now.update(big=big, text=text)
        self.live()

    def live(self) -> None:
        d = self.state
        p, why, off = int(d.get("percent") or 0), str(d.get("why") or ""), d.get("why") == "paused"
        t = lend.PLAIN.get(why, "")
        if off:
            until = d.get("until")
            t = "Paused until " + (time.strftime("%I:%M %p", time.localtime(until)).lstrip("0") if until else "the next start of this PC" if d.get("pause") == "start" else "you switch it on again") + "."
        ai = d.get("ai") or {}
        if ai.get("state") == "getting":
            t += f" Its AI is being fetched ({int(ai.get('percent') or 0)}%)."
        self.now["big"].setText(f"{p}%")
        self.now["text"].setText(t)
        for b in self.holds[:3]:
            b.setVisible(not off)
        self.holds[3].setVisible(off)

    def do(self, f: Callable[[], Dict[str, Any]]) -> None:
        self.ask(f, self.told)

    def sure(self) -> None:
        who = str(self.state.get("who") or "Nobody")
        self.put("sure", None, title="End it for good?", sub=f"{who} can't use this PC any more, and the AI's file is removed. Sharing again takes a new code.",
                 buttons=(button("End it", self.end, "red"), button("Back", self.sharing)))

    def end(self) -> None:
        self.wait("Ending it")
        self.ask(lend.stop, lambda d: self.sorry(str(d["error"])) if d.get("error") else self.ended(d))

    def ended(self, d: Dict[str, Any]) -> None:
        self.busy = False
        self.state = d
        self.over("Ended. Nothing of it is left on this PC.", "This PC shares nothing")

    def over(self, t: str, title: str = "Share this PC's power") -> None:
        self.put("over", None, title=title, sub=t, buttons=(button("New code", lambda: self.fresh(True)), button("Done", self.finish, "go")))

    def sorry(self, t: str) -> None:
        self.busy = False
        self.put("sorry", None, title="It can't share right now", sub=t, buttons=(button("Try again", lambda: self.ask(lend.state, self.first)), button("Done", self.finish, "go")))


def page(parent: Optional[QWidget], done: Callable[[Dict[str, Any]], Any]) -> QWidget:
    return Page(parent, done)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setDesktopFileName("stumf-lend")                          # type: ignore[attr-defined]
    app.setFont(QFont("Noto Sans"))                               # type: ignore[attr-defined]
    w = QWidget()
    w.setObjectName("w")
    w.setWindowTitle(TITLE)
    w.setStyleSheet(CSS)
    room = w.screen().availableGeometry()
    w.resize(min(980, room.width() - 24), min(700, room.height() - 110))
    v = QVBoxLayout(w)
    v.setContentsMargins(*((28, 16, 28, 14) if w.height() < 650 else (44, 32, 44, 28)))
    v.addWidget(page(w, lambda _d: w.close()))
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
