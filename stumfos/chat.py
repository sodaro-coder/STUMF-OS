"""Ask this PC: a small chat window with the PC's own AI (brain.py). Everything stays on this PC: the AI has no network, and what is written here
is kept nowhere, so it's gone when the window closes. `stumf-os chat`"""
from __future__ import annotations

import sys
import threading
import time
from typing import Any, Dict, List, Optional

sys.path.append("/usr/lib/stumf-os/qt")                       # the screen toolkit STUMF OS carries (image/build.sh)

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QTextCursor, QTextDocument, QTextFormat, QTextListFormat
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget

from . import brain
from .common import Stop
from .setup_ui import CSS, button, label, scroll

TITLE = "Ask this PC"
SAFE = "Everything stays on this PC. Nothing you write here is sent or saved."
MORE = """QFrame#mine { background: #0f3646; border-radius: 16px; } QFrame#its { background: #081a24; border: 1px solid #16414f; border-radius: 16px; }
QTextBrowser { background: transparent; border: 0; selection-background-color: #1c7f99; } QPlainTextEdit { background: #04141c; border: 1px solid #2b7f96; border-radius: 14px; padding: 9px 12px; }
QPlainTextEdit:focus { border-color: #3fe0ff; } QLabel#who { color: #7fecff; font-size: 14px; font-weight: 600; } QLabel#note { color: #9fc3cf; font-size: 14px; } QLabel#bad { color: #ffb3aa; }"""
RULES = ("You are the AI that runs on this PC itself, without the internet. Answer briefly and clearly in the language of the question. Say so when you don't know something or it may have changed "
         "since you were made; never invent facts, links or sources. Use simple formatting only, and write formulas in plain text.")
IDEAS = ("Explain what a mortgage is in simple words", "Write a polite note to a neighbor about loud music", "Give me three quick dinners with eggs")


def tidy(t: str) -> str:
    """The answer so far, without a formatting sign that hasn't got its other half yet."""
    if t.count("```") % 2:
        return t + "\n```"
    head, sep, last = t.rpartition("\n\n")
    if last.count("**") % 2:
        a, _, b = last.rpartition("**")
        last = a + (f"**{b.rstrip()}**" if b.strip() else b)
    if last.replace("**", "").count("`") % 2:
        a, _, b = last.rpartition("`")
        last = a + (f"`{b}`" if b.strip() else b)
    return head + sep + last.rstrip("*#`_- ") if last.strip(" *#`-_") == "" else head + sep + last


class Answer(QTextBrowser):
    """One text, as high as it needs to be. Pictures and links in it are never fetched or opened."""

    def __init__(self) -> None:
        super().__init__()
        self.setOpenLinks(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(lambda s: self.setFixedHeight(int(s.height()) + 4))

    def loadResource(self, _kind: int, _url: Any) -> Any:
        return None

    def wheelEvent(self, e: Any) -> None:
        e.ignore()                                             # the whole talk moves, not the one answer

    def show_text(self, t: str) -> None:
        d = self.document()
        d.setMarkdown(tidy(t), QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        b = d.begin()
        while b.isValid():
            f, c = b.blockFormat(), QTextCursor(b)
            isit = lambda x: x.nonBreakableLines() or x.hasProperty(QTextFormat.Property.BlockCodeLanguage)            # noqa: E731
            code, cell = isit(f), c.currentTable() is not None
            f.setBottomMargin(0 if cell or code and b.next().isValid() and isit(b.next().blockFormat()) else 9)
            f.setTopMargin(0)
            f.setLineHeight(125, 1)
            if code:
                f.setBackground(QColor("#04141c"))
                f.setLeftMargin(10)
            if cell and c.currentTable().format().cellPadding() < 6:
                t = c.currentTable().format()
                t.setCellPadding(6)
                t.setBorderBrush(QColor("#22697d"))
                c.currentTable().setFormat(t)
            if b.textList():
                f.setBottomMargin(4)
                lf: QTextListFormat = b.textList().format()
                if lf.style() in (QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare):
                    lf.setStyle(QTextListFormat.Style.ListDisc)
                    b.textList().setFormat(lf)
            c.setBlockFormat(f)
            it = b.begin()
            while not it.atEnd():
                x = it.fragment()
                g = x.charFormat()
                g.setForeground(QColor("#b9f3ff" if code or g.fontFixedPitch() else "#e6f6fb"))
                g.setFontUnderline(False)
                if f.headingLevel():
                    g.setProperty(QTextFormat.Property.FontSizeAdjustment, 0)
                    g.setProperty(QTextFormat.Property.FontPixelSize, 19)
                    g.setFontWeight(QFont.Weight.Bold)
                if code or g.fontFixedPitch():
                    g.setFontFamilies([mono])
                    g.setProperty(QTextFormat.Property.FontPixelSize, 15)
                q = QTextCursor(d)
                q.setPosition(x.position())
                q.setPosition(x.position() + x.length(), QTextCursor.MoveMode.KeepAnchor)
                q.setCharFormat(g)
                it += 1
            b = b.next()


class Tell(QObject):
    said = Signal(int, str)
    done = Signal(int, str, float)
    state = Signal(dict)


class Chat(QWidget):
    def __init__(self, ai: Any = brain, watch: bool = True):
        super().__init__()
        self.ai, self.talk, self.n, self.halt = ai, [], 0, threading.Event()
        self.st: Dict[str, Any] = {}
        self.busy, self.asking, self.words, self.now = False, False, "", None
        self.setObjectName("w")
        self.setWindowTitle(TITLE)
        self.setStyleSheet(CSS + MORE)
        room = self.screen().availableGeometry()
        self.resize(min(820, room.width() - 24), min(760, room.height() - 90))
        self.tell = Tell()
        self.tell.said.connect(self.more)
        self.tell.done.connect(self.end)
        self.tell.state.connect(self.show_state)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 18, 26, 18)
        v.setSpacing(12)
        top = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(2)
        self.title, self.sub = label(TITLE, "s"), label("Looking at this PC", "note")
        names.addWidget(self.title)
        names.addWidget(self.sub)
        top.addLayout(names, 1)
        self.fresh = button("New talk", self.new, "small")
        self.fresh.hide()
        top.addWidget(self.fresh, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(top)
        self.list = QWidget()
        self.rows = QVBoxLayout(self.list)
        self.rows.setContentsMargins(0, 0, 8, 0)
        self.rows.setSpacing(12)
        self.rows.addStretch(1)
        self.area = scroll(self.list)
        self.area.verticalScrollBar().rangeChanged.connect(lambda _a, b: self.area.verticalScrollBar().setValue(b) if self.follow else None)
        self.area.verticalScrollBar().sliderMoved.connect(lambda x: setattr(self, "follow", x >= self.area.verticalScrollBar().maximum() - 40))
        self.follow = True
        v.addWidget(self.area, 1)
        self.card = QFrame()                                     # why there's no AI yet, and what can be done about it
        self.card.setObjectName("card")
        c = QVBoxLayout(self.card)
        c.setContentsMargins(24, 20, 24, 20)
        c.setSpacing(12)
        self.what, self.why, self.bar = label("", "s"), label("", "dim"), QProgressBar()
        self.bar.setTextVisible(False)
        self.get = button("Get it", self.fetch, "go")
        c.addWidget(self.what)
        c.addWidget(self.why)
        c.addWidget(self.bar)
        h = QHBoxLayout()
        h.addWidget(self.get)
        h.addStretch(1)
        c.addLayout(h)
        self.card.hide()
        v.addWidget(self.card)
        self.ideas = QWidget()
        i = QVBoxLayout(self.ideas)
        i.setContentsMargins(0, 0, 0, 0)
        i.setSpacing(8)
        for t in IDEAS:
            i.addWidget(button(t, lambda t=t: self.send(t), "small"), 0, Qt.AlignmentFlag.AlignLeft)
        self.ideas.hide()
        v.addWidget(self.ideas)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText("Ask something")
        self.box.setAccessibleName("Your question. Enter sends it, Shift and Enter starts a new line.")
        self.box.setFixedHeight(54)
        self.box.setTabChangesFocus(True)
        self.box.textChanged.connect(self.fit)
        self.box.installEventFilter(self)
        self.go = button("Send", self.press, "go")
        self.go.setMinimumWidth(104)
        self.go.setStyleSheet("min-height: 28px")               # as high as the empty box beside it
        foot.addWidget(self.box, 1)
        foot.addWidget(self.go, 0, Qt.AlignmentFlag.AlignBottom)
        v.addLayout(foot)
        v.addWidget(label(SAFE, "note"))
        self.paint = QTimer(self)
        self.paint.setSingleShot(True)
        self.paint.timeout.connect(self.draw)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        if watch:
            self.timer.start(1500)
            self.check()
        self.set_go()
        self.box.setFocus()

    # ---- how the AI is ------------------------------------------------------------------------------------------------------------------------
    def check(self) -> None:
        if self.asking:
            return
        self.asking = True

        def look() -> None:
            try:
                s = self.ai.state()
            except Exception as e:                             # noqa: BLE001 the window stays, whatever is wrong
                s = {"state": "error", "why": str(e)[:200], "name": ""}
            try:
                self.tell.state.emit(s)
            except RuntimeError:
                pass
        threading.Thread(target=look, daemon=True).start()

    def show_state(self, s: Dict[str, Any]) -> None:
        self.asking = False
        self.st = s
        k, name = s.get("state"), s.get("now") or s.get("name") or ""
        here = k in ("ready", "running")
        self.sub.setText(f"{name}, on this PC itself" + (f", about {s['tok_s']:.0f} words a second" if s.get("tok_s") else "") if here else "The AI of this PC")
        self.card.setVisible(not here)
        self.ideas.setVisible(here and not self.talk)
        self.box.setEnabled(here)
        self.bar.setVisible(k == "getting")
        self.get.setVisible(k in ("none", "error") and bool(s.get("id")))
        self.get.setText("Try again" if k == "error" else "Get it")
        self.get.setEnabled(True)
        if k == "getting":
            pc = float(s.get("percent") or 0)
            self.what.setText(f"Getting {name}: {pc:.0f}%" if not s.get("why") else f"Checking {name}")
            self.why.setText("You can go on using the PC, and close this window. It only takes a part of the internet connection.")
            self.bar.setRange(0, 0 if s.get("why") else 100)
            self.bar.setValue(int(pc))
        elif not here:
            self.what.setText("The download didn't work" if k == "error" else "This PC can have its own AI" if s.get("id") else "This PC has no AI of its own")
            self.why.setText(s.get("why") or "")
        self.set_go()

    def fetch(self) -> None:
        self.get.setEnabled(False)
        self.what.setText("Starting the download")
        threading.Thread(target=self.ai.fetch_apart, daemon=True).start()

    # ---- the talk --------------------------------------------------------------------------------------------------------------------------------
    def eventFilter(self, o: Any, e: Any) -> bool:
        if o is self.box and e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            if not self.busy:
                self.press()
            return True
        return super().eventFilter(o, e)

    def keyPressEvent(self, e: Any) -> None:
        if e.key() == Qt.Key.Key_Escape and self.busy:
            self.press()
        else:
            super().keyPressEvent(e)

    def fit(self) -> None:
        n = max(1, min(6, int(self.box.document().size().height())))
        self.box.setFixedHeight(54 + (n - 1) * self.box.fontMetrics().lineSpacing())
        self.set_go()

    def set_go(self) -> None:
        self.go.setText("Stop" if self.busy else "Send")
        self.go.setObjectName("" if self.busy else "go")
        self.go.style().polish(self.go)
        self.go.setEnabled(self.busy or bool(self.box.toPlainText().strip()) and self.box.isEnabled())
        self.fresh.setVisible(bool(self.talk) and not self.busy)

    def press(self) -> None:
        if self.busy:
            self.halt.set()
            self.go.setEnabled(False)
        elif self.go.isEnabled():
            t = self.box.toPlainText().strip()
            self.box.clear()
            self.send(t)

    def bubble(self, text: str, mine: bool) -> Any:
        f = QFrame()
        f.setObjectName("mine" if mine else "its")
        q = QVBoxLayout(f)
        q.setContentsMargins(18, 12, 18, 12)
        q.setSpacing(4)
        if mine:
            x: Any = label(text)
            x.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        else:
            x = Answer()
            x.setAccessibleName("Answer")
        note = label(text if not mine else "", "note")
        note.setVisible(not mine)
        q.addWidget(x)
        q.addWidget(note)
        x.setVisible(mine)
        row = QHBoxLayout()
        if mine:
            row.addStretch(1)
            row.addWidget(f, 4)
        else:
            row.addWidget(f, 9)
            row.addStretch(1)
        w = QWidget()
        w.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        self.rows.insertWidget(self.rows.count() - 1, w)
        return x, note

    def send(self, t: str) -> None:
        if self.busy or not t:
            return
        self.ideas.hide()
        self.follow = True
        self.bubble(t, True)
        self.talk.append({"role": "user", "content": t})
        self.now = self.bubble("Thinking" if self.st.get("state") == "running" else "Waking up, this takes a moment", False)
        self.busy, self.words = True, ""
        self.halt = halt = threading.Event()
        self.n += 1
        n, msgs = self.n, self.fitting()

        def work() -> None:
            t0, why = time.monotonic(), ""
            try:
                self.ai.stream(msgs, 1500, lambda x: self.tell.said.emit(n, x), halt.is_set)
            except Stop as e:
                why = str(e)
            except Exception as e:                             # noqa: BLE001
                why = f"Something went wrong: {str(e)[:160]}"
            try:
                self.tell.done.emit(n, why, time.monotonic() - t0)
            except RuntimeError:                               # the window was closed meanwhile
                pass
        threading.Thread(target=work, daemon=True).start()
        self.set_go()

    def fitting(self) -> List[Dict[str, str]]:
        """The last part of the talk that surely fits into the AI's working space, with the newest question in any case."""
        out: List[Dict[str, str]] = []
        room = 7000 if (self.st.get("ctx") or 4096) <= 4096 else 20000
        for m in reversed(self.talk):
            room -= len(m["content"])
            if out and room < 0:
                break
            out.insert(0, m)
        while out and out[0]["role"] != "user":
            out.pop(0)
        return [{"role": "system", "content": RULES}, *out]

    def more(self, n: int, t: str) -> None:
        if n != self.n or not self.now:
            return
        self.words += t
        if self.words.strip() and not self.paint.isActive():       # a fast AI writes quicker than anybody can see
            self.paint.start(50)

    def draw(self) -> None:
        self.paint.stop()
        if self.now and self.words.strip():
            x, note = self.now
            note.hide()
            x.show()
            x.show_text(self.words.lstrip())

    def end(self, n: int, why: str, _secs: float) -> None:
        if n != self.n or not self.now:
            return
        self.draw()
        x, note = self.now
        stopped = self.halt.is_set()
        if self.words.strip():
            self.talk.append({"role": "assistant", "content": self.words.strip()})
        else:
            self.talk.pop()                                    # a question without an answer isn't part of the talk
        t = why or ("You stopped it here." if stopped else "" if self.words.strip() else "It had no answer. Try other words.")
        note.setText(t)
        note.setObjectName("bad" if why else "note")
        note.style().polish(note)
        note.setVisible(bool(t))
        self.busy, self.now = False, None
        self.set_go()
        self.box.setFocus()

    def new(self) -> None:
        self.n += 1
        self.talk, self.now = [], None
        while self.rows.count() > 1:
            w = self.rows.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.show_state(self.st)

    def closeEvent(self, e: Any) -> None:
        self.halt.set()
        super().closeEvent(e)


def main(_a: Optional[List[str]] = None) -> int:
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("stumf-ask-pc")
    app.setFont(QFont("Noto Sans"))
    w = Chat()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
