"""What the first start and the plain desktop are drawn with: the colors, small line icons and the wallpaper, all painted by code, and a few parts Qt
doesn't have. Made for a PC with two cores and no graphics chip: nothing blurs, nothing moves by itself, and a picture is painted once."""
from __future__ import annotations

import math
import os
import random
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

if os.path.isdir("/usr/lib/stumf-os/qt"):
    sys.path.append("/usr/lib/stumf-os/qt")
os.environ.setdefault("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

SHARE = os.environ.get("STUMFOS_SHARE", "/usr/share/stumf-os")
INK, DIM, FAINT, CYAN, GREEN, AMBER, RED, NIGHT = "#e9f5fa", "#a9c4cf", "#7f9ba7", "#4fdcf7", "#6ff0b0", "#ffc76b", "#ff9c92", "#050d14"
CSS = """* { font-family: "Inter", "Noto Sans"; font-size: 15px; color: #e9f5fa; outline: 0; }
QLabel { background: transparent; } QLabel#h { font-size: 26px; font-weight: 700; } QLabel#s { font-size: 17px; font-weight: 600; } QLabel#dim { color: #a9c4cf; } QLabel#faint { color: #8ba6b2; font-size: 13px; }
QLabel#good { color: #6ff0b0; } QLabel#red { color: #ff9c92; } QLabel#amber { color: #ffc76b; }
QWidget#window { background: #07131c; } QWidget#side { background: #050d14; } QFrame#pop { background: #0a1a25; border: 1px solid #1f4454; border-radius: 16px; }
QFrame#card { background: #0c1f2b; border: 1px solid #17394a; border-radius: 14px; } QFrame#line { background: #17394a; max-height: 1px; min-height: 1px; border: 0; }
QPushButton { background: #12303f; border: 1px solid #28586c; border-radius: 10px; padding: 8px 16px; min-height: 22px; } QPushButton:hover { background: #194153; } QPushButton:focus { border-color: #4fdcf7; }
QPushButton:pressed { background: #0e2834; } QPushButton:disabled { color: #66828e; border-color: #17394a; background: #0b1c27; }
QPushButton#go { background: #25bfe0; color: #02151c; font-weight: 700; border: 1px solid #25bfe0; } QPushButton#go:hover { background: #5ad9f3; } QPushButton#go:focus { border-color: #ffffff; } QPushButton#go:disabled { background: #123a48; color: #7f9ba7; border-color: #123a48; }
QPushButton#red { background: #3b1a1c; border-color: #7d3a37; color: #ffb9b1; } QPushButton#red:hover { background: #55262a; }
QPushButton#nav { background: transparent; border: 1px solid transparent; text-align: left; padding: 9px 12px; color: #c3dae3; } QPushButton#nav:hover { background: #0f2632; } QPushButton#nav:checked { background: #14384a; color: #ffffff; font-weight: 600; } QPushButton#nav:focus { border-color: #2f6d84; }
QPushButton#row { background: transparent; border: 1px solid transparent; text-align: left; padding: 10px 12px; } QPushButton#row:hover, QPushButton#row:focus { background: #14303f; border-color: #28586c; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 5px 8px; } QToolButton:hover { background: #14303f; } QToolButton:focus { border-color: #2f6d84; } QToolButton:checked { background: #17405a; }
QLineEdit { background: #041019; border: 1px solid #28586c; border-radius: 10px; padding: 9px 13px; selection-background-color: #1d6f86; } QLineEdit:focus { border-color: #4fdcf7; } QLineEdit:disabled { color: #66828e; }
QComboBox { background: #0f2a38; border: 1px solid #28586c; border-radius: 10px; padding: 7px 12px; min-height: 22px; } QComboBox:focus { border-color: #4fdcf7; } QComboBox::drop-down { border: 0; width: 30px; } QComboBox::down-arrow { image: url(@/down.svg); width: 18px; height: 18px; }
QCheckBox { spacing: 10px; background: transparent; } QCheckBox::indicator { width: 20px; height: 20px; border-radius: 6px; border: 1px solid #3a7f96; background: #041019; } QCheckBox::indicator:checked { background: #25bfe0; border-color: #25bfe0; image: url(@/tick.svg); } QCheckBox:focus { color: #4fdcf7; }
QComboBox QAbstractItemView { background: #0a1a25; border: 1px solid #28586c; selection-background-color: #1b4a5e; padding: 4px; } QListWidget { background: #041019; border: 1px solid #17394a; border-radius: 12px; padding: 6px; } QListWidget::item { padding: 8px 10px; border-radius: 8px; } QListWidget::item:selected { background: #1b4a5e; } QListWidget::item:hover:!selected { background: #0f2632; }
QProgressBar { background: #0b1c27; border: 0; border-radius: 4px; max-height: 8px; min-height: 8px; } QProgressBar::chunk { background: #25bfe0; border-radius: 4px; }
QSlider { min-height: 26px; } QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: #17394a; } QSlider::sub-page:horizontal { background: #25bfe0; border-radius: 3px; } QSlider::handle:horizontal { width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; background: #e9f5fa; } QSlider::handle:horizontal:focus { background: #4fdcf7; }
QSlider::sub-page:horizontal:disabled { background: #28586c; } QSlider::handle:horizontal:disabled { background: #66828e; }
QScrollArea { border: 0; background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; } QScrollBar:vertical { width: 10px; background: transparent; margin: 2px; } QScrollBar::handle:vertical { background: #28586c; border-radius: 3px; min-height: 40px; } QScrollBar::add-line, QScrollBar::sub-line { height: 0; } QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: #0a1a25; color: #e9f5fa; border: 1px solid #28586c; padding: 5px 8px; font-size: 13px; } QMenu { background: #0a1a25; border: 1px solid #28586c; border-radius: 10px; padding: 6px; } QMenu::item { padding: 8px 22px 8px 14px; border-radius: 7px; } QMenu::item:selected { background: #1b4a5e; } QMenu::separator { height: 1px; background: #17394a; margin: 6px 8px; }""".replace("@", SHARE)


def fonts() -> None:
    for f in sorted(Path(os.environ.get("STUMF_LOGIN_ART", "/usr/share/stumf-os/login")).glob("*.woff2")):
        QFontDatabase.addApplicationFont(str(f))


# ---- work beside the screen ------------------------------------------------------------------------------------------------------------------------------
class _Bell(QObject):
    done = Signal(object, object)


_bell: Optional[_Bell] = None


def later(work: Callable[[], Any], then: Callable[[Any], Any], on: Optional[QObject] = None) -> None:
    """`work` runs beside the screen, `then` gets its answer on the screen. An error arrives as the exception itself. `on`: a part that may be gone by then."""
    global _bell
    if _bell is None:
        _bell = _Bell()
        _bell.done.connect(lambda f, x: f(x))

    def safe(x: Any) -> None:
        if on is not None:
            try:
                on.objectName()                   # its window was closed on the way
            except RuntimeError:
                return
        then(x)

    def go() -> None:
        try:
            x = work()
        except Exception as e:
            x = e
        try:
            _bell.done.emit(safe, x)             # type: ignore[union-attr]
        except RuntimeError:
            pass                                 # the program is ending
    threading.Thread(target=go, daemon=True).start()


# ---- icons: lines on a square of 24 ----------------------------------------------------------------------------------------------------------------------
def _path(name: str) -> List[QPainterPath]:
    p, more = QPainterPath(), QPainterPath()          # `more` is filled
    m, line = p.moveTo, p.lineTo
    if name == "apps":
        for x in (5, 14):
            for y in (5, 14):
                more.addRoundedRect(x - 1, y - 1, 7, 7, 2, 2)
    elif name in ("wifi", "wifi2", "wifi1", "nowifi"):
        for n, r in enumerate((4, 8, 12)):
            if n < {"wifi": 3, "wifi2": 2, "wifi1": 1, "nowifi": 3}[name]:
                p.arcMoveTo(12 - r, 18.5 - r, 2 * r, 2 * r, 45)
                p.arcTo(12 - r, 18.5 - r, 2 * r, 2 * r, 45, 90)
        more.addEllipse(QPointF(12, 18), 1.5, 1.5)
        if name == "nowifi":
            m(4, 4), line(20, 21)
    elif name == "cable":
        p.addRoundedRect(4, 4, 16, 11, 2, 2), m(12, 15), line(12, 20), m(7, 20), line(17, 20), m(8.5, 8), line(8.5, 11), m(12, 8), line(12, 11), m(15.5, 8), line(15.5, 11)
    elif name in ("sound", "mute"):
        m(4, 9.5), line(7.5, 9.5), line(12, 5.5), line(12, 18.5), line(7.5, 14.5), line(4, 14.5), p.closeSubpath()
        if name == "sound":
            p.arcMoveTo(10, 8, 8, 8, -50), p.arcTo(10, 8, 8, 8, -50, 100), p.arcMoveTo(7, 5, 14, 14, -50), p.arcTo(7, 5, 14, 14, -50, 100)
        else:
            m(16, 9.5), line(21, 14.5), m(21, 9.5), line(16, 14.5)
    elif name == "bolt":
        m(13.2, 3), line(5.5, 13.5), line(11, 13.5), line(10, 21), line(18.5, 10), line(12.6, 10), p.closeSubpath()
    elif name == "power":
        p.arcMoveTo(4.5, 5, 15, 15, 125), p.arcTo(4.5, 5, 15, 15, 125, 290), m(12, 3), line(12, 11.5)
    elif name == "search":
        p.addEllipse(QPointF(10.5, 10.5), 6, 6), m(15, 15), line(20, 20)
    elif name == "folder":
        m(3.5, 7), line(3.5, 18.5), line(20.5, 18.5), line(20.5, 8), line(11.5, 8), line(9.5, 5.5), line(3.5, 5.5), p.closeSubpath()
    elif name == "globe":
        p.addEllipse(QPointF(12, 12), 8.5, 8.5), p.addEllipse(QPointF(12, 12), 3.8, 8.5), m(3.5, 12), line(20.5, 12)
    elif name == "gear":
        p.addEllipse(QPointF(12, 12), 3.2, 3.2), p.addEllipse(QPointF(12, 12), 6.6, 6.6)
        for k in range(8):
            a = k * math.pi / 4
            m(12 + 6.8 * math.cos(a), 12 + 6.8 * math.sin(a)), line(12 + 9.2 * math.cos(a), 12 + 9.2 * math.sin(a))
    elif name == "get":
        m(12, 4), line(12, 14.5), m(7.5, 10.5), line(12, 15), line(16.5, 10.5), m(4.5, 16), line(4.5, 19.5), line(19.5, 19.5), line(19.5, 16)
    elif name == "screen":
        p.addRoundedRect(3.5, 5, 17, 11.5, 2, 2), m(9, 20), line(15, 20), m(12, 16.5), line(12, 20)
    elif name == "clock":
        p.addEllipse(QPointF(12, 12), 8.5, 8.5), m(12, 7), line(12, 12), line(15.5, 14)
    elif name == "again":
        p.arcMoveTo(4, 4, 16, 16, 40), p.arcTo(4, 4, 16, 16, 40, -290), m(18.4, 3.2), line(18.4, 7.4), line(14, 7.4)
    elif name == "picture":
        p.addRoundedRect(3.5, 5, 17, 14, 2, 2), m(4, 17), line(9.5, 11.5), line(13.5, 15.5), line(16, 13), line(20, 17), p.addEllipse(QPointF(15.5, 9), 1.4, 1.4)
    elif name == "chip":
        p.addRoundedRect(6.5, 6.5, 11, 11, 2, 2)
        for x in (9.5, 14.5):
            m(x, 3.5), line(x, 6.5), m(x, 17.5), line(x, 20.5), m(3.5, x), line(6.5, x), m(17.5, x), line(20.5, x)
    elif name == "chat":
        p.addRoundedRect(3.5, 5, 17, 11.5, 3, 3), m(8, 16.5), line(8, 20), line(12, 16.5)
    elif name == "list":
        for y in (7, 12, 17):
            m(9, y), line(20, y), more.addEllipse(QPointF(5, y), 1.3, 1.3)
    elif name == "terminal":
        p.addRoundedRect(3.5, 5, 17, 14, 2, 2), m(7, 9.5), line(10, 12), line(7, 14.5), m(12, 15), line(16, 15)
    elif name == "lock":
        p.addRoundedRect(5.5, 10.5, 13, 9, 2, 2), m(8.5, 10.5), line(8.5, 8), p.arcTo(8.5, 4.5, 7, 7, 180, -180), line(15.5, 10.5)
    elif name == "out":
        m(10, 4.5), line(5, 4.5), line(5, 19.5), line(10, 19.5), m(10, 12), line(20, 12), m(16, 8), line(20, 12), line(16, 16)
    elif name == "sun":
        p.addEllipse(QPointF(12, 12), 4, 4)
        for k in range(8):
            a = k * math.pi / 4
            m(12 + 6.6 * math.cos(a), 12 + 6.6 * math.sin(a)), line(12 + 9 * math.cos(a), 12 + 9 * math.sin(a))
    elif name == "window":
        p.addRoundedRect(3.5, 4.5, 17, 15, 2.5, 2.5), m(3.5, 9), line(20.5, 9)
    elif name == "person":
        p.addEllipse(QPointF(12, 8.5), 3.8, 3.8), p.arcMoveTo(4.5, 14, 15, 13, 20), p.arcTo(4.5, 14, 15, 13, 20, 140)
    elif name == "people":
        p.addEllipse(QPointF(9, 9), 3.2, 3.2), p.arcMoveTo(3, 14, 12, 11, 15), p.arcTo(3, 14, 12, 11, 15, 150), p.addEllipse(QPointF(16.5, 9.5), 2.5, 2.5), p.arcMoveTo(12, 14, 9.5, 10, 20), p.arcTo(12, 14, 9.5, 10, 20, 90)
    elif name == "back":
        m(14.5, 6), line(8.5, 12), line(14.5, 18)
    elif name == "up":
        m(6, 14.5), line(12, 8.5), line(18, 14.5)
    elif name == "on":
        m(9.5, 6), line(15.5, 12), line(9.5, 18)
    elif name == "ok":
        m(5.5, 12.5), line(10, 17), line(18.5, 7.5)
    elif name == "pause":
        more.addRoundedRect(7, 6, 3.4, 12, 1, 1), more.addRoundedRect(13.6, 6, 3.4, 12, 1, 1)
    elif name == "mic":
        p.addRoundedRect(9, 3.5, 6, 10.5, 3, 3), p.arcMoveTo(6, 5.5, 12, 12, 180), p.arcTo(6, 5.5, 12, 12, 180, 180), m(12, 17.5), line(12, 20.5)
    return [p, more]


def icon(name: str, color: str = INK, side: int = 20, ratio: float = 2.0) -> QPixmap:
    px = QPixmap(round(side * ratio), round(side * ratio))
    px.fill(Qt.GlobalColor.transparent)
    px.setDevicePixelRatio(ratio)
    q = QPainter(px)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.scale(side / 24, side / 24)
    p, more = _path(name)
    q.strokePath(p, QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    q.fillPath(more, QColor(color))
    q.end()
    return px


def battery(percent: int, plugged: bool, side: int = 22, ratio: float = 2.0) -> QPixmap:
    px = QPixmap(round(side * ratio), round(side * ratio))
    px.fill(Qt.GlobalColor.transparent)
    px.setDevicePixelRatio(ratio)
    q = QPainter(px)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.scale(side / 24, side / 24)
    c = QColor(GREEN if plugged else RED if percent <= 15 else INK)
    q.setPen(QPen(QColor(INK), 1.5))
    q.drawRoundedRect(QRectF(2, 7, 18, 10), 2.6, 2.6)
    q.setPen(Qt.PenStyle.NoPen)
    q.setBrush(c)
    q.drawRoundedRect(QRectF(4, 9, max(1.5, 14 * percent / 100), 6), 1.2, 1.2)
    q.setBrush(QColor(INK))
    q.drawRoundedRect(QRectF(21, 10, 1.8, 4), .8, .8)
    q.end()
    return px


_app_icons: Dict[str, QIcon] = {}


def app_icon(name: str, said: str = "") -> QIcon:
    """The program's own icon, or its first letter on a quiet tile. `name` is a theme's name or a file."""
    k = name + "|" + said[:1]
    if k in _app_icons:
        return _app_icons[k]
    i = QIcon(name) if name.startswith("/") and os.path.isfile(name) else QIcon.fromTheme(name) if name else QIcon()
    if i.isNull() or i.pixmap(48, 48).isNull():
        px = QPixmap(96, 96)
        px.fill(Qt.GlobalColor.transparent)
        q = QPainter(px)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor.fromHsv(sum(map(ord, said or "?")) * 47 % 360, 110, 120))
        q.drawRoundedRect(4, 4, 88, 88, 22, 22)
        q.setPen(QColor("#ffffff"))
        f = q.font()
        f.setFamily("Inter")
        f.setPixelSize(46)
        f.setBold(True)
        q.setFont(f)
        q.drawText(QRect(4, 4, 88, 88), Qt.AlignmentFlag.AlignCenter, (said or "?")[:1].upper())
        q.end()
        i = QIcon(px)
    _app_icons[k] = i
    return i


# ---- the wallpaper ---------------------------------------------------------------------------------------------------------------------------------------
SCENES: Dict[str, Dict[str, Any]] = {
    "night": {"name": "Night lake", "sky": ("#030a14", "#0a2438", "#1d5a72"), "sun": ("#bdf3ff", .74, .60, .030), "hills": ("#123f54", "#0c2c3e", "#071c2a"), "water": ("#0f3a4e", "#04101a"), "stars": 90},
    "dawn": {"name": "Dawn", "sky": ("#1b2347", "#6b4a78", "#f0a07c"), "sun": ("#ffe9c9", .28, .66, .045), "hills": ("#7a4f72", "#503a61", "#2f2a4a"), "water": ("#c77f79", "#2a2543"), "stars": 14},
    "forest": {"name": "Forest", "sky": ("#0b2a2b", "#2f6a5d", "#b9d8a6"), "sun": ("#fbffe2", .66, .52, .040), "hills": ("#3f7c68", "#23594f", "#103a37"), "water": ("#4f8d78", "#0b2b2a"), "stars": 0},
    "stone": {"name": "Plain", "sky": ("#0a161f", "#10212c", "#172d3a"), "sun": None, "hills": (), "water": None, "stars": 0},
}


def scene(which: str, w: int, h: int) -> QImage:
    """A lake between hills, painted from a handful of colors. The same numbers every time, so it's the same picture at every start."""
    c = SCENES.get(which) or SCENES["night"]
    im = QImage(max(1, w), max(1, h), QImage.Format.Format_RGB32)
    q = QPainter(im)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    shore = h * .72 if c["water"] else h
    g = QLinearGradient(0, 0, 0, shore)
    for at, x in zip((0, .55, 1), c["sky"]):
        g.setColorAt(at, QColor(x))
    q.fillRect(0, 0, w, h, g)
    r = random.Random(7)
    q.setPen(Qt.PenStyle.NoPen)
    for _ in range(c["stars"]):
        x, y, s = r.random() * w, r.random() ** 1.5 * h * .5, r.choice((.7, .9, 1.4)) * h / 1080
        q.setBrush(QColor(235, 248, 255, r.randint(50, 190)))
        q.drawEllipse(QPointF(x, y), s, s)
    if c["sun"]:
        col, sx, sy, size = QColor(c["sun"][0]), c["sun"][1] * w, c["sun"][2] * shore, c["sun"][3] * h
        glow = QRadialGradient(sx, sy, h * .55)
        for at, a in ((0, 120), (.12, 70), (.4, 22), (1, 0)):
            glow.setColorAt(at, QColor(col.red(), col.green(), col.blue(), a))
        q.fillRect(0, 0, w, h, glow)
        q.setBrush(col)
        q.drawEllipse(QPointF(sx, sy), size, size)

    def hills(n: int, up: bool) -> QPainterPath:
        s, base, tall = random.Random(31 + n * 17), shore, h * (.30 - .085 * n)
        waves = [(s.uniform(.6, 1.2) * (1.0 + k * 1.35), s.random() * 6.28, 1 / (1 + k * 1.15)) for k in range(6)]
        p = QPainterPath(QPointF(0, base))
        for i in range(0, 129):
            t = i / 128
            y = sum(a * math.sin(f * 6.28 * t + o) for f, o, a in waves) / 2.3
            y = tall * (.50 + .40 * y) + h * .010 * math.sin(t * 90 + n) * (n + 1) / 3
            p.lineTo(t * w, base - y if up else base + y * .55)
        p.lineTo(w, base)
        p.closeSubpath()
        return p
    if c["water"]:
        g = QLinearGradient(0, shore, 0, h)
        g.setColorAt(0, QColor(c["water"][0]))
        g.setColorAt(1, QColor(c["water"][1]))
        q.fillRect(QRectF(0, shore, w, h - shore), g)
    for n, x in enumerate(c["hills"]):
        q.fillPath(hills(n, True), QColor(x))
    if c["water"]:
        for n, x in enumerate(c["hills"]):
            k = QColor(x)
            k.setAlpha(70)
            q.fillPath(hills(n, False), k)
        if c["sun"]:
            for i in range(26):                              # the light on the water
                y = shore + (h - shore) * (i + .5) / 26
                half = h * (.012 + .045 * i / 26) * r.uniform(.5, 1.3)
                q.setBrush(QColor(col.red(), col.green(), col.blue(), int(70 * (1 - i / 30))))
                q.drawRoundedRect(QRectF(sx - half + r.uniform(-1, 1) * h * .008, y, half * 2, max(1.2, h * .0022)), 1, 1)
        q.fillRect(QRectF(0, shore - 1, w, 1.4), QColor(255, 255, 255, 28))
    # a breath of noise: a slow change of dark colors shows its steps on many screens
    dots = QImage(96, 96, QImage.Format.Format_ARGB32_Premultiplied)
    for y in range(96):
        for x in range(96):
            v = r.randint(0, 5)
            dots.setPixel(x, y, (v << 24) | (v << 16 | v << 8 | v if r.random() < .5 else 0))
    q.fillRect(0, 0, w, h, _brush(dots))
    q.end()
    return im


def _brush(im: QImage) -> Any:
    from PySide6.QtGui import QBrush
    return QBrush(im)


# ---- parts -----------------------------------------------------------------------------------------------------------------------------------------------
def label(t: str = "", name: str = "", wrap: bool = True) -> QLabel:
    x = QLabel(t)
    x.setTextFormat(Qt.TextFormat.PlainText)
    x.setWordWrap(wrap)
    x.setObjectName(name)
    return x


def button(t: str, f: Callable[[], Any], name: str = "", pic: str = "", tells: str = "") -> QPushButton:
    b = QPushButton(t.replace("&", "&&"))
    b.setObjectName(name)
    b.setAccessibleName(tells or t)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if pic:
        b.setIcon(QIcon(icon(pic, "#02151c" if name == "go" else INK)))
        b.setIconSize(QSize(18, 18))
    b.clicked.connect(lambda _=False: f())
    return b


def tool(pic: str, tells: str, f: Callable[[], Any], side: int = 20) -> QToolButton:
    b = QToolButton()
    b.setIcon(QIcon(icon(pic)))
    b.setIconSize(QSize(side, side))
    b.setToolTip(tells)
    b.setAccessibleName(tells)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda _=False: f())
    return b


def line() -> QFrame:
    f = QFrame()
    f.setObjectName("line")
    return f


def card(*parts: Any, gap: int = 12, margin: int = 18) -> QFrame:
    c = QFrame()
    c.setObjectName("card")
    fill(QVBoxLayout(c), *parts, gap=gap, margin=margin)
    return c


def fill(v: Any, *parts: Any, gap: int = 12, margin: int = 0) -> Any:
    """Parts one after the other into a layout. None is room that gives way."""
    v.setContentsMargins(margin, margin, margin, margin)
    v.setSpacing(gap)
    for x in parts:
        if x is None:
            v.addStretch(1)
        elif isinstance(x, QWidget):
            v.addWidget(x)
        else:
            v.addLayout(x)
    return v


def row(*parts: Any, gap: int = 12, grow: int = -1) -> QHBoxLayout:
    """`grow`: the part that takes all the room the others leave."""
    h = fill(QHBoxLayout(), *parts, gap=gap)
    if grow >= 0:
        h.setStretch(grow, 1)
    return h


def column(*parts: Any, gap: int = 4) -> QVBoxLayout:
    return fill(QVBoxLayout(), *parts, gap=gap)


def wide(w: QWidget) -> QWidget:
    w.setSizePolicy(QSizePolicy.Policy.Expanding, w.sizePolicy().verticalPolicy())
    return w


def scroll(w: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setWidget(w)
    return s


def clear(v: Any) -> None:
    while v.count():
        x = v.takeAt(0)
        if x.widget():
            x.widget().hide()
            x.widget().deleteLater()
        elif x.layout():
            clear(x.layout())


class Switch(QAbstractButton):
    """On or off."""

    def __init__(self, tells: str, on: bool = False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(tells)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _e: Any) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor("#ffffff" if self.hasFocus() else "#28586c"), 1))
        q.setBrush(QColor("#25bfe0" if self.isChecked() else "#0b1c27"))
        q.drawRoundedRect(QRectF(.5, .5, 45, 25), 12.5, 12.5)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor("#02151c" if self.isChecked() else "#a9c4cf"))
        q.drawEllipse(QPointF(33 if self.isChecked() else 13, 13), 8.5, 8.5)


class Gauge(QWidget):
    """How much of the PC is shared: a bar of ten blocks. It's on the page in Settings."""

    def __init__(self, w: int = 60, h: int = 8):
        super().__init__()
        self.n, self.off = 0, False
        self.setFixedSize(w, h)

    def show_(self, percent: int, off: bool) -> None:
        if (percent, off) != (self.n, self.off):
            self.n, self.off = percent, off
            self.update()

    def paintEvent(self, _e: Any) -> None:
        q = QPainter(self)
        q.setPen(Qt.PenStyle.NoPen)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        b = self.width() / 10
        for i in range(10):
            q.setBrush(QColor("#25506a" if i * 10 >= self.n or self.off else AMBER))
            q.drawRoundedRect(QRectF(i * b, 0, b - 2, self.height()), 1.5, 1.5)


def every(ms: int, f: Callable[[], Any], on: QObject) -> QTimer:
    t = QTimer(on)
    t.timeout.connect(f)
    t.start(ms)
    return t
