"""The login screen. It talks to greetd, which checks the password with the system's own rules; the password is never kept here."""
from __future__ import annotations

import json
import os
import pwd
import socket
import struct
import sys
import time
from typing import Any, Dict, Optional

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .common import INSTALL, read_json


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
    def __init__(self) -> None:
        super().__init__()
        i = read_json(INSTALL, {}) or {}
        self.user = i.get("user") or next((u.pw_name for u in pwd.getpwall() if 1000 <= u.pw_uid < 60000), "")
        self.setStyleSheet('* { font-family: "Noto Sans"; color: #e6f6fb; } QLineEdit { background: rgba(6,24,33,220); border: 1px solid #2a7f95; border-radius: 22px; padding: 11px 20px; font-size: 17px; }'
                           "QLineEdit:focus { border-color: #3fe0ff; } QPushButton { background: transparent; border: 0; color: #8fb0bd; font-size: 14px; padding: 8px 14px; } QPushButton:hover { color: #fff; }")
        v = QVBoxLayout(self)
        self.clock = QLabel()
        self.clock.setStyleSheet("font-size: 64px; font-weight: 300;")
        self.day = QLabel()
        self.day.setStyleSheet("font-size: 18px; color: #8fb0bd;")
        self.name = QLabel(self.user)
        self.name.setStyleSheet("font-size: 21px; font-weight: 600;")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("Password")
        self.pw.setFixedWidth(320)
        self.pw.returnPressed.connect(self.go)
        self.msg = QLabel(" ")
        self.msg.setStyleSheet("color: #ffb340; font-size: 14px;")
        v.addStretch(2)
        for x in (self.clock, self.day):
            v.addWidget(x, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch(3)
        for x in (self.name, self.pw, self.msg):
            v.addWidget(x, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        for t, c in (("Restart", "reboot"), ("Shut down", "poweroff")):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, c=c: os.spawnlp(os.P_NOWAIT, "systemctl", "systemctl", c))
            row.addWidget(b)
        v.addLayout(row)
        t = QTimer(self)
        t.timeout.connect(self.tick)
        t.start(5000)
        self.tick()
        self.pw.setFocus()

    def tick(self) -> None:
        self.clock.setText(time.strftime("%-I:%M"))
        self.day.setText(time.strftime("%A, %B %-d"))

    def go(self) -> None:
        self.pw.setEnabled(False)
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
        self.msg.setText(why)

    def paintEvent(self, _e: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#02060a"))
        g = QRadialGradient(QPointF(w / 2, h * .62), max(w, h) * .55)
        g.setColorAt(0, QColor("#0b3346"))
        g.setColorAt(.5, QColor("#051620"))
        g.setColorAt(1, QColor("#02060a"))
        p.fillRect(self.rect(), g)
        c = QPointF(w / 2, h * .62)
        for i, (r, col, a) in enumerate(((.20, "#3fe0ff", 120), (.235, "#9b7bff", 80), (.29, "#3fe0ff", 40), (.37, "#3fe0ff", 22))):
            q = QColor(col)
            q.setAlpha(a)
            p.setPen(QPen(q, 1.4))
            p.drawEllipse(c, h * r * 1.25, h * r * (.95 - i * .04))


def main() -> int:
    app = QApplication(sys.argv)
    s = Screen()
    s.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
