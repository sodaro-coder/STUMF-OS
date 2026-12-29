"""The desktop of somebody else's PC: a plain, friendly Linux with a bar, programs, windows, files, settings and apps from Flathub. It holds nothing of STUMF's
owner. What it does say, always, is that this PC shares its power: how much right now, who gets it, and the button that stops it.

The window manager is the same labwc with the same rules (rc.xml): "STUMF desktop" lies behind every program, "STUMF bar" stays above them, and the
two small windows "STUMF popup apps" and "STUMF popup right" open under the bar. Keys and other programs reach it over the same socket as STUMF's own
desktop (`stumf-os desk ...`), so every shortcut works here too. If this can't start, the plainer one (basic.py) does."""
from __future__ import annotations

import calendar
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import apps, desk, kit, plain_pages as pages, power
from .common import INSTALL, read_json, run
from .kit import Gauge, button, clear, column, label, later, line, row, tool

from PySide6.QtCore import QEvent, QPoint, QProcess, QRect, QSize, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QImage, QPainter, QPixmap, QRegion
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget

BAR, TALL = 50, 60                   # labwc makes no window lower than 60: the strip under the bar is clear and lets the mouse through
FRAMELESS = Qt.WindowType.FramelessWindowHint
PINNED = (("browser", "globe", "Browser"), ("files", "folder", "Files"))
SELF = {"stumf-settings": ("Settings", "gear"), "stumf-store": ("Get apps", "get"), "stumf-ask-pc": ("Ask this PC", "chat")}


def live() -> bool:
    return bool((read_json(INSTALL, {}) or {}).get("live"))


def named(w: QWidget, app: str) -> None:
    """Shows a window under a name of its own, so it has its own place among the open windows. The name is read when the window is made."""
    was = QGuiApplication.desktopFileName()
    QGuiApplication.setDesktopFileName(app)
    w.show()
    QGuiApplication.setDesktopFileName(was)


def do(*cmd: str) -> None:
    QProcess.startDetached(cmd[0], list(cmd[1:]))


def logout() -> None:
    """The window manager ends, and the login screen comes back (session/start)."""
    do("pkill", "-TERM", "-x", "-u", str(os.getuid()), "labwc")


# ---- behind the windows ----------------------------------------------------------------------------------------------------------------------------------
class Wall(QWidget):
    def __init__(self, d: "Desktop"):
        super().__init__(None, FRAMELESS)
        self.d, self.px, self.on = d, QPixmap(), None
        self.setWindowTitle("STUMF desktop")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def fresh(self) -> None:
        self.px = QPixmap()
        self.update()

    def paintEvent(self, e: Any) -> None:
        r = self.devicePixelRatioF()
        size = QSize(round(self.width() * r), round(self.height() * r))
        if self.px.size() != size:
            self.px = QPixmap.fromImage(paper(size))
            self.px.setDevicePixelRatio(r)
        q = QPainter(self)
        a = e.rect()
        q.drawPixmap(a, self.px, QRect(round(a.x() * r), round(a.y() * r), round(a.width() * r), round(a.height() * r)))

    def mousePressEvent(self, e: Any) -> None:
        self.d.shut()
        if e.button() == Qt.MouseButton.RightButton:
            m = QMenu(self)
            m.setStyleSheet(kit.CSS)
            for t, f in (("Files", lambda: self.d.open("files")), ("Browser", lambda: self.d.open("browser")), ("Terminal", lambda: self.d.open("terminal")), (None, None), ("Get apps", self.d.store),
                         ("Change the background", lambda: self.d.settings("background")), ("Screen settings", lambda: self.d.settings("screen")), ("Settings", self.d.settings)):
                m.addAction(t, f) if t else m.addSeparator()
            m.popup(e.globalPosition().toPoint())


def paper(size: QSize) -> QImage:
    k = pages.background()
    if k in kit.SCENES:
        return kit.scene(k, size.width(), size.height())
    im = QImage(k)
    if im.isNull():
        return kit.scene("night", size.width(), size.height())
    im = im.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    return im.copy((im.width() - size.width()) // 2, (im.height() - size.height()) // 2, size.width(), size.height()).convertToFormat(QImage.Format.Format_RGB32)


# ---- the bar ---------------------------------------------------------------------------------------------------------------------------------------------
class Task(QToolButton):
    """One open window. Press: to the front, or aside when it's there already. The middle button closes it."""

    def __init__(self, bar: "Bar", w: Dict[str, Any], mark: bool = False):
        super().__init__()
        self.bar, self.w = bar, w
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(20, 20))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(44)
        self.setMaximumWidth(210)
        self.setFixedHeight(38)
        self.setStyleSheet("QToolButton { text-align: left; }")
        self.clicked.connect(lambda _=False: bar.d.task(self.w["id"]))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.set(w)

    def set(self, w: Dict[str, Any]) -> None:
        self.w = w
        own = SELF.get(w["app"])
        t = w["title"] or w["app"] or "A window"
        self.setIcon(QIcon(kit.icon(own[1])) if own else self.bar.d.icon_of(w["app"]))
        self.setToolTip(t)
        self.setAccessibleName(t)
        self.setChecked(self.bar.d.front == w["id"])
        self.fit()

    def resizeEvent(self, e: Any) -> None:
        super().resizeEvent(e)
        self.fit()

    def fit(self) -> None:
        room = self.width() - 46
        t = self.fontMetrics().elidedText(self.toolTip(), Qt.TextElideMode.ElideRight, room).replace("&", "&&") if room > 30 else ""
        if t != self.text():
            self.setText(t)

    def mouseReleaseEvent(self, e: Any) -> None:
        if e.button() == Qt.MouseButton.MiddleButton:
            self.bar.d.window(self.w["id"], "close")
        super().mouseReleaseEvent(e)

    def menu(self, at: QPoint) -> None:
        m = QMenu(self)
        for t, k in (("Bring to the front", "front"), ("Put aside", "small"), ("Close", "close")):
            m.addAction(t, lambda k=k: self.bar.d.window(self.w["id"], k))
        m.popup(self.mapToGlobal(at))


class Bar(QWidget):
    def __init__(self, d: "Desktop"):
        super().__init__(None, FRAMELESS)
        self.d = d
        self.setWindowTitle("STUMF bar")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(kit.CSS)
        self.tasks: Dict[int, Task] = {}
        self.appsb = QToolButton()
        self.appsb.setText("Apps")
        self.appsb.setIcon(QIcon(kit.icon("apps", kit.CYAN)))
        self.appsb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.appsb.setIconSize(QSize(20, 20))
        self.appsb.setFixedHeight(38)
        self.appsb.setStyleSheet("QToolButton { font-weight: 600; padding: 5px 12px; }")
        self.appsb.clicked.connect(lambda _=False: d.toggle("apps"))
        self.room = QHBoxLayout()
        self.room.setSpacing(4)
        self.share = QPushButton()                      # the one part of this bar that is never hidden
        self.share.setObjectName("share")
        self.share.setStyleSheet("QPushButton#share { background: #0c2433; border: 1px solid #1f4454; border-radius: 10px; padding: 0; } QPushButton#share:hover { background: #14384a; } QPushButton#share:focus { border-color: #4fdcf7; }")
        self.share.setCursor(Qt.CursorShape.PointingHandCursor)
        self.share.setFixedHeight(38)
        self.share.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.gauge, self.sharet, i = Gauge(50, 8), label("Sharing power", wrap=False), QLabel()
        i.setPixmap(kit.icon("bolt", kit.AMBER, 18))
        h = QHBoxLayout(self.share)
        h.setContentsMargins(10, 0, 12, 0)
        h.setSpacing(8)
        for w in (i, self.sharet, self.gauge):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            h.addWidget(w)
        self.share.clicked.connect(lambda _=False: d.toggle("share"))
        self.net, self.vol = tool("nowifi", "Network", lambda: d.toggle("quick")), tool("sound", "Sound", lambda: d.toggle("quick"))
        self.bat = QToolButton()
        self.bat.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.bat.setIconSize(QSize(22, 22))
        self.bat.clicked.connect(lambda _=False: d.toggle("quick"))
        self.clock = QToolButton()
        self.clock.setStyleSheet("QToolButton { font-weight: 600; }")
        self.clock.setAccessibleName("Clock and calendar")
        self.clock.clicked.connect(lambda _=False: d.toggle("clock"))
        self.off = tool("power", "Log out, restart or shut down", lambda: d.toggle("power"))
        for b in (self.net, self.vol, self.bat, self.clock, self.off):
            b.setFixedHeight(38)
        self.vol.installEventFilter(self)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 0, 8, TALL - BAR)
        h.setSpacing(4)
        h.addWidget(self.appsb)
        for k, pic, t in PINNED:
            b = tool(pic, t, lambda k=k: d.open(k))
            b.setFixedHeight(38)
            h.addWidget(b)
        h.addSpacing(6)
        h.addLayout(self.room, 1)
        h.addSpacing(6)
        for w in (self.share, self.net, self.vol, self.bat, self.clock, self.off):
            h.addWidget(w)
        self.bat.hide()

    def paintEvent(self, _e: Any) -> None:
        q = QPainter(self)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        q.fillRect(self.rect(), Qt.GlobalColor.transparent)
        q.fillRect(0, 0, self.width(), BAR - 1, kit.QColor(5, 13, 20, 236))
        q.fillRect(0, BAR - 1, self.width(), 1, kit.QColor("#17394a"))

    def resizeEvent(self, _e: Any) -> None:
        self.setMask(QRegion(0, 0, self.width(), BAR))

    def eventFilter(self, w: Any, e: Any) -> bool:
        if w is self.vol and e.type() == QEvent.Type.Wheel:
            n = 5 if e.angleDelta().y() > 0 else -5
            later(lambda: (pages.set_level(pages.level()["volume"] + n), pages.level())[1], self.sound, self)
            return True
        return False

    def sound(self, d: Any) -> None:
        bad = isinstance(d, Exception)
        self.vol.setIcon(QIcon(kit.icon("mute" if bad or d["muted"] or not d["volume"] else "sound")))
        self.vol.setToolTip("No sound" if bad else "Sound is off" if d["muted"] else f"Sound {d['volume']}%")

    def windows(self, L: List[Dict[str, Any]]) -> None:
        for i in [i for i in self.tasks if i not in {w["id"] for w in L}]:
            t = self.tasks.pop(i)
            self.room.removeWidget(t)
            t.hide()
            t.deleteLater()
        while self.room.count() and self.room.itemAt(self.room.count() - 1).spacerItem():
            self.room.takeAt(self.room.count() - 1)
        for w in L:
            if w["id"] in self.tasks:
                self.tasks[w["id"]].set(w)
            else:
                self.tasks[w["id"]] = t = Task(self, w)
                self.room.addWidget(t, 10)
        self.room.addStretch(1)

    def signs(self) -> None:
        n = pages.net_now()
        self.net.setIcon(QIcon(kit.icon("cable" if n["kind"] == "cable" else ("", "wifi1", "wifi2", "wifi")[n["bars"]] if n["kind"] == "wifi" else "nowifi")))
        self.net.setToolTip("Connected by cable" if n["kind"] == "cable" else "Wi-Fi" if n["kind"] else "Not connected")
        b = charge()
        self.bat.setVisible(b is not None)
        if b:
            self.bat.setIcon(QIcon(kit.battery(b["percent"], b["plugged"])))
            self.bat.setText(f"{b['percent']}%")
            self.bat.setToolTip(b["words"])
            self.bat.setAccessibleName("Battery, " + b["words"])
        self.clock.setText(time.strftime("%-I:%M %p"))
        self.clock.setToolTip(time.strftime("%A, %B %-d"))

    def power(self, d: Dict[str, Any]) -> None:
        t = power.short(d)
        self.sharet.setText(t)
        self.gauge.show_(d["percent"], d["why"] == "paused")
        self.gauge.setVisible(d["paired"] and self.width() >= 1100)
        self.share.setAccessibleName(f"Sharing power: {t}. {power.words(d)}")
        self.share.setToolTip(power.words(d) + (f" Who gets it: {d['who']}." if d["who"] else ""))
        self.share.setFixedWidth(self.share.layout().sizeHint().width() + 2)


def charge(at: Path = Path("/sys/class/power_supply")) -> Optional[Dict[str, Any]]:
    """The battery, None on a PC without one."""
    full = now = 0
    how = ""
    for b in sorted(at.glob("BAT*")):
        try:
            c = int((b / "capacity").read_text())
            how = (b / "status").read_text().strip()
        except (OSError, ValueError):
            continue
        now, full = now + c, full + 100
    if not full:
        return None
    p = round(100 * now / full)
    plugged = how != "Discharging"
    return {"percent": p, "plugged": plugged, "words": f"{p}%, " + ("full" if how == "Full" or p >= 99 and plugged else "charging" if how == "Charging" else "on its charger" if plugged else "running on the battery")}


# ---- the two small windows under the bar -----------------------------------------------------------------------------------------------------------------
class Pop(QWidget):
    """Opens under the bar, closes when something else is pressed or with Escape."""

    def __init__(self, d: "Desktop", title: str):
        super().__init__(None, FRAMELESS)
        self.d, self.gone, self.was = d, 0.0, ""
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(kit.CSS)
        self.f = QFrame()
        self.f.setObjectName("pop")
        kit.fill(QVBoxLayout(self), self.f)

    def changeEvent(self, e: Any) -> None:
        super().changeEvent(e)
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and self.isVisible() and not QApplication.activePopupWidget():
            self.shut()

    def shut(self) -> None:
        if self.isVisible():
            self.gone = time.monotonic()
            self.hide()

    def keyPressEvent(self, e: Any) -> None:
        self.shut() if e.key() == Qt.Key.Key_Escape else super().keyPressEvent(e)

    def up(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()


class Tile(QToolButton):
    def __init__(self, a: Dict[str, Any], f: Callable[[], Any], pic: Optional[QIcon] = None):
        super().__init__()
        self.a = a
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIcon(pic or kit.app_icon(a["icon"], a["name"]))
        self.setIconSize(QSize(44, 44))
        self.setStyleSheet("QToolButton { font-size: 13px; padding: 8px 2px; }")
        self.ensurePolished()
        self.setFixedSize(118, 112)
        self.setText(two(a["name"], self.fontMetrics(), 108).replace("&", "&&"))
        self.setToolTip(a["name"] + (f"\n{a['about']}" if a["about"] else ""))
        self.setAccessibleName(a["name"])
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda _=False: f())


def two(name: str, m: Any, room: int) -> str:
    """A name on one line, or on two when it's long."""
    if m.horizontalAdvance(name) <= room:
        return name + "\n"
    words, first = name.split(" "), ""
    while len(words) > 1 and m.horizontalAdvance((first + " " + words[0]).strip()) <= room:
        first = (first + " " + words.pop(0)).strip()
    return (first + "\n" if first else "") + m.elidedText(" ".join(words), Qt.TextElideMode.ElideRight, room) + ("" if first else "\n")


class Launcher(Pop):
    """Every program, with a search that has the keyboard at once: type three letters, press Enter."""
    ACROSS = 5

    def __init__(self, d: "Desktop"):
        super().__init__(d, "STUMF popup apps")
        self.group, self.all, self.hits = "", [], []  # type: str, List[Dict[str, Any]], List[Dict[str, Any]]
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search")
        self.q.setAccessibleName("Search the programs")
        self.q.addAction(QIcon(kit.icon("search", kit.DIM)), QLineEdit.ActionPosition.LeadingPosition)
        self.q.textChanged.connect(lambda _t: self.fill())
        self.q.returnPressed.connect(self.first)
        self.side = QButtonGroup(self)
        left = QVBoxLayout()
        left.setSpacing(2)
        for n, (g, t) in enumerate((("", "All"), *((g, g) for g, _k in apps.GROUPS))):
            b = button(t, lambda g=g: self.pick(g), "nav")
            b.setCheckable(True)
            b.setChecked(not n)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.side.addButton(b, n)
            left.addWidget(b)
        left.addStretch(1)
        for t, pic, f in (("Get apps", "get", d.store), ("Settings", "gear", d.settings)):
            left.addWidget(button(t, f, "nav", pic))
        w = QWidget()
        w.setFixedWidth(148)
        w.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        self.g = QGridLayout(body)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(6)
        self.none = label("", "dim")
        self.sc = kit.scroll(body)
        right = column(self.q, self.none, self.sc, gap=12)
        h = row(w, right, gap=16)
        h.setContentsMargins(16, 16, 10, 16)
        h.setStretch(1, 1)
        self.f.setLayout(h)

    def pick(self, g: str) -> None:
        self.group = g
        self.fill()
        self.q.setFocus()

    def up(self) -> None:
        s = self.d.screen_size()
        self.setFixedSize(min(832, s.width() - 16), min(620, s.height() - BAR - 24))
        self.q.clear()
        self.group = ""
        self.side.button(0).setChecked(True)
        self.load()
        super().up()
        self.q.setFocus()

    def load(self) -> None:
        self.all = [a for a in apps.listing() if a["id"] != "stumf-ask-pc"]              # that one has a place of its own, with the desktop's picture for it
        self.fill()

    def fill(self) -> None:
        words = self.q.text().lower().split()
        if words:
            L = [a for a in self.all if all(w in f"{a['name']} {a['about']} {a['words']}".lower() for w in words)]
            L.sort(key=lambda a: (not a["name"].lower().startswith(words[0]), words[0] not in a["name"].lower()))
        else:
            L = [a for a in self.all if self.group in ("", a["group"])]
        extra = [{"id": k, "name": n, "about": about, "icon": "", "words": "", "group": "System", "pic": pic} for k, n, about, pic in (("chat", "Ask this PC", "The AI on this PC answers, without the internet", "chat"),)
                 if self.d.can_chat() and (not words or all(w in f"{n} {about} ai".lower() for w in words)) and self.group in ("", "System")]
        self.hits = extra + L if not words else L + extra
        clear(self.g)
        for n, a in enumerate(self.hits):
            self.g.addWidget(Tile(a, lambda a=a: self.go(a), big(a["pic"]) if a.get("pic") else None), n // self.ACROSS, n % self.ACROSS)
        self.g.setRowStretch(len(self.hits) // self.ACROSS + 1, 1)
        for r in range(len(self.hits) // self.ACROSS + 1):
            self.g.setRowStretch(r, 0)
        self.g.setColumnStretch(self.ACROSS, 1)
        self.none.setText(f"No program here fits \u201c{self.q.text()}\u201d. Look for it under Get apps." if words and not self.hits else "")
        self.none.setVisible(bool(words) and not self.hits)
        self.sc.verticalScrollBar().setValue(0)

    def first(self) -> None:
        if self.hits:
            self.go(self.hits[0])

    def go(self, a: Dict[str, Any]) -> None:
        self.shut()
        self.d.chat() if a["id"] == "chat" else self.d.start(a)


def big(pic: str) -> QIcon:
    px = QPixmap(96, 96)
    px.fill(Qt.GlobalColor.transparent)
    q = QPainter(px)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.setPen(Qt.PenStyle.NoPen)
    q.setBrush(kit.QColor("#14506a"))
    q.drawRoundedRect(4, 4, 88, 88, 22, 22)
    i = kit.icon(pic, "#ffffff", 26)
    q.drawPixmap(QRect(22, 22, 52, 52), i, i.rect())
    q.end()
    return QIcon(px)


class Right(Pop):
    """One small window for the right side of the bar; what is in it depends on what was pressed."""
    WIDE = 372

    def __init__(self, d: "Desktop"):
        super().__init__(d, "STUMF popup right")
        self.v = QVBoxLayout(self.f)
        self.v.setContentsMargins(18, 16, 18, 16)
        self.v.setSpacing(12)
        self.month = (0, 0)
        self.setFixedWidth(self.WIDE)

    def open(self, what: str) -> None:
        self.was = what
        clear(self.v)
        {"share": self.share, "quick": self.quick, "clock": self.calendar, "power": self.power}[what]()
        for w in self.f.findChildren(QWidget):               # Qt counts a new part only once it's shown, and the size is wanted now
            if not w.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide):
                w.show()
        self.size_()
        self.up()

    def size_(self) -> None:
        self.f.layout().activate()
        self.setFixedHeight(self.f.layout().heightForWidth(self.WIDE - 2) + 2 if self.f.layout().hasHeightForWidth() else self.f.layout().totalSizeHint().height())

    # sharing power
    def share(self) -> None:
        d = self.d.shared
        self.g = Gauge(self.WIDE - 40, 12)
        self.a, self.b, self.c = label("", "s"), label("", "dim"), label("", "dim")
        self.on = button("Turn sharing on again", lambda: self.act(power.resume), "go")
        self.hour = button("Pause for an hour", lambda: self.act(lambda: power.pause(1)), "", "pause")
        self.start, self.always = button("Until next start", lambda: self.act(lambda: power.pause("start"))), button("Until I turn it on", lambda: self.act(lambda: power.pause("always")))
        for b in (self.start, self.always):
            b.setStyleSheet("QPushButton { padding: 8px 6px; }")
        self.set = button("Show the code" if not d["paired"] and d["here"] else "What is shared", lambda: self.d.settings("sharing"), "nav", "on")
        for x in (label("Sharing power", "faint"), self.a, self.g, self.b, self.c, self.hour, row(self.start, self.always, gap=8), self.on, line(), self.set):
            self.v.addWidget(x) if isinstance(x, QWidget) else self.v.addLayout(x)
        self.shared(d)

    def shared(self, d: Dict[str, Any]) -> None:
        paused = d["why"] == "paused"
        self.a.setText(power.short(d))
        self.b.setText(power.words(d))
        self.c.setText(f"Who gets it: {d['who'] or 'the owner of its code'}." if d["paired"] else "")
        self.c.setVisible(d["paired"])
        self.g.show_(d["percent"], paused)
        self.g.setVisible(d["paired"])
        self.on.setVisible(paused)
        for b in (self.hour, self.start, self.always):
            b.setVisible(d["paired"] and not paused)

    def act(self, f: Callable[[], str]) -> None:
        def done(t: Any) -> None:
            self.d.look_power()
            if self.was == "share" and self.isVisible() and isinstance(t, str) and t.startswith("It couldn't"):
                self.b.setText(t)
        later(f, done, self)

    # network, sound, brightness, battery
    def quick(self) -> None:
        n = pages.net_now()
        t = label("Connected by cable" if n["kind"] == "cable" else "Connected to Wi-Fi" if n["kind"] else "Not connected", "s")
        i = QLabel()
        i.setPixmap(kit.icon("cable" if n["kind"] == "cable" else "wifi" if n["kind"] else "nowifi", kit.CYAN if n["kind"] else kit.DIM, 24))
        self.v.addLayout(row(i, t, None, button("Wi-Fi", lambda: self.d.settings("wifi")), gap=12))
        if n["kind"] == "wifi":
            later(lambda: next((ln.split(":", 1)[1] for ln in run("nmcli", "-t", "-f", "ACTIVE,SSID", "device", "wifi", "list", "--rescan", "no", timeout=8).stdout.splitlines() if ln.startswith("yes:")), ""),
                  lambda x: t.setText(re.sub(r"\\(.)", r"\1", x)) if isinstance(x, str) and x else None, t)
        self.v.addWidget(line())
        v = pages.Volume()
        self.v.addWidget(v)
        v.look(self.d.bar.sound)
        s = pages.Light()
        if s.look():
            self.v.addWidget(s)
        b = charge()
        if b:
            i = QLabel()
            i.setPixmap(kit.battery(b["percent"], b["plugged"], 24))
            self.v.addLayout(row(i, label("Battery " + b["words"]), gap=12, grow=1))
        self.v.addWidget(line())
        self.v.addLayout(row(button("Sound", lambda: self.d.settings("sound")), button("Screen", lambda: self.d.settings("screen")), button("Settings", self.d.settings), gap=8))

    # the month
    def calendar(self) -> None:
        self.month = time.localtime()[:2]
        self.head = label("", "s")
        self.cal = QGridLayout()
        self.cal.setSpacing(2)
        for x in (label(time.strftime("%-I:%M %p"), "h"), label(time.strftime("%A, %B %-d, %Y"), "dim"), line()):
            self.v.addWidget(x)
        self.v.addLayout(row(self.head, None, tool("back", "The month before", lambda: self.turn(-1)), tool("on", "The month after", lambda: self.turn(1))))
        self.v.addLayout(self.cal)
        self.turn(0)

    def turn(self, by: int) -> None:
        y, m = self.month
        m += by
        self.month = (y + (m - 1) // 12, (m - 1) % 12 + 1)
        y, m = self.month
        self.head.setText(f"{calendar.month_name[m]} {y}")
        clear(self.cal)
        now = time.localtime()[:3]
        for n, t in enumerate(("Su", "Mo", "Tu", "We", "Th", "Fr", "Sa")):
            x = label(t, "faint", False)
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cal.addWidget(x, 0, n)
        weeks = calendar.Calendar(6).monthdayscalendar(y, m)
        for a, w in enumerate([*weeks, *([[0] * 7] * (6 - len(weeks)))], 1):
            for b, day in enumerate(w):
                x = label(str(day) if day else "", wrap=False)
                x.setAlignment(Qt.AlignmentFlag.AlignCenter)
                x.setFixedHeight(32)
                if (y, m, day) == now:
                    x.setStyleSheet(f"background: {kit.CYAN}; color: #02151c; border-radius: 9px; font-weight: 700;")
                self.cal.addWidget(x, a, b)

    # the end of the day
    def power(self) -> None:
        for t, pic, f in ((("Lock", "lock", lambda: do("/usr/lib/stumf-os/session/lock")),) if not live() else ()) + (("Log out", "out", logout), ("Restart", "again", lambda: do("systemctl", "reboot")), ("Shut down", "power", lambda: do("systemctl", "poweroff"))):
            b = button(t, lambda f=f: (self.shut(), f()), "nav", pic)
            b.setMinimumHeight(44)
            self.v.addWidget(b)


# ---- Settings, a window like any other -------------------------------------------------------------------------------------------------------------------
class Settings(QWidget):
    def __init__(self, room: QSize):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("Settings")
        self.setStyleSheet(kit.CSS)
        self.resize(min(980, room.width() - 40), min(680, room.height() - BAR - 60))
        self.made: Dict[str, QWidget] = {}
        self.st = QStackedWidget()
        side = QWidget()
        side.setObjectName("side")
        side.setFixedWidth(208)
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 18, 12, 14)
        v.setSpacing(2)
        self.nav: Dict[str, QPushButton] = {}
        g = QButtonGroup(self)
        for k, pic, cls in pages.PAGES:
            b = button(cls.TITLE, lambda k=k: self.go(k), "nav", pic)
            b.setCheckable(True)
            g.addButton(b)
            v.addWidget(b)
            self.nav[k] = b
        v.addStretch(1)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(side)
        h.addWidget(self.st, 1)

    def go(self, k: str) -> None:
        k = k if k in self.nav else "sharing"
        if k not in self.made:
            cls = next(c for n, _p, c in pages.PAGES if n == k)
            p = cls()
            w = QWidget()
            x = kit.fill(QVBoxLayout(w), label(cls.TITLE, "h"), *([label(cls.SUB, "dim")] if cls.SUB else []), gap=6)
            x.setContentsMargins(30, 24, 16, 0)
            x.addSpacing(10)
            x.addWidget(kit.scroll(p), 1)
            w.page = p
            self.made[k] = w
            self.st.addWidget(w)
        self.nav[k].setChecked(True)
        self.nav[k].setFocus()
        self.st.setCurrentWidget(self.made[k])
        self.made[k].page.shown()


# ---- words from programs ---------------------------------------------------------------------------------------------------------------------------------
class Note(QWidget):
    """What a program says, for a few seconds, under the bar at the right. Press it to put it away."""

    def __init__(self) -> None:
        super().__init__(None, FRAMELESS | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWindowTitle("STUMF popup note")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(kit.CSS)
        f = QFrame()
        f.setObjectName("pop")
        self.a, self.b, self.c = label("", "faint", False), label("", "s"), label("", "dim")
        kit.fill(QVBoxLayout(f), self.a, self.b, self.c, gap=3, margin=16)
        kit.fill(QVBoxLayout(self), f)
        self.setFixedWidth(360)
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.timeout.connect(self.hide)
        self.id = 0

    def say(self, i: int, app: str, title: str, body: str, ms: int, urgent: bool) -> None:
        self.id = i
        self.a.setText(app[:40])
        self.b.setText(title[:120])
        self.c.setText(re.sub(r"<[^>]*>", "", body)[:260])
        self.a.setVisible(bool(app))
        self.c.setVisible(bool(body))
        self.setFixedHeight(self.layout().heightForWidth(360))
        self.show()
        self.t.start(ms if ms > 0 else 15000 if urgent else 6000)

    def mousePressEvent(self, _e: Any) -> None:
        self.hide()


def notes(note: Note) -> Any:
    """The desktop's end of the way every Linux program says something. None when another one has it, or without a session bus."""
    try:
        from PySide6.QtCore import ClassInfo, QObject, Slot
        from PySide6.QtDBus import QDBusConnection
    except ImportError:
        return None

    @ClassInfo({"D-Bus Interface": "org.freedesktop.Notifications"})
    class Notes(QObject):
        last = 0

        @Slot("QString", "uint", "QString", "QString", "QString", "QStringList", "QVariantMap", "int", result="uint")
        def Notify(self, app: str, instead: int, _icon: str, title: str, body: str, _acts: Any, hints: Any, ms: int) -> int:
            self.last = instead or self.last + 1
            note.say(self.last, str(app), str(title), str(body), ms, isinstance(hints, dict) and str(hints.get("urgency")) == "2")
            return self.last

        @Slot("uint")
        def CloseNotification(self, i: int) -> None:
            if i == note.id:
                note.hide()

        @Slot(result="QStringList")
        def GetCapabilities(self) -> List[str]:
            return ["body"]

    n, bus = Notes(), QDBusConnection.sessionBus()
    ok = bus.registerService("org.freedesktop.Notifications") and bus.registerObject("/org/freedesktop/Notifications", n, QDBusConnection.RegisterOption.ExportAllSlots)
    return n if ok else None


# ---- all of it -------------------------------------------------------------------------------------------------------------------------------------------
class Desktop:
    def __init__(self, talk: bool = True) -> None:
        self.front, self.shared, self.known = 0, power.now(), {}  # type: int, Dict[str, Any], Dict[str, QIcon]
        self.walls: List[Wall] = []
        self.first: Any = None
        self.set: Optional[Settings] = None
        self.shop: Any = None
        self.talkw: Any = None
        self.win: Any = None
        self.bar = Bar(self)
        self.apps, self.right, self.note = Launcher(self), Right(self), Note()
        pages.Background.changed = staticmethod(lambda: [w.fresh() for w in self.walls])
        self.t1 = kit.every(5000, self.signs, self.bar)
        self.t2 = kit.every(5000, self.look_power, self.bar)
        self.bar.power(self.shared)
        self.bar.windows([])
        self.bar.signs()
        if talk:
            self.said = notes(self.note)
            self.listen()
            self.watch()
            later(pages.level, self.bar.sound, self.bar)
            app = QGuiApplication.instance()
            app.screenAdded.connect(lambda _s: QTimer.singleShot(300, self.dress))          # type: ignore[union-attr]
            app.screenRemoved.connect(lambda _s: QTimer.singleShot(300, self.dress))        # type: ignore[union-attr]

    def main_screen(self) -> Any:
        """The display in the corner: that's where the window manager puts the bar (rc.xml)."""
        return QGuiApplication.screenAt(QPoint(0, 0)) or QGuiApplication.primaryScreen()

    def screen_size(self) -> QSize:
        return self.main_screen().size()

    def dress(self) -> None:
        """A picture on every display, and the bar on the first."""
        L = QGuiApplication.screens()
        if len(L) == 1 and L[0].geometry().topLeft() != QPoint(0, 0):      # the display beside it was unplugged, and this one still stands where it stood
            do("wlr-randr", "--output", L[0].name(), "--pos", "0,0")
        for w in [w for w in self.walls if w.on not in L]:
            self.walls.remove(w)
            w.close()
            w.deleteLater()
        self.bar.hide()                                       # shown again after a new picture: the window manager would leave it behind that one
        for s in [s for s in L if s not in [w.on for w in self.walls]]:
            w = Wall(self)
            w.on = s
            w.setScreen(s)
            w.setGeometry(s.geometry())
            w.showFullScreen()
            self.walls.append(w)
        self.bar.setFixedSize(self.screen_size().width(), TALL)
        self.bar.move(0, 0)
        self.bar.show()
        self.bar.power(self.shared)
        s = self.main_screen()
        if s is not self.first:
            self.first = s
            s.geometryChanged.connect(self.wide)

    def wide(self, _r: Any = None) -> None:
        """The display changed its size. The bar is opened anew a moment later, when its new sharpness is known too: only stretched, it came out too wide."""
        self.shut()
        self.bar.setFixedSize(self.screen_size().width(), TALL)
        QTimer.singleShot(400, self.dress)

    # ---- the windows of programs
    def watch(self) -> None:
        from . import windows
        try:
            self.win = windows.Windows()
        except (OSError, ConnectionError) as e:
            print(f"The open windows can't be listed: {e}", file=sys.stderr)
            QTimer.singleShot(5000, self.watch)
            return
        self.eye = QSocketNotifier(self.win.fileno(), QSocketNotifier.Type.Read)
        self.eye.activated.connect(self.seen)
        self.seen(first=True)

    def seen(self, *_a: Any, first: bool = False) -> None:
        try:
            if not self.win.pump() and not first:
                return
        except (OSError, ConnectionError):
            self.eye.setEnabled(False)
            self.win.close()
            QTimer.singleShot(3000, self.watch)
            return
        L = self.win.list
        now = next((w["id"] for w in L if w["front"]), 0)
        # pressing the bar takes the keyboard away from the program: it's still the one in front
        self.front = now or (self.front if not any(w.isActiveWindow() for w in self.walls) and any(w["id"] == self.front and not w["small"] for w in L) else 0)
        self.bar.windows(L)

    def task(self, i: int) -> None:
        self.window(i, "small" if i == self.front else "front")

    def window(self, i: int, what: str) -> None:
        self.shut()
        try:
            if self.win:
                self.win.do(i, what)
        except OSError:
            pass

    def icon_of(self, app: str) -> QIcon:
        if app not in self.known:
            k = app.lower()
            a = next((a for a in apps.listing(hidden=True) if k and k in (a["id"].lower(), a["wm"].lower(), a["id"].lower().split(".")[-1])), None)
            self.known[app] = kit.app_icon(a["icon"], a["name"]) if a else kit.app_icon(app, app)
        return self.known[app]

    # ---- what the bar shows
    def signs(self) -> None:
        self.bar.signs()

    def look_power(self) -> None:
        def got(d: Any) -> None:
            if isinstance(d, dict):
                self.shared = d
                self.bar.power(d)
                if self.right.isVisible() and self.right.was == "share":
                    self.right.shared(d)
                    self.right.size_()
        later(power.now, got, self.bar)

    # ---- opening things
    def shut(self) -> None:
        self.apps.shut()
        self.right.shut()

    def toggle(self, what: str) -> None:
        w = self.apps if what == "apps" else self.right
        other = self.right if what == "apps" else self.apps
        again = (w.isVisible() or time.monotonic() - w.gone < .35) and (what == "apps" or self.right.was == what)      # the press itself has closed it a moment ago
        other.shut()
        if again:
            return w.shut()
        w.up() if what == "apps" else self.right.open(what)

    def start(self, a: Dict[str, Any]) -> None:
        later(lambda: apps.start(a), lambda x: self.note.say(0, "", f"{a['name']} couldn't be opened.", str(x)[:200], 0, False) if isinstance(x, Exception) else None, self.bar)

    def open(self, what: str, *files: str) -> None:
        self.shut()
        a = apps.find({"files": "pcmanfm-qt", "terminal": "foot"}.get(what, what))
        later(lambda: apps.start(a, list(files)), lambda _x: None, self.bar) if a else self.note.say(0, "", f"There's no {what} on this PC.", "Look for one under Get apps.", 0, False)

    def settings(self, page: str = "sharing") -> None:
        self.shut()
        if self.set is None or not self.set.isVisible():
            self.set = Settings(self.screen_size())
            self.set.go(page)
            named(self.set, "stumf-settings")
        else:
            self.set.go(page)
            self.forward("stumf-settings", self.set)

    def store(self) -> None:
        self.shut()
        if self.shop is None or not self.shop.isVisible():
            busy = self.shop is not None and any(not x.bar.isHidden() for x in self.shop.findChildren(_store().Item))
            if not busy:                                          # an app that is being installed goes on while its window is closed
                self.shop = _store().Store(over=self.apps.load)
                self.shop.resize(min(860, self.screen_size().width() - 40), min(680, self.screen_size().height() - BAR - 60))
            named(self.shop, "stumf-store")
            self.shop.q.setFocus()
        else:
            self.forward("stumf-store", self.shop)

    def forward(self, app: str, w: QWidget) -> None:
        i = next((x["id"] for x in (self.win.list if self.win else []) if x["app"] == app), 0)
        self.window(i, "front") if i else (w.raise_(), w.activateWindow())

    def can_chat(self) -> bool:
        return (Path(__file__).parent / "chat.py").is_file()

    def chat(self) -> None:
        """Ask this PC (chat.py), in a program of its own: a big answer never holds up the desktop."""
        self.shut()
        if not self.can_chat():
            return self.note.say(0, "", "This PC has no AI of its own yet.", "It comes with a later version.", 0, False)
        a = apps.find("stumf-ask-pc")
        if a and a["id"] == "stumf-ask-pc":
            return self.start(a)
        p = QProcess()
        p.setProgram(sys.executable)
        p.setArguments(["-P", "-m", "stumfos.chat"])
        p.startDetached()

    # ---- keys and other programs (desk.py)
    def listen(self) -> None:
        self.sock = QLocalServer(self.bar)
        self.sock.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(str(desk.path()))
        self.sock.listen(str(desk.path()))
        self.sock.newConnection.connect(self.wish)

    def wish(self) -> None:
        c = self.sock.nextPendingConnection()

        def read() -> None:
            if not c.canReadLine():
                return
            try:
                d = json.loads(bytes(c.readLine()).decode())
                r = self.asked(d if isinstance(d, dict) else {})
            except Exception as e:
                r = {"error": f"{type(e).__name__}: {e}"}
            c.write((json.dumps(r) + "\n").encode())
            c.flush()
            c.disconnectFromServer()
        c.readyRead.connect(read)
        c.disconnected.connect(c.deleteLater)
        if c.bytesAvailable():
            read()

    def asked(self, d: Dict[str, Any]) -> Dict[str, Any]:
        k, p = str(d.get("do") or "home"), str(d.get("page") or "")
        if k == "home":
            self.toggle("apps")
        elif k in ("ask", "talk"):
            self.chat()
        elif k == "page" and p == "files":
            at = str(d.get("path") or "")
            self.open("files", *([at] if at and os.path.exists(at) else []))
        elif k == "page":
            self.settings({"ossettings": "wifi", "taskman": "running", "devices": "sharing"}.get(p, p))
        else:
            return {"error": "This desktop doesn't do that."}
        return {"ok": True}


def _store() -> Any:
    from . import store
    return store


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("stumf-desktop")
    app.setQuitOnLastWindowClosed(False)
    kit.fonts()
    QIcon.setThemeName("Adwaita")
    QIcon.setFallbackThemeName("hicolor")
    app.setFont(QFont("Inter"))
    d = Desktop()
    d.dress()
    if live() and d.shared["here"] and not d.shared["paired"]:        # a stick forgets its pairing with every start, so the code is the first thing its owner needs
        QTimer.singleShot(1200, lambda: d.settings("sharing"))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
