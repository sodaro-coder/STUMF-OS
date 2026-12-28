"""Install STUMF OS, in a window: what stays, what goes, and buttons. The work is done by the same program as in a terminal (`stumf-os
install-pc --window`, onto.py), which this only talks to: one line of JSON each way. Closing the window before the last step changes nothing.

The same window saves a locked copy of STUMF onto the stick (`stumf-os setup copy`, safecopy.py): the passphrase goes straight to that program and
is never shown, kept or written down. Erasing takes the word ERASE typed here by the owner. STUMF can neither see nor use this window (his core/guard.py knows its name)."""
from __future__ import annotations

import json
import os
import sys
import traceback
from typing import Any, Callable, Dict, List, Optional

sys.path.append("/usr/lib/stumf-os/qt")                       # the screen toolkit STUMF OS carries (image/build.sh)
os.environ.setdefault("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")

from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

TITLE, COPY = "Install STUMF OS", "Save a copy of STUMF"
CSS = """* { font-family: "Inter", "Noto Sans"; font-size: 17px; color: #e6f6fb; }
QWidget#w { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #04111a, stop:1 #020609); }
QLabel { background: transparent; } QLabel#h { font-size: 32px; font-weight: 700; } QLabel#s { font-size: 21px; font-weight: 600; } QLabel#dim { color: #9fc3cf; } QLabel#good { color: #6ff0b0; } QLabel#red { color: #ff9c92; }
QFrame#card { background: #081a24; border: 1px solid #16414f; border-radius: 16px; } QFrame#row { background: #0b212c; border-radius: 10px; }
QPushButton { background: #0d2733; border: 1px solid #22697d; border-radius: 12px; padding: 12px 20px; min-height: 24px; }
QPushButton:hover, QPushButton:focus { border-color: #3fe0ff; background: #12394a; } QPushButton:disabled { color: #5f7f8a; border-color: #17333d; background: #08161d; }
QPushButton#go { background: #12b5d6; color: #021016; font-weight: 700; border: 0; } QPushButton#go:hover, QPushButton#go:focus { background: #45dcf7; } QPushButton#go:disabled { background: #0d3a47; color: #6d98a5; }
QPushButton#red { background: #d5483c; color: #ffffff; font-weight: 700; border: 0; } QPushButton#red:hover, QPushButton#red:focus { background: #f0604f; } QPushButton#red:disabled { background: #3a1916; color: #a88480; }
QPushButton#small { padding: 5px 14px; border-radius: 9px; }
QLineEdit { background: #04141c; border: 1px solid #2b7f96; border-radius: 10px; padding: 11px 14px; } QLineEdit:focus { border-color: #3fe0ff; }
QCheckBox { spacing: 12px; background: transparent; } QCheckBox::indicator { width: 24px; height: 24px; border-radius: 7px; border: 2px solid #3a93aa; background: #04141c; } QCheckBox::indicator:checked { background: #ff8a7d; border-color: #ff8a7d; image: url(/usr/share/stumf-os/tick.svg); }
QCheckBox:focus { color: #7fecff; }
QProgressBar { background: #0b212c; border: 0; border-radius: 5px; max-height: 10px; } QProgressBar::chunk { background: #22cdf0; border-radius: 5px; }
QMessageBox { background: #081a24; } QToolTip { background: #0b212c; color: #e6f6fb; border: 1px solid #22697d; padding: 6px; }
QScrollArea { border: 0; background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { width: 12px; background: transparent; } QScrollBar::handle:vertical { background: #2a6475; border-radius: 6px; min-height: 40px; } QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"""


def gb(n: float) -> str:
    return f"{n / 1e9:.0f} GB" if n >= 20e9 else f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


def label(t: str, name: str = "") -> QLabel:
    x = QLabel(t)
    x.setTextFormat(Qt.TextFormat.PlainText)
    x.setWordWrap(True)
    if name:
        x.setObjectName(name)
    return x


def button(t: str, f: Callable[[], Any], name: str = "", tells: str = "") -> QPushButton:
    b = QPushButton(t.replace("&", "&&"))         # one & alone would be swallowed as a shortcut's sign
    b.setObjectName(name)
    b.setAccessibleName(tells or t)                       # what a screen reader says where the words on the button aren't enough
    b.clicked.connect(lambda _=False: f())
    return b


class Name(QCheckBox):
    """A box to tick with a file's name. A long one loses its middle, never its end, so it's always clear which one it is."""

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(30)

    def resizeEvent(self, e: Any) -> None:
        super().resizeEvent(e)
        self.setText(self.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideMiddle, self.width() - 44).replace("&", "&&"))


class Setup(QWidget):
    def __init__(self, cmd: Optional[List[str]] = None, title: str = TITLE):
        super().__init__()
        self.title = title
        self.setObjectName("w")
        self.setWindowTitle(title)
        self.setStyleSheet(CSS)
        room = self.screen().availableGeometry()            # on a small laptop: above the edge of the screen, with STUMF's bar and the window's frame
        self.resize(min(1080, room.width() - 24), min(700, room.height() - 110))
        self.tight = self.height() < 650
        self.said: List[str] = []
        self.buf = b""
        self.way, self.working, self.ended = "", False, False
        self.now: Optional[QLabel] = None                    # the line under "Looking at this PC" that says what is being done: only while that page is shown
        self.asked = False
        self.keep: List[str] = []
        self.off: List[str] = []
        self.lines: List[Dict[str, Any]] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(*((28, 16, 28, 14) if self.tight else (44, 32, 44, 28)))
        self.pages = QStackedWidget()
        v.addWidget(self.pages)
        self.wait("Looking at this PC", "Nothing is changed.")
        self.p = QProcess(self)
        self.p.readyReadStandardOutput.connect(self.read)
        self.p.readyReadStandardError.connect(lambda: self.said.extend(x for x in bytes(self.p.readAllStandardError()).decode("utf-8", "replace").splitlines() if x.strip()))
        self.p.finished.connect(self.over)
        self.p.errorOccurred.connect(lambda _e: self.over(1))
        if cmd:
            self.p.start(cmd[0], cmd[1:])

    # ---- the talk ----------------------------------------------------------------------------------------------------------------------------------
    def read(self) -> None:
        self.buf += bytes(self.p.readAllStandardOutput())
        while b"\n" in self.buf:
            ln, self.buf = self.buf.split(b"\n", 1)
            t = ln.decode("utf-8", "replace")
            d: Any = {"k": "say", "t": t}
            if t.startswith("\x01"):
                try:
                    d = json.loads(t[1:])
                except ValueError:
                    pass
            self.asked = self.asked or d.get("k") == "ask"
            try:
                self.got(d)
            except Exception:                                # one line that can't be shown must never hide the question that comes after it
                traceback.print_exc()

    def got(self, d: Dict[str, Any]) -> None:
        k = d.get("k")
        if k == "say":
            L = [x.strip() for x in str(d.get("t") or "").splitlines() if x.strip()]
            self.said += L
            if L and self.now is not None and (self.working or len(L[-1]) < 90):
                self.now.setText(L[-1])
        elif k == "ask":
            {"way": self.choose, "erase": self.review, "install": self.beside, "lock": self.lock, "saved": self.saved, "failed": self.failed, "damaged": self.damaged, "place": self.place, "who": self.who, "wipe": self.wipe}.get(str(d.get("kind")), self.other)(d)
        elif k == "along":
            self.lines = d.get("lines") or []
        elif k == "work":
            self.working = True
            self.wait(str(d.get("t") or "Installing STUMF OS"), str(d.get("s") or "Keep the PC switched on. With a lot of data it can take an hour."))
        elif k in ("done", "stop"):
            self.end(k == "done", str(d.get("t") or ""), str(d.get("title") or ""))

    def answer(self, a: Any) -> None:
        """One answer for one question: a second press on the same button would be taken for the answer to the next one."""
        if not self.asked:
            return
        self.asked = False
        self.p.write((json.dumps(a) + "\n").encode())

    def over(self, code: int, *_a: Any) -> None:
        if not self.ended:
            self.end(False, "\n".join(self.said[-3:]) or "The installer stopped.")

    # ---- pages --------------------------------------------------------------------------------------------------------------------------------------
    def page(self, *parts: Any, title: str = "", sub: str = "") -> QWidget:
        self.now = None                                      # it goes with the page it was on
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
                v.addWidget(x, 1 if isinstance(x, (QScrollArea, QFrame)) and x.property("grow") else 0)
            else:
                v.addLayout(x)
        old = self.pages.currentWidget()
        self.pages.addWidget(w)
        self.pages.setCurrentWidget(w)
        if old:
            self.pages.removeWidget(old)
            old.deleteLater()
        return w

    def row(self, *bs: QWidget) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addStretch(1)
        for b in bs:
            h.addWidget(b)
        return h

    def wait(self, title: str, sub: str) -> None:
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setAccessibleName(title)
        now = label("", "dim")
        stop = [] if self.working else [button("Stop", self.close)]
        self.page(None, bar, now, None, self.row(*stop), title=title, sub=sub)
        self.now = now

    def choose(self, d: Dict[str, Any]) -> None:
        pc = d.get("pc") or {}
        h = QHBoxLayout()
        h.setSpacing(20)
        for n, t, does, more, name in (("1", f"Beside {short(pc.get('name'))}", "Nothing is erased.", "You pick STUMF OS or Fedora when the PC starts. You can take STUMF OS off again.", "go"),
                                       ("2", "Instead of everything", "STUMF and all he uses stays. The rest goes.", "You see the whole list first and choose what to keep. It goes only after STUMF OS has started well.", "")):
            c = QFrame()
            c.setObjectName("card")
            v = QVBoxLayout(c)
            v.setContentsMargins(*((22, 14, 22, 14) if self.tight else (28, 26, 28, 26)))
            v.setSpacing(8 if self.tight else 12)
            for x in (label(t, "s"), label(does), label(more, "dim")):
                v.addWidget(x)
            v.addStretch(1)
            v.addWidget(button("Choose this", lambda n=n: self.pick(n), name, f"Choose this: {t}. {does}"))
            h.addWidget(c, 1)
        self.page(h, label("Either way every API key, sign-in, setting, memory and file of STUMF comes along. It's read and listed before anything changes.", "good"),
                  self.copy_first(bool(d.get("saved"))), None, self.row(button("Stop", self.close)),
                  title="This is your PC", sub=f"STUMF is on {pc.get('model', 'this drive')} ({gb(pc.get('size') or 0)}), in {short(pc.get('name'))}, account {pc.get('user', '')}.")

    def copy_first(self, done: bool) -> QFrame:
        c = QFrame()
        c.setObjectName("card")
        h = QHBoxLayout(c)
        h.setContentsMargins(28, 16, 20, 16)
        h.setSpacing(20)
        t = label("A locked copy of STUMF is on the stick. It was read back and matches." if done else "First save a locked copy of STUMF onto this stick, with every key and every change that is only on this PC.", "good" if done else "")
        t.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h.addWidget(t, 1)
        h.addWidget(button("Save another copy" if done else "Save a locked copy", lambda: self.answer("3"), "" if done else "go"))
        return c

    def lock(self, d: Dict[str, Any]) -> None:
        least, (one, two) = int(d.get("least") or 10), (QLineEdit(), QLineEdit())
        says = label("", "dim")
        go = button("Save the copy", lambda: send(), "go")
        for x, t in ((one, "Passphrase"), (two, "The same once more")):
            x.setEchoMode(QLineEdit.EchoMode.Password)
            x.setPlaceholderText(t)
            x.setAccessibleName(t)
            x.setMaximumWidth(560)
            x.textChanged.connect(lambda _t: fresh())
            x.returnPressed.connect(lambda: send() if go.isEnabled() else two.setFocus())
        see = QCheckBox("Show what I type")
        see.toggled.connect(lambda on: [x.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password) for x in (one, two)])

        def fresh() -> None:
            a, b = one.text(), two.text()
            go.setEnabled(len(a) >= least and a == b)
            says.setText(f"At least {least} letters. A few words are easy to remember." if len(a) < least else "Type it once more." if not b else "The two aren't the same yet." if a != b else "Ready.")

        def send() -> None:
            a = one.text()
            one.clear()
            two.clear()
            self.answer(a)
            self.wait("Saving a locked copy of STUMF", "It's copied to the stick, then read back and compared. Nothing on this PC is changed. Leave the stick in.")
        back = button("Back", lambda: self.answer("")) if d.get("back") else button("Stop", self.close)
        pc = d.get("pc") or {}
        self.page(one, two, see, says, label("Write it down somewhere safe. Without it nobody can open the copy, and it can't be found again.", "red"), None, self.row(back, go),
                  title="Pick a passphrase", sub=f"It locks the copy of STUMF from {pc.get('model', 'this drive')}, account {pc.get('user', '')}, with every key in it. The copy stays on this stick only.")
        fresh()
        one.setFocus()

    def saved(self, d: Dict[str, Any]) -> None:
        bad = d.get("damaged") or []
        on = button("Go on", lambda: self.answer(""), "go") if d.get("back") else button("Close", self.close, "go")
        t = str(d.get("words") or "")
        if not d.get("back"):
            self.answer("")
            self.ended = True
        self.page(scroll(top(label(t))), self.row(on), title="The copy is safe on the stick" if not bad else f"The copy is on the stick, and {len(bad)} files on this PC are damaged")

    def failed(self, d: Dict[str, Any]) -> None:
        self.page(scroll(top(label(str(d.get("why") or "")))), self.row(button("Back", lambda: self.answer(""), "go")), title="No copy was made", sub="Nothing on this PC was changed.")

    def damaged(self, d: Dict[str, Any]) -> None:
        L, can = d.get("list") or [], int(d.get("can") or 0)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        for x in L[:300]:
            r = QFrame()
            r.setObjectName("row")
            q = QVBoxLayout(r)
            q.setContentsMargins(16, 10, 16, 10)
            q.setSpacing(4)
            q.addWidget(label(x["name"], "s"))
            q.addWidget(label(x["why"][:1].upper() + x["why"][1:] + "."))
            q.addWidget(label(f"Found: {x['is']}." if x.get("is") else "No whole copy was found.", "good" if x.get("is") else "red"))
            v.addWidget(r)
        v.addStretch(1)

        def send(a: str, title: str, sub: str) -> None:
            self.answer(a)
            self.wait(title, sub)
        bs = [button("Stop", self.close, "" if can else "go"), button("Go on without these", lambda: send("GO", "Going on", "Nothing is changed yet."))]
        if can:
            bs.append(button(f"Put the {can} whole {'one' if can == 1 else 'ones'} in place", lambda: send("MEND", "Putting whole copies in place", "The damaged files stay beside them."), "go"))
        self.page(scroll(w), self.row(*bs), title=f"{len(L)} of STUMF's {'file' if len(L) == 1 else 'files'} can't be read",
                  sub="Nothing has been changed. A damaged file is never thrown away: it stays beside the whole one.")

    def pick(self, n: str) -> None:
        self.way = n
        self.answer(n)
        self.wait("Reading everything of STUMF", "This can take a few minutes. Nothing is changed.")

    def along(self) -> QFrame:
        c = QFrame()
        c.setObjectName("card")
        g = QGridLayout(c)
        g.setContentsMargins(22, 16, 22, 16)
        g.setHorizontalSpacing(24)
        g.addWidget(label("Everything of STUMF comes along", "s"), 0, 0, 1, 2)
        for n, x in enumerate(self.lines):
            t = label(f"{x['name']}: {x['text']}")
            g.addWidget(t, 1 + n // 2, n % 2)
        g.setRowStretch(99, 1)
        g.setVerticalSpacing(14)
        return c

    def beside(self, d: Dict[str, Any]) -> None:
        def go() -> None:
            self.answer("INSTALL")
        self.page(scroll(self.along()), self.row(button("Stop", self.close), button("Install beside Fedora", go, "go")), title="Ready", sub="Nothing is erased. Fedora stays as it is and stays on the startup menu.")

    def other(self, d: Dict[str, Any]) -> None:
        def go() -> None:
            self.answer("GO")
            self.wait("Going on", "Nothing is changed yet.")
        i = max([n for n, x in enumerate(self.said) if x.startswith("THIS CAN'T BE READ")] or [0])
        self.page(scroll(top(label("\n".join(self.said[i + 1:])))), self.row(button("Stop, change nothing", self.close, "go"), button("Go on without these", go)),
                  title="Some of STUMF can't be read", sub="These stay where they are, but they can't be promised. Nothing has been changed.")

    def review(self, d: Dict[str, Any]) -> None:
        lk = d["list"]
        home, S = lk["home"], lk["systems"]
        self.off = list(d.get("off") or [])
        self.keep = []
        goes = QWidget()
        v = QVBoxLayout(goes)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        free = label("", "dim")
        word = QLineEdit()
        word.setPlaceholderText("Type ERASE")
        word.setAccessibleName("Type ERASE to confirm")
        word.setMaximumWidth(240)
        red = button("Erase and install", lambda: self.answer_list(word.text()), "red")
        again = button("Show the list again without them", lambda: self.answer_list(""), "go")
        again.hide()

        def fresh() -> None:
            n = sum(x["size"] for x in home["remove"] if x["path"] not in self.keep) + sum(x["size"] for x in S if x["pick"] and x["id"] not in self.off)
            free.setText(f"Free now {gb(lk['free'])}, afterwards about {gb(max(lk['free'], min(lk['total'], lk['free'] + n - 5e9)))}")
            again.setVisible(bool(self.keep))
            word.setVisible(not self.keep)
            red.setVisible(not self.keep)
            red.setEnabled(word.text() == "ERASE")
        word.textChanged.connect(lambda _t: fresh())

        def tick(L: List[str], key: str, on: bool) -> None:
            (L.remove if on and key in L else (lambda k: None) if on or key in L else L.append)(key)
            fresh()
        v.addWidget(label("Systems", "s"))
        for x in [x for x in S if x["pick"]] or [None]:
            v.addWidget(self.item(short(x["name"]), x["size"], x["id"] not in self.off, lambda on, k=x["id"]: tick(self.off, k, on)) if x else label("None", "dim"))
        v.addWidget(label("Your files that STUMF doesn't use", "s"))
        big = sorted(home["remove"], key=lambda x: -x["size"])
        for x in big[:200] or [None]:
            v.addWidget(self.item(x["path"] + ("/" if x.get("folder") else ""), x["size"], True, lambda on, k=x["path"]: tick(self.keep, k, on)) if x else label("None", "dim"))
        if len(big) > 200:
            v.addWidget(label(f"and {len(big) - 200} smaller ones, {gb(sum(x['size'] for x in big[200:]))}", "dim"))
        v.addStretch(1)
        stays = QWidget()
        s = QVBoxLayout(stays)
        s.setContentsMargins(0, 0, 8, 0)
        s.setSpacing(8)
        s.addWidget(label("All of STUMF", "s"))
        for x in self.lines:
            s.addWidget(label(f"{x['name']}: {x['text']}"))
        used = home["used"] + home["unsure"]
        s.addWidget(label(f"Your files he uses ({len(used)})", "s"))
        for x in used[:300]:
            s.addWidget(label(f"{x['path']}{'/' if x.get('folder') else ''}  ({gb(x['size'])})"))
        left = [x["name"] for x in S if not x["pick"]] + [f"{x['name']} on {x['drive']}" for x in lk.get("elsewhere") or []]
        if left:
            s.addWidget(label("Not touched", "s"))
            s.addWidget(label("\n".join(left)))
        for x in lk.get("sign_in_again") or []:
            s.addWidget(label("Sign in again", "s"))
            s.addWidget(label(x, "dim"))
        s.addStretch(1)
        h = QHBoxLayout()
        h.setSpacing(20)
        for t, name, w in (("Stays", "good", stays), ("Goes for good. Untick what you want to keep", "red", goes)):
            c = QFrame()
            c.setObjectName("card")
            q = QVBoxLayout(c)
            q.setContentsMargins(22, 18, 14, 14)
            q.addWidget(label(t, name))
            q.addWidget(scroll(w), 1)
            h.addWidget(c, 1)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        free.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        for w in (free, button("Stop", self.close), again, word, red):
            foot.addWidget(w)
        p = self.page(h, foot, title="What stays and what goes", sub="Nothing is erased now. It goes after STUMF OS has started well on this PC and every key and file of STUMF was found again.")
        p.layout().setStretch(2, 1)
        fresh()

    def item(self, name: str, size: int, on: bool, f: Callable[[bool], None]) -> QFrame:
        r = QFrame()
        r.setObjectName("row")
        h = QHBoxLayout(r)
        h.setContentsMargins(14, 8, 14, 8)
        b = Name(name)
        b.setChecked(on)
        b.toggled.connect(f)
        h.addWidget(b, 1)
        says = sized("")

        def word(on: bool) -> None:                  # a word beside the color
            says.setText(f"{gb(size)}, goes" if on else f"{gb(size)}, stays")
        b.toggled.connect(word)
        word(on)
        h.addWidget(says)
        return r

    def answer_list(self, word: str) -> None:
        if not self.keep and word != "ERASE":
            return
        self.answer({"keep": self.keep, "off": self.off, "word": "" if self.keep else word})
        self.wait("Looking again" if self.keep else "Writing down what you chose", "Nothing is erased yet.")

    # a PC without STUMF on it: the drive, a name and a password, and the word (whole.py)
    def place(self, d: Dict[str, Any]) -> None:
        L = d.get("list") or []
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        for n, p in enumerate(L, 1):
            alone = p.get("way") == "alone"
            c = QFrame()
            c.setObjectName("card")
            h = QHBoxLayout(c)
            h.setContentsMargins(24, 18, 20, 18)
            h.setSpacing(20)
            q = QVBoxLayout()
            q.setSpacing(6)
            what = f"Only STUMF OS, on {p['model']} ({gb(p['size'])})" if alone else f"Beside {other_system(p)}, on {p['model']}"
            q.addWidget(label(what, "s"))
            q.addWidget(label("Everything on this drive is erased." if alone else f"Nothing is erased. It uses the {gb(p['room'])} of free room, and you pick the system each time the PC starts.", "red" if alone else "good"))
            if alone:
                q.addWidget(label("On it now: " + (", ".join(p.get("holds") or []) or "nothing that was recognised") + ".", "dim"))
            elif p.get("locked"):
                q.addWidget(label("Windows is locked with BitLocker, so it may ask for its recovery key once. Have that key ready.", "dim"))
            h.addLayout(q, 1)
            h.addWidget(button("Choose this", lambda n=n: self.answer(str(n)), "" if alone and len(L) > 1 else "go", f"Choose this: {what}. {'Everything on this drive is erased.' if alone else 'Nothing is erased.'}"), 0, Qt.AlignmentFlag.AlignVCenter)
            v.addWidget(c)
        v.addStretch(1)
        both = any(p.get("way") == "beside" for p in L)
        self.page(scroll(w), *([] if both or not any("Windows" in x for p in L for x in p.get("holds") or []) else [label("To keep Windows too, first make at least 26 GB of free room in Windows: right-click Start, Disk Management, right-click C:, Shrink Volume. Then open this again.", "dim")]),
                  self.row(button("Stop", self.close)), title="Where should STUMF OS go?", sub="Nothing is changed yet. The stick isn't on this list.")

    def who(self, d: Dict[str, Any]) -> None:
        least = int(d.get("least") or 4)
        name, one, two = QLineEdit(), QLineEdit(), QLineEdit()
        says = label("", "dim")
        go = button("Go on", lambda: send(), "go")
        for x, t in ((name, "Your name"), (one, "A password for this PC"), (two, "The same password once more")):
            x.setPlaceholderText(t)
            x.setAccessibleName(t)
            x.setMaximumWidth(560)
            x.textChanged.connect(lambda _t: fresh())
        for x in (one, two):
            x.setEchoMode(QLineEdit.EchoMode.Password)
        name.returnPressed.connect(one.setFocus)
        one.returnPressed.connect(two.setFocus)
        two.returnPressed.connect(lambda: send() if go.isEnabled() else None)
        see = QCheckBox("Show what I type")
        see.toggled.connect(lambda on: [x.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password) for x in (one, two)])

        def fresh() -> None:
            n, a, b = name.text().strip(), one.text(), two.text()
            letters = any(c.isascii() and c.isalpha() for c in n)
            go.setEnabled(letters and len(a) >= least and a == b)
            says.setText("Your name needs at least one letter from A to Z." if not letters else f"The password needs at least {least} letters or numbers." if len(a) < least else "Type the password once more." if not b
                         else "The two passwords aren't the same yet." if a != b else "Ready.")

        def send() -> None:
            a = {"name": name.text().strip(), "password": one.text()}
            one.clear()
            two.clear()
            self.answer(a)
            self.wait("Getting the last look ready", "Nothing is changed yet.")
        self.page(name, one, two, see, says, None, self.row(button("Stop", self.close), go), title="Who uses this PC?",
                  sub="You log in with this when the PC starts, and type it before anything big is changed. It stays on this PC.")
        fresh()
        name.setFocus()

    def wipe(self, d: Dict[str, Any]) -> None:
        p, need = d.get("place") or {}, str(d.get("word") or "ERASE")
        alone = p.get("way") == "alone"
        box = QLineEdit()
        box.setPlaceholderText(f"Type {need}")
        box.setAccessibleName(f"Type {need} to confirm")
        box.setMaximumWidth(260)

        def go() -> None:
            if box.text() == need:
                self.answer(need)
        b = button("Erase and install" if alone else "Install beside it", go, "red" if alone else "go")
        b.setEnabled(False)
        box.textChanged.connect(lambda t: b.setEnabled(t == need))
        c = QFrame()
        c.setObjectName("card")
        v = QVBoxLayout(c)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(10)
        v.addWidget(label(f"{p.get('model')} ({gb(p.get('size') or 0)})", "s"))
        if alone:
            v.addWidget(label("Everything on this drive goes for good. It can't be brought back.", "red"))
            for t in d.get("tell") or []:
                v.addWidget(label(t))
            v.addWidget(label("Afterwards STUMF OS is the only system on it.", "dim"))
        else:
            v.addWidget(label(f"{other_system(p)} stays as it is. STUMF OS goes into the {gb(p.get('room') or 0)} of free room.", "good"))
        v.addWidget(label(f"You log in as {d.get('name')}."))
        self.page(c, None, self.row(button("Stop, change nothing", self.close, "" if not alone else "go"), box, b), title="Last look" if alone else "Ready", sub="Leave the stick in and the charger on." )

    def end(self, good: bool, t: str, title: str = "") -> None:
        self.ended = True
        if good:
            self.page(label(t), None, self.row(button("Later", self.close), button("Restart now", lambda: QProcess.startDetached("systemctl", ["reboot"]), "go")), title="STUMF OS is on this PC")
        else:
            self.page(scroll(top(label(t))), self.row(button("Close", self.close, "go")), title=title or "No copy was made" if title or self.title == COPY else "Nothing was installed" if t != "Nothing was changed." else "Nothing was changed")

    def closeEvent(self, e: Any) -> None:
        if self.working and not self.ended:
            QMessageBox.information(self, self.title, "It's installing. Wait until it says it's ready.")
            e.ignore()
            return
        if self.p.state() != QProcess.ProcessState.NotRunning and not self.ended:
            self.ended = True
            self.p.closeWriteChannel()                # no answer is a stop
            self.p.waitForFinished(15000)
        e.accept()


def other_system(p: Dict[str, Any]) -> str:
    return next((x.split(",")[0] for x in p.get("holds") or []), "the other system")


def short(name: Any) -> str:
    return str(name or "Fedora").split(" (")[0].replace(" Linux", "")


def sized(t: str) -> QLabel:
    x = label(t, "dim")
    x.setWordWrap(False)
    return x


def top(x: QLabel) -> QLabel:
    x.setAlignment(Qt.AlignmentFlag.AlignTop)
    return x


def scroll(w: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setWidget(w)
    s.setProperty("grow", True)
    return s


def main(a: List[str]) -> int:
    app = QApplication(sys.argv[:1])
    copy = a[:1] == ["copy"]
    app.setDesktopFileName("stumf-safe-copy" if copy else "stumf-home" if a[:1] == ["home"] else "stumf-install-pc")
    app.setFont(QFont("Noto Sans"))
    if a[:1] == ["home"]:                                      # as the owner himself, not as root
        from .home_ui import TITLE as HOME, Home
        h = Home(["/usr/bin/stumf-os", "home", "--window"], HOME)
        h.show()
        return app.exec()
    w = Setup(["/usr/bin/sudo", "stumf-os", "safe-copy" if copy else "install-pc", "--window"] if copy or not a else a, COPY if copy else TITLE)           # the stick's account has no password
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
