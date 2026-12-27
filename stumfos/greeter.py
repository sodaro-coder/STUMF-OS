"""The login screen. It talks to greetd, which checks the password with the system's own rules; the password is never kept here."""
from __future__ import annotations

import json
import math
import os
import pwd
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget

from .common import INSTALL, read_json

ART = Path(os.environ.get("STUMF_LOGIN_ART", "/usr/share/stumf-os/login"))   # painted by STUMF V3's native/art.py (--sphere), fonts included
WHY = Path("/run/stumf-session/why")                                         # left by session/start
HORIZON = .741                                                               # where the floor starts in that picture


class Greetd:
    def __init__(self, path: Optional[str] = None):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(path or os.environ["GREETD_SOCK"])

    def ask(self, **m: Any) -> Dict[str, Any]:
        raw = json.dumps(m).encode()
        self.s.sendall(struct.pack("=I", len(raw)) + raw)
        n = struct.unpack("=I", self._read(4))[0]
        return json.loads(self._read(n))

    def _read(self, n: int) -> bytes:
        b = b""
        while len(b) < n:
            x = self.s.recv(n - len(b))
            if not x:
                raise ConnectionError("the login service closed")
            b += x
        return b


def login(user: str, password: str, path: Optional[str] = None) -> str:
    """'' when the session starts, else what to show."""
    g = Greetd(path)
    r = g.ask(type="create_session", username=user)
    for _ in range(8):
        if r["type"] == "success":
            r = g.ask(type="start_session", cmd=["/usr/lib/stumf-os/session/start"], env=[])
            return "" if r["type"] == "success" else str(r.get("description") or "The desktop couldn't start.")
        if r["type"] == "error":
            g.ask(type="cancel_session")
            return "That password isn't right." if r.get("error_type") == "auth_error" else str(r.get("description") or "The login failed.")
        kind = r.get("auth_message_type")
        r = g.ask(type="post_auth_message_response", response=password if kind == "secret" else user if kind == "visible" else None)
    return "The login failed."


class Screen(QWidget):
    """STUMF's sphere over the horizon, the time beside it, his name and the password under it. One still picture, so it costs nothing."""

    def __init__(self) -> None:
        super().__init__()
        i = read_json(INSTALL, {}) or {}
        self.user = i.get("user") or next((u.pw_name for u in pwd.getpwall() if 1000 <= u.pw_uid < 60000), "")
        for f in sorted(ART.glob("*.woff2")):
            QFontDatabase.addApplicationFont(str(f))
        self.art, self.bg = QImage(str(ART / "background.jpg")), QPixmap()
        lb = lambda t="": QLabel(t, self)   # noqa: E731
        self.clock, self.day, self.name, self.msg = lb(), lb(), lb(self.user[:1].upper() + self.user[1:]), lb()
        self.pw = QLineEdit(self)
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("Password")
        self.pw.setAccessibleName("Password")
        self.pw.returnPressed.connect(self.go)
        self.pw.textEdited.connect(lambda _t: self.say(""))
        self.enter = QPushButton("\u2192", self)
        self.enter.setObjectName("go")
        self.enter.setAccessibleName("Log in")
        self.enter.clicked.connect(self.go)
        self.low = []
        for t, c in (("Restart", "reboot"), ("Shut down", "poweroff")):
            q = QPushButton(t, self)
            q.clicked.connect(lambda _=False, c=c: os.spawnlp(os.P_NOWAIT, "systemctl", "systemctl", c))
            self.low.append(q)
        for x in (self.name, self.msg):
            x.setAlignment(Qt.AlignmentFlag.AlignHCenter | (Qt.AlignmentFlag.AlignTop if x is self.msg else Qt.AlignmentFlag.AlignVCenter))
        self.msg.setWordWrap(True)
        self.msg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(360)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(lambda v: self.place(math.sin(v * math.pi * 6) * 9 * (1 - v)))
        t = QTimer(self)
        t.timeout.connect(self.tick)
        t.start(5000)
        self.tick()
        self.pw.setFocus()
        try:                                 # the desktop ended right after the last login: say why, once
            t = WHY.read_text(errors="replace").strip()
            if t and time.time() - WHY.stat().st_mtime < 60:
                self.say("The desktop couldn't start: " + "".join(c for c in t if c.isprintable())[-140:])
        except OSError:
            pass

    def tick(self) -> None:
        self.clock.setText(time.strftime("%-I:%M"))
        self.day.setText(time.strftime("%A, %B %-d"))

    def say(self, t: str) -> None:
        self.msg.setText(t)

    def resizeEvent(self, _e: Any) -> None:
        w, h = max(1, self.width()), max(1, self.height())
        z = self.z = max(.72, min(2.4, min(w / 1920, h / 1080)))
        px = lambda n: round(n * z)   # noqa: E731
        self.setStyleSheet(f"""* {{ font-family: Inter, "Noto Sans"; color: #eef9fd; }}
QLineEdit {{ background: rgba(4,18,26,190); border: 1px solid rgba(120,220,245,90); border-radius: {px(50) // 2}px; padding: 0 {px(56)}px 0 {px(22)}px; font-size: {px(17)}px; selection-background-color: #1d6f86; }}
QLineEdit:focus {{ border: 1px solid #4fe3ff; }} QLineEdit:disabled {{ color: #7f9aa5; }}
QPushButton {{ background: transparent; border: 0; border-radius: {px(36) // 2}px; color: #a9c6d1; font-size: {max(13, px(16))}px; padding: 0 {px(16)}px; }}
QPushButton:hover, QPushButton:focus {{ color: #fff; background: rgba(120,220,245,28); }}
QPushButton#go {{ background: #4fe3ff; color: #03222b; font-size: {px(19)}px; font-weight: 600; border-radius: {px(38) // 2}px; padding: 0; }} QPushButton#go:hover {{ background: #8deeff; }}""")
        self.clock.setStyleSheet(f'font-family: "Inter Display Light", "Inter Display", Inter, "Noto Sans"; font-size: {px(92)}px; font-weight: 300;')
        self.day.setStyleSheet(f"font-size: {px(19)}px; color: #b5d2dc;")
        self.name.setStyleSheet(f"font-size: {px(21)}px; font-weight: 600;")
        self.msg.setStyleSheet(f"font-size: {max(13, px(14))}px; color: #ffc266;")
        k = max(w / self.art.width(), h / self.art.height()) if not self.art.isNull() else 1
        if not self.art.isNull():
            im = self.art.scaled(math.ceil(self.art.width() * k), math.ceil(self.art.height() * k), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            top = min(im.height() - h, round(im.height() * .5 - h * .5))
            self.bg = QPixmap.fromImage(im.copy((im.width() - w) // 2, top, w, h))
            self.line = HORIZON * im.height() - top
        else:
            self.line = h * HORIZON
        self.place(0)

    def place(self, dx: float) -> None:
        w, h, z = self.width(), self.height(), self.z
        px = lambda n: round(n * z)   # noqa: E731
        y = min(round(self.line) + px(58), h - px(150))
        self.name.setGeometry(0, y, w, px(30))
        x = (w - px(330)) // 2 + round(dx * z)
        self.pw.setGeometry(x, y + px(44), px(330), px(50))
        self.enter.setGeometry(x + px(330 - 44), y + px(50), px(38), px(38))
        self.msg.setGeometry(w // 4, y + px(100), w - 2 * (w // 4), h - y - px(100))          # why a login failed may take two lines on a small screen
        left, bottom = px(56), h - px(48)
        self.day.setGeometry(left + px(4), bottom - px(26), w // 3, px(26))
        self.clock.setGeometry(left, bottom - px(26 + 104), w // 3, px(104))
        r = w - px(40)
        for q in reversed(self.low):
            n = q.sizeHint().width()
            q.setGeometry(r - n, bottom - px(32), n, px(36))
            r -= n + px(4)

    def go(self) -> None:
        if not self.pw.text() or not self.pw.isEnabled():
            return
        self.pw.setEnabled(False)
        self.say("One moment")
        QApplication.processEvents()
        try:
            why = login(self.user, self.pw.text())
        except (OSError, KeyError, ValueError) as e:
            why = f"The login service isn't answering ({e})."
        if not why:
            QApplication.quit()
            return
        self.pw.clear()
        self.pw.setEnabled(True)
        self.pw.setFocus()
        self.say(why)
        self.anim.start()

    def paintEvent(self, _e: Any) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#02060a"))
        if not self.bg.isNull():
            p.drawPixmap(0, 0, self.bg)


def main() -> int:
    app = QApplication(sys.argv)
    s = Screen()
    s.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
