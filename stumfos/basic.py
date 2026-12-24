"""The plain desktop. It only appears when STUMF's own desktop can't start, so the PC stays usable and STUMF can be put back:
the apps, what went wrong, and one button that takes the last STUMF update back. No AI and no STUMF code is needed for any of it."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import apps
from .common import run

CSS = """* { font-family: "Noto Sans"; font-size: 15px; color: #e6f6fb; } QWidget#d { background: #03080c; }
QPushButton { background: #0b1f2a; border: 1px solid #1c5a6c; border-radius: 12px; padding: 14px 16px; text-align: left; }
QPushButton:hover, QPushButton:focus { border-color: #3fe0ff; background: #10303f; } QLabel#h { font-size: 26px; font-weight: 700; } QScrollArea { border: 0; background: transparent; }"""


def main() -> int:
    app = QApplication(sys.argv)
    app.setDesktopFileName("stumf-desktop")
    w = QWidget()
    w.setObjectName("d")
    w.setStyleSheet(CSS)
    w.setWindowTitle("STUMF desktop")
    v = QVBoxLayout(w)
    v.setContentsMargins(60, 48, 60, 48)
    v.setSpacing(18)
    h = QLabel("STUMF OS")
    h.setObjectName("h")
    v.addWidget(h)
    why = QLabel("STUMF's own desktop isn't running, so this plain one is. Your files and apps are all here.")
    why.setWordWrap(True)
    v.addWidget(why)
    row = QHBoxLayout()

    def again() -> None:
        run("systemctl", "--user", "reset-failed", "stumf-desktop.service")
        run("systemctl", "--user", "--no-block", "start", "stumf-desktop.service")
        QTimer.singleShot(6000, lambda: app.quit() if run("systemctl", "--user", "is-active", "stumf-desktop.service").stdout.strip() == "active" else why.setText("It still doesn't start. Try taking back the last STUMF update."))

    def undo() -> None:
        why.setText("Taking back the last STUMF update…")
        app.processEvents()
        r = run("stumf-os", "v3", "undo", timeout=900)
        why.setText((r.stdout or r.stderr).strip()[-300:])
    for t, f in (("Try STUMF's desktop again", again), ("Take back the last STUMF update", undo), ("Terminal", lambda: run("stumf-os", "open", "terminal")),
                 ("Restart", lambda: run("systemctl", "reboot")), ("Shut down", lambda: run("systemctl", "poweroff"))):
        b = QPushButton(t)
        b.clicked.connect(lambda _=False, f=f: f())
        row.addWidget(b)
    v.addLayout(row)
    g = QWidget()
    grid = QGridLayout(g)
    grid.setSpacing(12)
    for n, a in enumerate(apps.listing()):
        b = QPushButton(a["name"])
        b.setToolTip(a["about"])
        b.clicked.connect(lambda _=False, a=a: apps.start(a))
        grid.addWidget(b, n // 4, n % 4)
    grid.setRowStretch(99, 1)
    g.setObjectName("d")
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(g)
    s.viewport().setAutoFillBackground(False)
    v.addWidget(s, 1)
    w.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    w.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
