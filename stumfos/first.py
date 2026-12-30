"""The first start of STUMF OS on a PC, once: it reads the hardware, says the one line that fits it (device.LINES), and asks whose PC this is when nobody
has said so yet. Full screen, before the desktop (stumf-first.service).

It never stands between anybody and the desktop. Escape goes on, the question goes on by itself after a minute without a press, an error ends it, and if it
hangs its own watchdog ends it (faulthandler, which needs no help from the program). The desktop only waits for its end, not for it to go well."""
from __future__ import annotations

import faulthandler
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import device, kit, power
from .kit import button, column, label, later, row

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

STEP, HOLD, ALONE, LONG = 430, 7, 60, 900       # ms for one line of the reading; seconds the line stays, the question and the last page wait, and the link word waits
LIT = {"weak": "#ffc76b", "fine": "#4fdcf7", "strong": "#6ff0b0", "beast": "#ff6fcf"}


class First(QWidget):
    def __init__(self, hardware: Optional[Dict[str, Any]] = None, ask: bool = True, live: bool = False, over: Callable[[], Any] = lambda: None):
        super().__init__()
        self.setWindowTitle("STUMF first start")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ask, self.live, self.over = ask, live, over
        self.d: Optional[Dict[str, Any]] = None
        self.tier, self.page, self.n, self.fade = "fine", "reading", 0, [1.0, 1.0]
        self.facts: List[Any] = []
        self.bg, self.box = QPixmap(), None  # type: QPixmap, Optional[QWidget]
        self.last, self.limit, self.ended = time.monotonic(), 0.0, False
        self.left: Optional[QLabel] = None
        self.go_on: Optional[QWidget] = None
        self.step, self.glow, self.look = QTimer(self), QTimer(self), QTimer(self)
        self.step.timeout.connect(self.stepped)
        self.glow.timeout.connect(self.glowed)
        self.look.timeout.connect(self.looked)
        self.look.start(1000)
        if hardware is None:
            later(device.read, self.got, self)
        else:
            self.got(hardware)

    def got(self, d: Any) -> None:
        if isinstance(d, Exception):
            print(f"The hardware couldn't be read: {type(d).__name__}: {d}", file=sys.stderr)
            return self.end()
        self.d, self.tier, self.facts = d, device.tier(d), device.facts(d)
        self.page, self.n = "reading", 0
        self.step.start(STEP)

    # ---- the pages one after the other
    def stepped(self) -> None:
        self.n += 1
        if self.n > len(self.facts) + 1:
            return self.say()
        self.update()

    def say(self) -> None:
        self.step.stop()
        self.page, self.n, self.fade = "line", len(self.facts), [0.0, 0.0]
        self.limit = time.monotonic() + HOLD
        self.setAccessibleName(device.LINES[self.tier])
        if os.environ.get("XDG_RUNTIME_DIR"):                 # also when it can't be written down for good: never twice before the next start
            try:
                Path(os.environ["XDG_RUNTIME_DIR"], "stumf-first-said").touch()
            except OSError:
                pass
        later(lambda: device.keep(said=time.strftime("%Y-%m-%d %H:%M"), tier=self.tier), lambda x: print(x, file=sys.stderr) if isinstance(x, Exception) else None, self)
        self.show_(self.next_button("Go on"))
        self.update()
        self.glow.start(40)

    def glowed(self) -> None:
        """The two halves of the line come up one after the other. Only the line itself is painted again."""
        i = 0 if self.fade[0] < 1 else 1
        self.fade[i] = min(1.0, self.fade[i] + .09)
        if self.fade[1] >= 1:
            self.glow.stop()
        self.update(self.words_at().toRect().adjusted(-4, -4, 4, 4))

    def next(self) -> None:
        self.last = time.monotonic()
        if self.page == "reading":
            return self.say() if self.d else self.end()
        if self.page == "line" and self.ask:
            return self.whose()
        if self.page == "line" and device.state()["mode"] == "guest":
            return self.lent()
        self.end()

    def whose(self, why: str = "") -> None:
        self.page = "whose"
        self.last, self.limit = time.monotonic(), 0

        def choice(pic: str, head: str, t: str, small: str, does: str, f: Callable[[], Any], key: str) -> QFrame:
            c = QFrame()
            c.setObjectName("card")
            i = QLabel()
            i.setPixmap(kit.icon(pic, kit.CYAN, self.px(52)))
            b = button(does, f, "go", tells=f"{head}: {does}")
            b.setMinimumHeight(self.px(46))
            b.setShortcut(key)
            v = kit.fill(QVBoxLayout(c), i, label(head, "s"), label(t), None, label(small, "dim"), b, gap=self.px(14))
            v.setContentsMargins(*[self.px(30)] * 4)
            return c
        h = QHBoxLayout()
        h.setSpacing(self.px(24))
        for x in (choice("person", "Mine", "Show my STUMF here. I sign in with my phone.", "This PC becomes one more screen of the STUMF I have at home, and helps him with its power.", "Show my STUMF", self.mine, "1"),
                  choice("people", "Someone else's", "A plain, friendly Linux that shares its power.", "Nothing of mine is put on it. Whoever uses it can see what is shared, pause it and stop it.", "Make it a plain Linux", self.guest, "2")):
            h.addWidget(x, 1)
        self.left = label("", "faint")
        self.show_(label("Whose PC is this?", "big"), label("You can change this later.", "dim"), *([label(why, "red")] if why else []), h, row(self.left, None, button("Decide later", self.end)), wide=True)

    def mine(self) -> None:
        self.wait("One moment", "The window that connects this PC to your STUMF opens on the desktop.")
        later(lambda: device.keep(mode="admin"), lambda x: self.whose(str(x)) if isinstance(x, Exception) else self.end(), self)

    def guest(self) -> None:
        self.wait("One moment", "This PC becomes a plain Linux.")
        later(lambda: device.guest(again=False), lambda x: self.whose(str(x)) if isinstance(x, Exception) else self.lent(), self)

    def lent(self) -> None:
        """A PC the stick has linked already is asked nothing."""
        later(power.now, lambda d: self.word() if isinstance(d, dict) and d["here"] and not power.icon(d) else self.shared(d), self)

    def word(self) -> None:
        from . import lend_ui, plain_pages as pages
        self.page = "word"
        self.last, self.limit = time.monotonic(), 0
        on = bool(pages.net_now()["kind"])
        w = lend_ui.page(None, lambda: later(power.now, self.shared, self), self.live)
        self.show_(label("Type the link word", "big"), label("This PC then links itself in the background, and you can go on."), w,
                   *([] if on else [label("This PC isn't on the internet yet. The word can be typed now; it links itself as soon as it is.", "amber")]),
                   row(*([] if on else [button("Join a Wi-Fi", self.wifi, "", "wifi")]), None, button("Later", self.end)), wide=True)
        w.f.setFocus()

    def wifi(self) -> None:
        from . import plain_pages as pages
        self.page = "wifi"
        w = pages.Wifi()
        s = kit.scroll(w)
        s.setMinimumHeight(self.px(520))
        self.show_(label("Pick your Wi-Fi", "big"), s, row(None, button("Go on", self.lent, "go")), wide=True)
        w.shown()

    def shared(self, d: Any = None) -> None:
        """The last page: two sentences, and where the icon is. It says how the linking goes and waits for nobody."""
        self.page = "shared"
        self.last, self.limit = time.monotonic(), 0
        self.how, self.how2 = label("", "s"), label("", "dim")
        pic = QLabel()
        pic.setPixmap(self.where())
        self.show_(label("This PC shares its power", "big"), label("All of it while nobody is here, and 30% while somebody is. Nobody sees your files, your screen or what you type."),
                   row(pic, column(self.how, self.how2, gap=self.px(6)), gap=self.px(26), grow=1), row(None, button("Start using this PC", self.end, "go")), wide=True)
        self.told(d if isinstance(d, dict) else power.now() if d is None else dict(power.NONE))

    def told(self, d: Any) -> None:
        if self.page != "shared" or not isinstance(d, dict):
            return
        linked = power.icon(d)
        self.how.setText(f"Linked with {d['who']}." if d["paired"] else f"{d['short']}. {d['text']}" if linked else "Not linked yet: Settings, Sharing power.")
        self.how2.setText("The arrow at the right of the bar holds its icon: how much right now, Pause, and Stop and remove." if linked else "")
        self.how2.setVisible(linked)

    def where(self) -> QPixmap:
        """The end of the bar with the arrow, and the icon under it."""
        w, h, r = self.px(300), self.px(130), self.devicePixelRatioF()
        p = QPixmap(round(w * r), round(h * r))
        p.setDevicePixelRatio(r)
        p.fill(Qt.GlobalColor.transparent)
        q = QPainter(p)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor("#17394a"), 1))
        q.setBrush(QColor("#050d14"))
        q.drawRoundedRect(QRectF(1, 1, w - 2, h * .42), 10, 10)
        n, y = self.px(26), h * .42 / 2 + 1
        x = self.px(24)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor("#1b4a5e"))
        q.drawRoundedRect(QRectF(x - n * .3, y - n * .8, n * 1.6, n * 1.6), 8, 8)
        for k, name in enumerate(("up", "wifi", "sound")):
            q.drawPixmap(QPointF(x + k * n * 2, y - n / 2), kit.icon(name, "#ffffff" if not k else kit.FAINT, n, r))
        f = self.face(17)
        q.setFont(f)
        q.setPen(QColor(kit.FAINT))
        q.drawText(QRectF(x + n * 6, 0, w - x - n * 6 - self.px(14), h * .42), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, time.strftime("%-I:%M %p"))
        q.setPen(QPen(QColor("#1f4454"), 1))
        q.setBrush(QColor("#0a1a25"))
        q.drawRoundedRect(QRectF(x - n * .45, h * .5, n * 1.9, n * 1.9), 10, 10)
        q.drawPixmap(QPointF(x, h * .5 + n * .45), kit.icon("bolt", kit.AMBER, n, r))
        q.end()
        return p

    def wait(self, t: str, more: str) -> None:
        self.page = "wait"
        self.show_(label(t, "big"), label(more, "dim"), wide=True)

    def end(self) -> None:
        if not self.ended:
            self.ended = True
            self.stop()
            self.over()

    def stop(self) -> None:
        for t in (self.step, self.glow, self.look):
            t.stop()

    def looked(self) -> None:
        """Once a second: does it go on by itself?"""
        now = time.monotonic()
        alone = now - self.last
        if self.page == "reading" and alone > 25 or self.page == "wait" and alone > 180:
            return self.end()
        if self.page == "line" and now > self.limit:
            return self.next() if self.ask or device.state()["mode"] == "guest" else self.end()
        if self.page == "whose":
            if self.left is not None:
                self.left.setText(f"This goes on by itself in {max(0, round(ALONE - alone))} seconds." if alone > ALONE - 30 else "")
            if alone > ALONE:
                self.end()
        elif self.page in ("word", "wifi") and alone > LONG or self.page == "shared" and alone > ALONE:
            self.end()
        elif self.page == "shared" and int(alone) % 3 == 0:
            later(power.now, self.told, self)

    def keyPressEvent(self, e: Any) -> None:
        self.last = time.monotonic()
        if e.key() == Qt.Key.Key_Escape:
            self.next() if self.page in ("reading", "word") else self.end()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.page in ("reading", "line"):
            self.next()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, _e: Any) -> None:
        self.last = time.monotonic()

    def mouseMoveEvent(self, _e: Any) -> None:
        self.last = time.monotonic()

    def jump(self, page: str, n: int = 99) -> None:
        """For the pictures: one page as it looks when it stands still."""
        self.step.stop()
        self.glow.stop()
        if page == "reading":
            self.page, self.n = page, n
        elif page == "line":
            self.say()
            self.glow.stop()
            self.fade = [1.0, 1.0]
        else:
            getattr(self, page)()
        self.update()

    # ---- how it looks
    def px(self, n: float) -> int:
        return round(n * max(.66, min(2.0, min((self.width() or 1366) / 1920, (self.height() or 768) / 1080) * 1.12)))

    def next_button(self, t: str) -> QWidget:
        b = button(t, self.next, "go")
        b.setMinimumWidth(self.px(150))
        b.setMinimumHeight(self.px(48))
        return b

    def show_(self, *parts: Any, wide: bool = False) -> None:
        """The parts of a page that can be pressed, over the painted picture."""
        if self.box is not None:
            self.box.hide()
            self.box.deleteLater()
        self.left = self.left if self.page == "whose" else None
        self.box = QWidget(self)
        self.box.setStyleSheet(kit.CSS + f"* {{ font-size: {self.px(20)}px; }} QLabel#s {{ font-size: {self.px(27)}px; }} QLabel#big {{ font-size: {self.px(46)}px; font-weight: 600; }} QLabel#dim {{ font-size: {self.px(19)}px; }} QLabel#faint {{ font-size: {self.px(17)}px; }}")
        kit.fill(QVBoxLayout(self.box), *([None, *parts, None] if wide else parts), gap=self.px(20))
        self.box.setProperty("wide", wide)
        self.lay()
        self.box.show()
        go = [b for b in self.box.findChildren(kit.QPushButton) if b.objectName() == "go"]
        (go[0] if len(go) == 1 else self).setFocus()
        self.update()

    def lay(self) -> None:
        if self.box is None:
            return
        w, h = self.width(), self.height()
        if self.box.property("wide"):
            n = min(self.px(1080), w - 48)
            self.box.setGeometry((w - n) // 2, self.px(40), n, h - 2 * self.px(40))
        else:
            self.box.setGeometry(round(w * .085), round(h * .74), max(self.px(170), self.box.sizeHint().width()), self.px(56))

    def resizeEvent(self, _e: Any) -> None:
        self.bg = QPixmap()
        self.lay()

    def words_at(self) -> QRectF:
        w, h = self.width(), self.height()
        return QRectF(w * .085, h * .30, w * .50, h * .30)

    def back(self) -> QPixmap:
        r = self.devicePixelRatioF()
        p = QPixmap(round(self.width() * r), round(self.height() * r))
        p.setDevicePixelRatio(r)
        q = QPainter(p)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, QColor("#04111a"))
        g.setColorAt(1, QColor("#020609"))
        q.fillRect(0, 0, w, h, g)
        c, k = QPointF(w * .775, h * .47), QColor(LIT[self.tier])
        g = QRadialGradient(c, h * .52)
        g.setColorAt(0, QColor(k.red(), k.green(), k.blue(), 34))
        g.setColorAt(1, QColor(k.red(), k.green(), k.blue(), 0))
        q.fillRect(0, 0, w, h, g)
        q.end()
        return p

    def paintEvent(self, e: Any) -> None:
        if self.bg.isNull() or self.bg_tier != self.tier:
            self.bg, self.bg_tier = self.back(), self.tier
        q = QPainter(self)
        q.setClipRect(e.rect())
        q.drawPixmap(0, 0, self.bg)
        if self.page not in ("reading", "line"):
            return
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, x = self.width(), self.height(), self.width() * .085
        self.text(q, x, h * .115, "STUMF OS", 22, kit.DIM, 600)
        if self.d is None:
            return self.text(q, x, h * .36, "Reading this PC", 46, kit.INK, 600)
        if self.page == "reading":
            self.text(q, x, h * .25, "Reading this PC", 46, kit.INK, 600)
            for n, (a, b) in enumerate(self.facts[:self.n]):
                y = h * .36 + n * self.px(58)
                new = n == self.n - 1
                self.text(q, x, y, a, 21, kit.CYAN if new else kit.FAINT)
                self.text(q, x + self.px(190), y, b, 25, kit.INK if new else "#c3dae3", 500, w * .56 - x - self.px(190))
        else:
            R = self.words_at()
            L = re.findall(r"[^.]+\.", device.LINES[self.tier])
            L = [t.strip() for t in L]
            size = 74.0
            while max(QFontMetricsF(self.face(size, 600)).horizontalAdvance(t) for t in L) > R.width() and size > 24:
                size -= 1
            f = QFontMetricsF(self.face(size, 600))
            y = R.bottom() - f.descent() - (len(L) - 1) * f.height() * 1.08
            for n, t in enumerate(L):
                c = QColor("#ffffff" if n == len(L) - 1 else kit.INK)
                c.setAlphaF(self.fade[min(n, 1)] if len(L) > 1 else self.fade[0])
                self.text(q, x, y + n * f.height() * 1.08, t, size, c, 600)
            self.text(q, x, h * .655, device.summary(self.d), 23, kit.INK)
            self.text(q, x, h * .655 + self.px(36), device.GOOD_FOR[self.tier], 21, kit.DIM)
        self.ring(q, QPointF(w * .775, h * .47), min(h * .29, w * .175))

    def face(self, size: float, weight: int = 400) -> QFont:
        f = QFont("Inter Display" if size >= 40 and "Inter Display" in QFontDatabase.families() else "Inter")
        f.setPixelSize(max(11, self.px(size)))
        f.setWeight(QFont.Weight(weight))
        return f

    def text(self, q: QPainter, x: float, y: float, t: str, size: float, color: Any, weight: int = 400, most: float = 0) -> None:
        f = self.face(size, weight)
        q.setFont(f)
        q.setPen(QColor(color))
        q.drawText(QPointF(x, y), QFontMetricsF(f).elidedText(t, Qt.TextElideMode.ElideRight, most) if most else t)

    def ring(self, q: QPainter, c: QPointF, r: float) -> None:
        """This PC as a ring: one stroke for every thread of the processor, inside it an arc for the memory and one for the graphics card's own."""
        d, k, done = self.d or {}, QColor(LIT[self.tier]), self.page == "line"
        dark = QColor("#17394a")
        t = min(192, max(1, d["threads"]))
        wide = min(self.px(9), 2 * math.pi * r / t * .56)
        few, R = t <= 32, QRectF(c.x() - r * .94, c.y() - r * .94, r * 1.88, r * 1.88)      # a small processor has pieces of a ring, a big one a crown of strokes
        for on, col in ((False, dark), (True, k)):
            if on and not (done or self.n >= 2):
                continue
            q.setPen(QPen(col, self.px(20) if few else wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for i in range(t):
                if few:
                    gap = 5 if t > 1 else 0
                    q.drawArc(R, round((90 - 360 * i / t - gap / 2) * 16), -round((360 / t - gap) * 16))
                    continue
                a = 2 * math.pi * i / t - math.pi / 2
                q.drawLine(QPointF(c.x() + r * .88 * math.cos(a), c.y() + r * .88 * math.sin(a)), QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a)))
        card = device.video_mb(d)
        for n, (at, share, col) in enumerate(((.74, d["ram_mb"] / 1024, QColor("#e9f5fa")), (.62, card / 1024, QColor(kit.AMBER)))):
            R = QRectF(c.x() - r * at, c.y() - r * at, 2 * r * at, 2 * r * at)
            q.setPen(QPen(dark, self.px(4)))
            q.drawEllipse(R)
            part = min(1.0, math.log2(1 + share) / (9 if not n else 5.2))
            if share and (done or self.n >= 3 + n):
                q.setPen(QPen(col, self.px(6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                q.drawArc(R, 90 * 16, -round(360 * 16 * part))
        b, s = {0: ("", ""), 1: ("", ""), 3: (device.gb(d["ram_mb"]), "of memory"), 4: (device.gb(card), "on the graphics card") if card else ("", "")}.get(-1 if done else self.n, (str(d["cores"]), "core" + "s" * (d["cores"] > 1)))
        for t_, size, col, dy, w in ((b, 60, "#ffffff", 8, 600), (s, 20, kit.DIM, 44, 400)):
            f = QFontMetricsF(self.face(size, w))
            self.text(q, c.x() - f.horizontalAdvance(t_) / 2, c.y() + self.px(dy), t_, size, col, w)


def main() -> int:
    faulthandler.enable()
    alive = lambda: faulthandler.dump_traceback_later(30, exit=True)      # noqa: E731
    alive()
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("stumf-first")
    kit.fonts()
    app.setFont(QFont("Inter"))
    from . import live
    w = First(ask=not device.mode(), live=live.is_live(), over=app.quit)
    kit.every(5000, alive, w)
    w.setMouseTracking(True)
    w.showFullScreen()
    w.activateWindow()
    app.exec()
    faulthandler.cancel_dump_traceback_later()
    sys.stdout.flush()
    os._exit(0)                                   # nothing that still runs beside the screen holds up the desktop


if __name__ == "__main__":
    sys.exit(main())
