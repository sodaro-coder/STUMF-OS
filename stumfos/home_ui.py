"""Connect to my STUMF, in a window (`stumf-os setup home`): the laptop signs in to the owner's Tailscale and to his one STUMF at home. The work is done by
home.py, which this only talks to. The passcode goes straight to that program, is never shown unless he asks, and is never kept."""
from __future__ import annotations

from typing import Any, Dict, List

from PySide6.QtCore import QProcess, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from .home import own_stumf
from .live import is_live
from .setup_ui import Setup, button, label, scroll

TITLE = "Connect to my STUMF"


class Code(QWidget):
    """The picture a phone's camera reads: dark on white, with the white edge it needs."""

    def __init__(self, rows: List[str], side: int = 340):
        super().__init__()
        self.rows = rows
        self.setFixedSize(side, side)
        self.setAccessibleName("The code for your phone's camera")

    def paintEvent(self, _e: Any) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor("#ffffff"))
        q.drawRoundedRect(self.rect(), 14, 14)
        q.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        dark = [i for i, r in enumerate(self.rows) if "1" in r and "0" in r]       # Tailscale's own white edge is cut off: this draws one
        if not dark:
            return
        rows = self.rows[dark[0]:dark[-1] + 1]
        left = min(r.index("1") for r in rows if "1" in r)
        right = max(r.rindex("1") for r in rows if "1" in r) + 1
        n = max(right - left, len(rows))
        d = (self.width() - 1) // (n + 6)
        off = (self.width() - d * n) // 2
        q.setBrush(QColor("#04111a"))
        for y, r in enumerate(rows):
            for x, c in enumerate(r[left:right]):
                if c == "1":
                    q.drawRect(QRectF(off + x * d, off + y * d, d, d))


def steps(*t: str) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(14)
    for n, x in enumerate(t, 1):
        h = QHBoxLayout()
        h.setSpacing(14)
        k = label(str(n), "good")
        k.setFixedWidth(18)
        k.setAlignment(Qt.AlignmentFlag.AlignTop)
        w = label(x)
        w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h.addWidget(k)
        h.addWidget(w, 1)
        v.addLayout(h)
    return v


class Home(Setup):
    def got(self, d: Dict[str, Any]) -> None:
        k = d.get("k")
        if k == "busy":
            self.wait(str(d.get("t") or ""), str(d.get("s") or ""))
        elif k == "ask":
            {"wifi": self.wifi, "tail": self.tail, "which": self.which, "pass": self.word, "phone": self.phone, "on": self.is_on}.get(str(d.get("kind")), lambda _d: None)(d)
        elif k in ("done", "stop"):
            self.over_now(k == "done", d)
        else:
            super().got(d)

    def card(self, *parts: Any) -> QFrame:
        c = QFrame()
        c.setObjectName("card")
        h = QHBoxLayout(c)
        h.setContentsMargins(28, 24, 28, 24)
        h.setSpacing(32)
        for x in parts:
            h.addWidget(x, 0, Qt.AlignmentFlag.AlignTop) if isinstance(x, QWidget) else h.addLayout(x, 1)
        return c

    def wifi(self, d: Dict[str, Any]) -> None:
        L = d.get("list") or []
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        for x in L:
            bars = "strong" if x["signal"] >= 60 else "good enough" if x["signal"] >= 35 else "weak"
            v.addWidget(button(f"{x['name']}   ({bars}{', needs a password' if x['locked'] else ', open'})", lambda x=x: self.wifi_word(x, d) if x["locked"] else self.answer({"name": x["name"]})))
        if not L:
            v.addWidget(label("No Wi-Fi network was found. A network cable works too: plug it in and press Look again.", "red"))
        v.addStretch(1)
        bad = [label(str(d["why"]), "red")] if d.get("why") else []
        on = [button("Go on anyway", lambda: self.answer("go"))] if d.get("joined") else []
        self.page(*bad, scroll(w), self.row(button("Stop", self.close), *on, button("Look again", lambda: self.answer("again"), "" if L else "go")), title="Connect this laptop to the internet", sub="Pick your Wi-Fi.")

    def wifi_word(self, x: Dict[str, Any], d: Dict[str, Any]) -> None:
        one = QLineEdit()
        one.setEchoMode(QLineEdit.EchoMode.Password)
        one.setPlaceholderText("Wi-Fi password")
        one.setAccessibleName("Wi-Fi password")
        one.setMaximumWidth(420)
        see = QCheckBox("Show what I type")
        see.toggled.connect(lambda on: one.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))

        def send() -> None:
            t = one.text()
            if len(t) >= 8:
                one.clear()
                self.answer({"name": x["name"], "password": t})
        go = button("Join", send, "go")
        go.setEnabled(False)
        one.textChanged.connect(lambda t: go.setEnabled(len(t) >= 8))
        one.returnPressed.connect(send)
        self.page(one, see, None, self.row(button("Back", lambda: self.wifi(d)), go), title=f"Join {x['name']}", sub="Type its password. It's kept on this laptop only.")
        one.setFocus()

    def tail(self, d: Dict[str, Any]) -> None:
        url = str(d.get("url") or "")
        here = button("Sign in on this screen instead", lambda: QProcess.startDetached("xdg-open", [url]), "" if d.get("qr") else "go")
        v = steps("Open the camera on your phone and point it at the code.", "Tap the link and sign in to Tailscale with your own account.", "Press Connect. This window goes on by itself.")
        v.addStretch(1)
        box = self.card(Code(d["qr"]), v) if d.get("qr") else self.card(label("Your browser opens Tailscale's own page. Sign in there with your account and press Connect. This window goes on by itself."))
        self.page(box, None, self.row(button("Stop", self.close), here), title="Sign this laptop in to your Tailscale",
                  sub="It's your own network. " + ("The sign-in lives in this laptop's memory and is gone when it's switched off." if is_live() else "This laptop stays signed in, so it finds your STUMF by itself at every start."))

    def which(self, d: Dict[str, Any]) -> None:
        L = d.get("found") or []
        again = button("Look again", lambda: self.answer("again"), "" if L else "go")
        if L:
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 8, 0)
            for x in L:
                v.addWidget(button(f"{x['name']}   STUMF {x.get('version') or ''}".strip(), lambda x=x: self.answer(x["dns"]), "go" if x is L[0] else ""))
            v.addStretch(1)
            self.page(scroll(w), self.row(button("Stop", self.close), again), title="Which STUMF?", sub="More than one PC on your Tailscale runs him.")
            return
        on, off = d.get("on") or [], d.get("off") or []
        says = [label("Is the PC that runs STUMF switched on? He also has to be running there, as your iPhone uses him.")]
        if off:
            says.append(label("Off or offline: " + ", ".join(off[:8]), "red"))
        if on:
            says.append(label("On, but STUMF doesn't answer there: " + ", ".join(on[:8]), "dim"))
        if not on and not off:
            says.append(label("This Tailscale account has no other computer. Perhaps it's a different account than the one on your iPhone.", "red"))
        self.page(*says, None, self.row(button("Stop", self.close), again), title="Your STUMF wasn't found")

    def word(self, d: Dict[str, Any]) -> None:
        one = QLineEdit()
        one.setEchoMode(QLineEdit.EchoMode.Password)
        one.setPlaceholderText("STUMF's passcode")
        one.setAccessibleName("STUMF's passcode")
        one.setMaximumWidth(420)
        see = QCheckBox("Show what I type")
        see.toggled.connect(lambda on: one.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))

        def send() -> None:
            t = one.text()
            if t:
                one.clear()
                self.answer(t)
        go = button("Sign in", send, "go")
        go.setEnabled(False)
        one.textChanged.connect(lambda t: go.setEnabled(bool(t)))
        one.returnPressed.connect(send)
        bad = [label(str(d["why"]), "red")] if d.get("why") else []
        self.page(one, see, *bad, None, self.row(button("Stop", self.close), go), title=f"Found your STUMF on {d.get('pc', 'your PC')}",
                  sub="Type the passcode you use for him on your iPhone. It goes only to him and isn't kept here.")
        one.setFocus()

    def phone(self, d: Dict[str, Any]) -> None:
        c = label(" ".join([str(d.get("code") or "")[:3], str(d.get("code") or "")[3:]]))
        c.setStyleSheet("font-size: 64px; font-weight: 700; color: #7fecff;")
        c.setWordWrap(False)
        self.page(self.card(c, steps("Open STUMF on your iPhone.", "He asks whether to let a Linux PC in. Check that it's this number.", "Approve it. This window goes on by itself.")), None,
                  self.row(button("Stop", self.close)), title="Let this laptop in on your iPhone", sub="It's the same question as for any new device.")

    def is_on(self, d: Dict[str, Any]) -> None:
        well = d.get("there") and d.get("let")
        t = ("Connected. What you see and tell him here is your real STUMF." if well else "He doesn't answer right now. The PC may be off, or this laptop is offline. The desktop tries again by itself." if not d.get("there")
             else "He doesn't know this laptop any more. Sign it out here, then connect again.")
        more = [label("He can also open things on this laptop when you ask him to." if d.get("helper") else "He can't open things on this laptop itself: his helper isn't running here.", "dim")] if well else []
        self.page(label(t, "good" if well else "red"), *more, None, self.row(button("Use the STUMF on the stick again" if is_live() else "Use this laptop's own STUMF" if own_stumf() else "Sign this laptop out", lambda: self.answer("off"), "" if well else "go"), button("Close", self.close, "go" if well else "")),
                  title=f"Your STUMF on {d.get('pc', 'your PC')}", sub="This laptop is signed in to your Tailscale until you sign it out" + (" or switch it off." if is_live() else "."))

    def closeEvent(self, e: Any) -> None:
        if self.p.state() != QProcess.ProcessState.NotRunning:         # it may be waiting for his phone: it's told to stop, and nobody waits for it
            self.ended = True
            self.p.closeWriteChannel()
            if not self.p.waitForFinished(300):
                self.p.terminate()
                self.p.waitForFinished(3000)
        e.accept()

    def over_now(self, good: bool, d: Dict[str, Any]) -> None:
        self.ended = True
        bs = [button("Close", self.close, "go")]
        if good and not d.get("off") and not d.get("v3"):          # without V3 on the stick there's no desktop of his: his own pages in the browser instead
            bs = [button("Close", self.close), button("Open STUMF", lambda: QProcess.startDetached("xdg-open", [f"http://127.0.0.1:{int(d.get('port') or 8888)}/"]), "go")]
        self.page(label(str(d.get("t") or "")), None, self.row(*bs), title=("Signed out" if d.get("off") else "You're connected") if good else "Not connected")
