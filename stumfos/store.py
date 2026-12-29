"""Get apps: Flathub's programs, searched and installed with the system's own flatpak, for this account only and without a password."""
from __future__ import annotations

import os
import pty
import re
import select
import subprocess

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import kit
from .common import INSTALL, Stop, read_json, redact, run
from .kit import button, clear, column, label, later, row

from PySide6.QtCore import QSize, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget

HUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"
APP = re.compile(r"^[A-Za-z_][\w-]*(\.[\w-]+){2,}$")
GOOD = (("org.mozilla.firefox", "Firefox", "Browse the web"), ("org.libreoffice.LibreOffice", "LibreOffice", "Letters, tables and slides, also Word and Excel files"), ("org.videolan.VLC", "VLC", "Plays nearly every film and song"),
        ("com.spotify.Client", "Spotify", "Music"), ("com.discordapp.Discord", "Discord", "Talk and write with friends"), ("us.zoom.Zoom", "Zoom", "Video calls"), ("com.valvesoftware.Steam", "Steam", "Games"),
        ("org.gimp.GIMP", "GIMP", "Change and repair pictures"), ("org.mozilla.Thunderbird", "Thunderbird", "Mail and calendar"), ("org.telegram.desktop", "Telegram", "Messages"), ("com.obsproject.Studio", "OBS Studio", "Record and stream the screen"),
        ("org.kde.krita", "Krita", "Paint and draw"), ("org.audacityteam.Audacity", "Audacity", "Record and cut sound"), ("org.inkscape.Inkscape", "Inkscape", "Draw logos and illustrations"))


def base() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "flatpak"


def ready() -> None:
    """Flathub is known to this account. Its address and key come from Flathub itself, over HTTPS."""
    r = run("flatpak", "remote-add", "--user", "--if-not-exists", "flathub", HUB, timeout=60)
    if r.returncode:
        raise Stop("Flathub can't be reached. Is this PC on the internet?")


def found(text: str) -> List[Dict[str, str]]:
    """The lines of `flatpak search`: number, name, words about it."""
    out = []
    for ln in text.splitlines():
        x = [y.strip() for y in ln.split("\t")]
        if len(x) >= 2 and APP.match(x[0]):
            out.append({"id": x[0], "name": x[1] or x[0], "about": x[2] if len(x) > 2 else ""})
    return out


def search(q: str) -> List[Dict[str, str]]:
    ready()
    r = run("flatpak", "search", "--user", "--columns=application,name,description", "--", q, timeout=300)
    if r.returncode and "No matches" not in r.stdout + r.stderr:
        raise Stop("The list of apps couldn't be read. Is this PC on the internet?")
    L = found(r.stdout)
    words = q.lower()
    return sorted(L, key=lambda x: (not x["name"].lower().startswith(words), words not in x["name"].lower()))[:40]


def installed() -> List[str]:
    return [x for x in run("flatpak", "list", "--user", "--app", "--columns=application", timeout=30).stdout.split() if APP.match(x)]


def percent(text: str) -> Optional[int]:
    """How far flatpak is, from what it draws on a terminal: "Installing 2/3 ... 45%"."""
    t = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    p, n = re.findall(r"(?<![\d.])(\d{1,3})\s?%", t), re.findall(r"\b(\d{1,2})/(\d{1,2})\b", t)
    if not p:
        return None
    i, of = (int(n[-1][0]), int(n[-1][1])) if n and 0 < int(n[-1][0]) <= int(n[-1][1]) else (1, 1)
    return min(99, round(((i - 1) + min(100, int(p[-1])) / 100) / of * 100))


def work(args: List[str], say: Callable[[int], Any], stop: Callable[[], bool] = lambda: False) -> str:
    """Runs flatpak as if in a terminal, because only there it says how far it is. "" when it went well, else why not."""
    a, b = pty.openpty()
    try:
        p = subprocess.Popen(["flatpak", *args], stdin=subprocess.DEVNULL, stdout=b, stderr=b, env={**os.environ, "TERM": "xterm", "LC_ALL": "C.UTF-8", "COLUMNS": "120"}, close_fds=True, start_new_session=True)
    except OSError:
        os.close(a)
        os.close(b)
        return "This PC has no program for Flathub's apps."
    os.close(b)
    text, last = "", -1
    try:
        while True:
            if stop():
                p.terminate()
                return "Stopped."
            if select.select([a], [], [], .5)[0]:
                try:
                    x = os.read(a, 65536)
                except OSError:                       # the other end closed: it's done
                    break
                if not x:
                    break
                text = (text + x.decode("utf-8", "replace"))[-6000:]
                n = percent(text[-1500:])
                if n is not None and n > last:
                    last = n
                    say(n)
            elif p.poll() is not None:
                break
    finally:
        os.close(a)
        try:
            code = p.wait(30)
        except subprocess.TimeoutExpired:
            p.kill()
            code = 1
    if not code:
        return ""
    t = [ln.strip() for ln in re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r", "\n").splitlines() if ln.strip()]
    why = next((ln for ln in reversed(t) if ln.lower().startswith("error")), t[-1] if t else "")
    return "There isn't enough room for it." if re.search(r"space|room", why, re.I) else "The internet connection broke off. Try again." if re.search(r"resolve|connect|timed? ?out|network", why, re.I) else redact(why)[:200] or "It didn't work."


def update_all() -> str:
    ready()
    n = len(installed())
    if not n:
        return "You haven't installed any app from Flathub yet."
    why = work(["update", "--user", "-y"], lambda _n: None)
    return why or f"Your {n} app{'s are' if n > 1 else ' is'} up to date."


def picture(i: str) -> str:
    for s in ("128x128", "64x64"):
        for f in base().glob(f"appstream/flathub/*/active/icons/{s}/{i}.png"):
            return str(f)
    return i


class Item(QFrame):
    """One app: its picture, what it is, and the one button that fits."""
    moved = Signal(int)

    def __init__(self, x: Dict[str, str], here: bool, over: Callable[[], Any]):
        super().__init__()
        self.setObjectName("card")
        self.x, self.here, self.over, self.halt = x, here, over, False
        i = QLabel()
        i.setPixmap(kit.app_icon(picture(x["id"]), x["name"]).pixmap(QSize(44, 44)))
        i.setFixedSize(46, 46)
        self.t = label(x["about"], "dim")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.b = button("", self.press)
        self.off = button("Remove", self.remove)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 12, 16, 12)
        h.setSpacing(14)
        h.addWidget(i)
        h.addLayout(column(label(x["name"], "s"), self.t, self.bar, gap=4), 1)
        h.addWidget(self.off)
        h.addWidget(self.b)
        self.moved.connect(self.step)
        self.fresh()

    def fresh(self) -> None:
        self.b.setText("Open" if self.here else "Install")
        self.b.setAccessibleName(f"{self.b.text()} {self.x['name']}")
        self.off.setVisible(self.here)
        self.off.setAccessibleName(f"Remove {self.x['name']}")

    def step(self, n: int) -> None:
        self.bar.setRange(0, 100)
        self.bar.setValue(n)
        self.t.setText(f"{n}% done")

    def go(self, args: List[str], says: str, then: bool) -> None:
        self.bar.setRange(0, 0)
        self.bar.show()
        self.t.setText(says)
        self.off.hide()
        self.halt = False
        self.b.setText("Stop")

        def done(why: Any) -> None:
            self.bar.hide()
            self.here = self.here if why else then
            self.t.setText(str(why) if why else self.x["about"])
            self.fresh()
            self.over()

        def job() -> str:
            ready()
            return work(args, self.moved.emit, lambda: self.halt)
        later(job, done, self)

    def press(self) -> None:
        if self.b.text() == "Stop":
            self.halt = True
            self.t.setText("Stopping")
        elif self.here:
            from . import apps
            a = apps.find(self.x["id"])
            if a:
                apps.start(a)
        else:
            self.go(["install", "--user", "-y", "flathub", self.x["id"]], "Getting it ready", True)

    def remove(self) -> None:
        if self.off.text() == "Remove":
            self.off.setText("Really remove?")
            QTimer.singleShot(5000, self, lambda: self.off.setText("Remove"))
            return
        self.off.setText("Remove")
        self.go(["uninstall", "--user", "-y", self.x["id"]], "Taking it off", False)


class Store(QWidget):
    def __init__(self, over: Callable[[], Any] = lambda: None):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("Get apps")
        self.setStyleSheet(kit.CSS)
        self.over, self.here, self.asked = over, [], ""  # type: Callable[[], Any], List[str], str
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search Flathub: a name, or what it should do")
        self.q.setAccessibleName("Search for an app")
        self.q.returnPressed.connect(self.look)
        self.t = label("", "dim")
        self.box = QVBoxLayout()
        self.box.setSpacing(10)
        w = QWidget()
        kit.fill(QVBoxLayout(w), self.box, None)
        w.layout().setContentsMargins(0, 0, 12, 0)
        live = bool((read_json(INSTALL, {}) or {}).get("live"))
        more = [label("This PC runs from a stick: apps you install here are gone when it's switched off, and they take room in its memory.", "amber")] if live else []
        kit.fill(QVBoxLayout(self), label("Get apps", "h"), row(self.q, button("Search", self.look, "go", "search")), *more, self.t, kit.scroll(w), gap=14, margin=24)
        self.show_()

    def show_(self) -> None:
        later(installed, self.know, self)
        self.t.setText("Some good ones to start with. All of them are free to install, from flathub.org.")
        self.fill([{"id": a, "name": b, "about": c} for a, b, c in GOOD])

    def know(self, L: Any) -> None:
        self.here = L if isinstance(L, list) else []
        for x in self.findChildren(Item):
            if x.here != (x.x["id"] in self.here) and x.bar.isHidden():
                x.here = x.x["id"] in self.here
                x.fresh()

    def fill(self, L: List[Dict[str, str]]) -> None:
        busy = {x.x["id"]: x for x in self.findChildren(Item) if not x.bar.isHidden()}         # one that is being installed stays
        for x in busy.values():
            self.box.removeWidget(x)
        clear(self.box)
        for x in busy.values():
            self.box.addWidget(x)
        for d in L:
            if d["id"] not in busy:
                self.box.addWidget(Item(d, d["id"] in self.here, self.over))

    def look(self) -> None:
        q = self.q.text().strip()
        self.asked = q
        if not q:
            return self.show_()
        first = not any(base().glob("appstream/flathub/*/active/appstream.xml*"))
        self.t.setText("Getting Flathub's list for the first time. This takes about a minute." if first else "Searching")

        def got(L: Any) -> None:
            if q != self.asked:
                return
            if isinstance(L, Exception):
                self.t.setText(str(L) if isinstance(L, Stop) else "The search didn't work. Try again.")
                return
            self.t.setText(f"{len(L)} found" if L else f"Nothing on Flathub fits \u201c{q}\u201d. Try another word.")
            self.fill(L)
        later(lambda: search(q), got, self)
