"""The plain desktop. It only appears when STUMF's own desktop can't start, so the PC stays usable and STUMF can be put back:
the apps, what went wrong, and one button that takes the last STUMF update back. No AI and no STUMF code is needed for any of it."""
from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import apps, daemon, device, power, v3
from .common import INSTALL, RUN, read_json, run

CSS = """* { font-family: "Noto Sans"; font-size: 18px; color: #e6f6fb; } QWidget#d { background: #03080c; }
QPushButton { background: #0b1f2a; border: 1px solid #1c5a6c; border-radius: 12px; padding: 14px 16px; text-align: left; }
QPushButton:hover, QPushButton:focus { border-color: #3fe0ff; background: #10303f; } QLabel#h { font-size: 30px; font-weight: 700; } QScrollArea { border: 0; background: transparent; }"""


def reason() -> str:
    """Why STUMF's own desktop isn't here: he isn't loaded (on a stick), or the last thing his desktop said before it stopped."""
    no = (read_json(RUN / "live-v3.json", {}) or {}).get("why")
    if no:
        return no
    said = [ln.strip() for ln in run("journalctl", "-b", "-q", "-o", "cat", "-n", "40", "_SYSTEMD_USER_UNIT=stumf-desktop.service", "+", "USER_UNIT=stumf-desktop.service", timeout=20).stdout.splitlines()]
    said = [ln for ln in said if ln and not ln.startswith(("Started ", "Starting ", "Stopped ", "Scheduled ", "stumf-desktop.service", "Traceback", "File ", "Failed to start", "Triggering", "Dependency"))]
    return "It said: " + said[-1][:300] if said else ""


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
    guest = device.state()["mode"] == "guest"              # somebody else's PC: this is the emergency exit of its own desktop (plain.py), and there is no STUMF here
    stick = not guest and bool((read_json(RUN / "live-v3.json", {}) or {}).get("why"))
    bare = not guest and not stick and bool((read_json(INSTALL, {}) or {}).get("whole")) and not (v3.path() / "stumf.py").is_file()          # a laptop that hasn't met his STUMF yet
    why = QLabel("This PC's own desktop didn't start, so this simpler one is here. Your files and apps are all in place." if guest else "Press Connect to my STUMF: this laptop then shows your one STUMF from your PC at home, with his desktop, and finds him by itself at every start. It asks for your Wi-Fi first." if bare else ("STUMF isn't loaded yet, so this plain desktop is here. " if stick else "STUMF's own desktop isn't running, so this plain one is. Your files and apps are all here. ") + reason())
    why.setWordWrap(True)
    why.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    v.addWidget(why)
    if stick:
        how = QLabel("Put the file that GitHub gives for STUMF.v2 (Code, then Download ZIP) on the stick beside STUMF-OS.iso and start again. Or download it here in the browser, then press Load STUMF.")
        how.setWordWrap(True)
        v.addWidget(how)
    row = QHBoxLayout()

    def again() -> None:
        run("systemctl", "--user", "reset-failed", "stumf-desktop.service")
        run("systemctl", "--user", "--no-block", "start", "stumf-desktop.service")
        QTimer.singleShot(6000, lambda: app.quit() if run("systemctl", "--user", "is-active", "stumf-desktop.service").stdout.strip() == "active" else why.setText("It still doesn't start. " + (reason() or "Try taking back the last STUMF update.")))

    def undo() -> None:
        why.setText("Taking back the last STUMF update…")
        app.processEvents()
        r = run("stumf-os", "v3", "undo", timeout=900)
        why.setText((r.stdout or r.stderr).strip()[-300:])

    def load() -> None:
        why.setText("Looking for STUMF\u2026")
        app.processEvents()
        d = daemon.ask("load", timeout=300)
        why.setText("STUMF is loaded. His desktop opens in a moment." if d.get("ok") else str(d.get("error") or "It didn't work."))

    sure: list = []

    def plain() -> None:
        if not sure:                                          # it signs this PC out of STUMF, so one slip of the finger isn't enough
            sure.append(1)
            why.setText("This PC would forget its STUMF and only be a plain Linux that shares its power. Press Someone else's PC once more if you want that.")
            return
        why.setText("This PC becomes a plain Linux that shares its power\u2026")
        app.processEvents()
        r = run("stumf-os", "device", "guest", timeout=120)         # the desktop starts again with it
        if r.returncode:
            why.setText((r.stderr or r.stdout).strip()[-300:])
    first = (("Load STUMF", load),) if stick else (("Try STUMF's desktop again", again), ("Take back the last STUMF update", undo))
    if bare:
        first = (("Connect to my STUMF", lambda: run("stumf-os", "open", "stumf-home")),)
    if stick or bare:
        first = (*first, ("Someone else's PC", plain))
    if guest:
        first = (("Try the desktop again", again),)
        shared = power.now()
        if power.icon(shared):                                # its own desktop has an icon for this; here it's a line and two buttons
            share = QLabel(shared["short"] + ".")
            v.addWidget(share)

            def told(what: Any) -> None:
                no = what()
                share.setText(no or power.now()["short"] + ".")
            first = (*first, ("Pause sharing", lambda: told(lambda: power.pause("start"))), ("Stop sharing and remove it", lambda: told(power.stop)))
    for t, f in (*first, ("Terminal", lambda: run("stumf-os", "open", "terminal")),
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
