"""Settings of the plain desktop, page by page, and the parts the first start shows too. Each page asks the system's own programs (nmcli, wpctl, wlr-randr,
timedatectl, flatpak) beside the screen, so nothing here ever waits for them. STUMF's program isn't needed for any of it."""
from __future__ import annotations

import json
import os
import re
import signal
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import daemon, device, kit, power
from .common import INSTALL, read_json, run, write_json, write_text
from .kit import Gauge, Switch, button, card, clear, column, label, later, line, row, wide

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QSlider, QVBoxLayout, QWidget

CONF = ".config/stumf-os"


def mine(name: str) -> Path:
    return Path.home() / CONF / name


def pick(name: str, on: bool, f: Callable[[], Any], more: str = "", pic: str = "") -> QPushButton:
    """One line of a list to choose from. The one in use has a tick."""
    b = QPushButton()
    b.setObjectName("row")
    b.setAccessibleName(name + (", in use" if on else "") + (f", {more}" if more else ""))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    h = QHBoxLayout(b)
    h.setContentsMargins(12, 9, 12, 9)
    h.setSpacing(12)
    if pic:
        i = QLabel()
        i.setPixmap(kit.icon(pic))
        h.addWidget(i)
    t = label(name, wrap=False)
    h.addWidget(t)
    h.addStretch(1)
    if more:
        h.addWidget(label(more, "faint", False))
    k = QLabel()
    k.setFixedWidth(20)
    if on:
        k.setPixmap(kit.icon("ok", kit.CYAN))
    h.addWidget(k)
    for w in b.findChildren(QLabel):
        w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    b.setMinimumHeight(44)
    b.clicked.connect(lambda _=False: f())
    return b


def options(L: List[Tuple[str, Any]], now: Any, f: Callable[[Any], Any], tells: str) -> QComboBox:
    c = QComboBox()
    c.setAccessibleName(tells)
    for t, v in L:
        c.addItem(t, v)
    i = next((n for n, (_t, v) in enumerate(L) if v == now), -1)
    c.setCurrentIndex(i)
    c.activated.connect(lambda n: f(L[n][1]))
    c.setMinimumWidth(190)
    return c


class Page(QWidget):
    TITLE, SUB = "", ""

    def __init__(self) -> None:
        super().__init__()
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.v.setSpacing(14)
        self.words = label("", "dim")
        self.words.hide()
        self.make()

    def make(self) -> None:
        pass

    def shown(self) -> None:
        """It comes to the front: look again."""

    def say(self, t: Any = "", kind: str = "dim") -> None:
        if isinstance(t, Exception):
            t, kind = f"That didn't work: {str(t)[:200]}", "red"
        self.words.setObjectName(kind)
        self.words.style().unpolish(self.words)
        self.words.style().polish(self.words)
        self.words.setText(str(t))
        self.words.setVisible(bool(t))


# ---- network ---------------------------------------------------------------------------------------------------------------------------------------------
def net_now(root: Path = Path("/sys/class/net")) -> Dict[str, Any]:
    """The network in use, from the kernel's own files: no program is started for the sign in the bar. {"kind": "cable" | "wifi" | "", "bars": 0-3}"""
    out: Dict[str, Any] = {"kind": "", "bars": 0, "wifi": False}
    try:
        L = sorted(root.iterdir())
    except OSError:
        return out
    for d in L:
        try:
            up = (d / "operstate").read_text().strip() == "up"
        except OSError:
            continue
        if (d / "wireless").exists():
            out["wifi"] = True
            if up and out["kind"] != "cable":
                m = re.search(rf"^\s*{re.escape(d.name)}:\s+\S+\s+(-?[\d.]+)\.?\s+(-?[\d.]+)", _words(Path("/proc/net/wireless")), re.M)
                q = float(m[1]) if m else 40
                out.update(kind="wifi", bars=3 if q >= 45 else 2 if q >= 28 else 1)
        elif up and (d / "device").exists():
            out["kind"] = "cable"
    return out


def _words(p: Path) -> str:
    try:
        return p.read_text(errors="replace")
    except OSError:
        return ""


def _nets() -> Dict[str, Any]:
    from . import home
    radio = run("nmcli", "radio", "wifi", timeout=10).stdout.strip() != "disabled"
    split = lambda ln: [re.sub(r"\\(.)", r"\1", x) for x in re.split(r"(?<!\\):", ln)]      # noqa: E731
    saved, now, cable = set(), "", False
    for ln in run("nmcli", "-t", "-f", "NAME,TYPE,ACTIVE", "connection", "show", timeout=15).stdout.splitlines():
        x = split(ln)
        if len(x) >= 3 and "wireless" in x[1]:
            saved.add(x[0])
            now = x[0] if x[2] == "yes" else now
        elif len(x) >= 3 and "ethernet" in x[1] and x[2] == "yes":
            cable = True
    return {"on": radio, "list": home.networks() if radio else [], "saved": saved, "now": now, "cable": cable, "internet": home.internet() if now or cable else False}


def _join(name: str, password: Optional[str], saved: bool) -> str:
    if name.startswith("-"):
        return "This network's name can't be used."
    if saved and password is None:
        r = run("nmcli", "--wait", "30", "connection", "up", "id", name, timeout=45)
    else:                                                    # the password goes in through the program's own question, never on a command line anybody could list
        r = run("nmcli", "--wait", "30", "--ask", "device", "wifi", "connect", name, timeout=45, input=(password or "") + "\n")
    return "" if not r.returncode else f"{name} didn't let this PC in. Check the password." if password is not None or saved else f"{name} couldn't be joined."


class Wifi(Page):
    TITLE, SUB = "Wi-Fi", "Pick your network."

    def make(self) -> None:
        self.sw = Switch("Wi-Fi", True)
        self.sw.clicked.connect(lambda on: self.radio(on))
        self.head = label("Looking for networks", "s")
        self.more = label("", "dim")
        self.box = QVBoxLayout()
        self.box.setSpacing(2)
        c = card(gap=0, margin=8)
        c.layout().addLayout(self.box)
        kit.fill(self.v, card(row(column(self.head, self.more), self.sw, grow=0)), self.words, c, row(None, button("Look again", self.look, pic="again")), None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.busy, self.asking = False, ""

    def shown(self) -> None:
        self.look()

    def look(self) -> None:
        if not self.busy:
            self.busy = True
            self.more.setText("Looking for networks nearby.")
            later(_nets, self.got, self)

    def got(self, d: Any) -> None:
        self.busy = False
        if isinstance(d, Exception):
            return self.say(d)
        self.sw.setChecked(d["on"])
        self.head.setText(f"Connected to {d['now']}" if d["now"] else "Connected by cable" if d["cable"] else "Not connected" if d["on"] else "Wi-Fi is off")
        self.more.setText(("The internet works." if d["internet"] else "But there's no internet on it.") if d["now"] or d["cable"] else "Pick a network below." if d["list"] else "No Wi-Fi network was found. A network cable works too." if d["on"] else "Switch it on to see the networks nearby.")
        if self.asking:
            return                                            # a password is being typed: the list stays as it is
        clear(self.box)
        for x in d["list"]:
            old = x["name"] in d["saved"]
            self.box.addWidget(pick(x["name"], x["name"] == d["now"], lambda x=x, old=old: self.ask(x, old), "" if x["name"] == d["now"] else "known" if old else "open" if not x["locked"] else "needs a password", "wifi" if x["signal"] >= 60 else "wifi2" if x["signal"] >= 35 else "wifi1"))
        if not d["list"]:
            self.box.addWidget(label("Nothing to show.", "faint"))

    def radio(self, on: bool) -> None:
        self.say("Switching Wi-Fi " + ("on" if on else "off"))
        later(lambda: run("nmcli", "radio", "wifi", "on" if on else "off", timeout=15) and time.sleep(3 if on else .5), lambda _x: (self.say(), self.look()), self)

    def ask(self, x: Dict[str, Any], old: bool, word: bool = False) -> None:
        if not x["locked"] or old and not word:
            return self.join(x["name"], None, old)
        self.asking = x["name"]
        clear(self.box)
        p = QLineEdit()
        p.setEchoMode(QLineEdit.EchoMode.Password)
        p.setPlaceholderText("Wi-Fi password")
        p.setAccessibleName("Wi-Fi password")
        see = QCheckBox("Show what I type")
        see.toggled.connect(lambda on: p.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        go = button("Join", lambda: send(), "go")
        go.setEnabled(False)
        p.textChanged.connect(lambda t: go.setEnabled(len(t) >= 8))

        def send() -> None:
            t = p.text()
            if len(t) >= 8:
                p.clear()
                self.asking = ""
                self.join(x["name"], t, old)

        def back() -> None:
            self.asking = ""
            self.look()
        p.returnPressed.connect(send)
        w = QWidget()
        kit.fill(QVBoxLayout(w), label(f"Password for {x['name']}", "s"), p, see, row(None, button("Back", back), go), gap=12, margin=10)
        self.box.addWidget(w)
        p.setFocus()

    def join(self, name: str, word: Optional[str], old: bool) -> None:
        self.asking = ""
        self.say(f"Joining {name}. This takes a few seconds.")

        def done(why: Any) -> None:
            self.say(why, "red") if why else self.say()
            if why and old and word is None:
                self.ask({"name": name, "locked": True}, True, True)
            else:
                self.look()
        later(lambda: _join(name, word, old), done, self)


# ---- sound -----------------------------------------------------------------------------------------------------------------------------------------------
def sh(*cmd: str, timeout: float = 10) -> str:
    from .pcsound import Gone
    r = run(*cmd, timeout=timeout)
    if r.returncode:
        raise Gone((r.stderr or r.stdout).strip()[-160:] or f"{cmd[0]} doesn't answer.")
    return r.stdout


def level(kind: str = "speaker") -> Dict[str, Any]:
    from . import pcsound
    return pcsound.volume(sh, kind)


def set_level(n: int, kind: str = "speaker") -> None:
    from . import pcsound
    run("wpctl", "set-volume", pcsound.AT[kind], f"{max(0, min(100, n))}%", timeout=5)
    if n > 0:
        run("wpctl", "set-mute", pcsound.AT[kind], "0", timeout=5)


class Volume(QWidget):
    """A slider with a button that mutes. It's in the bar's window and in Settings."""

    def __init__(self, kind: str = "speaker"):
        super().__init__()
        self.kind, self.want, self.busy = kind, -1, False
        self.b = kit.tool("sound" if kind == "speaker" else "mic", "Mute", self.mute)
        self.s = QSlider(Qt.Orientation.Horizontal)
        self.s.setRange(0, 100)
        self.s.setAccessibleName("Volume" if kind == "speaker" else "Microphone level")
        self.n = label("", "dim", False)
        self.n.setFixedWidth(46)
        self.n.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.s.valueChanged.connect(self.moved)
        kit.fill(QHBoxLayout(self), self.b, self.s, self.n, gap=8)
        self.muted = False

    def look(self, then: Optional[Callable[[Any], Any]] = None) -> None:
        later(lambda: level(self.kind), lambda d: (self.got(d), then(d) if then else None), self)

    def got(self, d: Any) -> None:
        bad = isinstance(d, Exception)
        self.s.setEnabled(not bad)
        self.b.setEnabled(not bad)
        if bad:
            self.n.setText("none")
            return
        self.muted = d["muted"]
        if not self.s.isSliderDown():
            self.s.blockSignals(True)
            self.s.setValue(d["volume"])
            self.s.blockSignals(False)
        self.n.setText("off" if self.muted else f"{d['volume']}%")
        if self.kind == "speaker":
            self.b.setIcon(QIcon(kit.icon("mute" if self.muted else "sound")))

    def moved(self, n: int) -> None:
        """Only the newest wish counts: a slow PC isn't asked for every step on the way."""
        self.n.setText(f"{n}%")
        self.want = n
        if not self.busy:
            self.busy = True
            self._next()

    def _next(self, _x: Any = None) -> None:
        if self.want < 0:
            self.busy = False
            return
        n, self.want = self.want, -1
        later(lambda: set_level(n, self.kind), self._next, self)

    def mute(self) -> None:
        from . import pcsound
        later(lambda: run("wpctl", "set-mute", pcsound.AT[self.kind], "toggle", timeout=5), lambda _x: self.look(), self)


class Sound(Page):
    TITLE, SUB = "Sound", "Where it comes out, and which microphone is heard."

    def make(self) -> None:
        self.out, self.mic = Volume(), Volume("mic")
        self.outs, self.mics = QVBoxLayout(), QVBoxLayout()
        for v in (self.outs, self.mics):
            v.setSpacing(2)
        kit.fill(self.v, card(label("Speakers", "s"), self.out, line(), self.outs, row(None, button("Play a test sound", lambda: self.test("speaker")))), self.words,
                 card(label("Microphone", "s"), self.mic, line(), self.mics, row(None, button("Test the microphone", lambda: self.test("mic")))), None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)

    def shown(self) -> None:
        from . import pcsound
        self.out.look()
        self.mic.look()
        for kind, box in (("speaker", self.outs), ("mic", self.mics)):
            later(lambda kind=kind: pcsound.sockets(sh, kind), lambda L, kind=kind, box=box: self.got(L, kind, box), self)

    def got(self, L: Any, kind: str, box: Any) -> None:
        clear(box)
        if isinstance(L, Exception) or not L:
            box.addWidget(label("The sound service isn't answering." if isinstance(L, Exception) else "This PC has no way out for sound." if kind == "speaker" else "No microphone is connected.", "faint"))
            return
        for x in L:
            box.addWidget(pick(x["name"], x["on"], lambda x=x: self.use(kind, x), "nothing is plugged in" if x["there"] is False else "", "sound" if kind == "speaker" else "mic"))

    def use(self, kind: str, x: Dict[str, Any]) -> None:
        from . import pcsound
        later(lambda: pcsound.pick(sh, kind, x["id"]), lambda r: (self.say(r if isinstance(r, Exception) else ""), self.shown()), self)

    def test(self, kind: str) -> None:
        from . import pcsound
        self.say("Playing two notes." if kind == "speaker" else "Say something. It listens for four seconds and keeps nothing.")

        def go() -> Any:
            on = next((x for x in pcsound.sockets(sh, kind) if x["on"]), None)
            if on is None:
                raise pcsound.Gone("Nothing is picked yet.")
            return pcsound.test(sh, kind, on["id"])
        later(go, lambda r: self.say(r if isinstance(r, Exception) else r["text"], "dim" if isinstance(r, Exception) or r.get("heard", True) else "amber"), self)


# ---- screen ----------------------------------------------------------------------------------------------------------------------------------------------
def outputs() -> List[Dict[str, Any]]:
    r = run("wlr-randr", "--json", timeout=8)
    L = json.loads(r.stdout or "[]")
    out = []
    for o in L if isinstance(L, list) else []:
        now = next((m for m in o.get("modes") or [] if m.get("current")), {})
        sizes = list(dict.fromkeys(f"{m['width']}x{m['height']}" for m in sorted(o.get("modes") or [], key=lambda m: (-m["width"] * m["height"], -float(m.get("refresh") or 0)))))
        out.append({"id": o["name"], "name": " ".join(x for x in (o.get("make"), o.get("model")) if x and x.lower() not in ("unknown", "(null)")) or o["name"], "on": bool(o.get("enabled")), "mode": f"{now.get('width', 0)}x{now.get('height', 0)}",
                    "sizes": sizes, "scale": round(float(o.get("scale") or 1), 2), "turn": o.get("transform") or "normal"})
    return out


def light() -> Optional[int]:
    """The built-in screen's brightness in percent, None on a PC without one."""
    for d in sorted(Path("/sys/class/backlight").glob("*")):
        try:
            return round(100 * int((d / "brightness").read_text()) / int((d / "max_brightness").read_text()))
        except (OSError, ValueError, ZeroDivisionError):
            continue
    return None


def idle_now() -> Tuple[int, int]:
    x = _words(mine("idle")).split()
    return (int(x[0]), int(x[1])) if len(x) == 2 and all(y.isdigit() for y in x) else (900, 0)


class Light(QWidget):
    def __init__(self) -> None:
        super().__init__()
        i = QLabel()
        i.setPixmap(kit.icon("sun"))
        i.setFixedWidth(38)
        i.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.s = QSlider(Qt.Orientation.Horizontal)
        self.s.setRange(5, 100)
        self.s.setAccessibleName("Brightness")
        self.n = label("", "dim", False)
        self.n.setFixedWidth(46)
        self.n.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        kit.fill(QHBoxLayout(self), i, self.s, self.n, gap=8)
        self.s.valueChanged.connect(lambda n: (self.n.setText(f"{n}%"), QProcess.startDetached("brightnessctl", ["-q", "set", f"{n}%"])))

    def look(self) -> bool:
        n = light()
        if n is not None:
            self.s.blockSignals(True)
            self.s.setValue(n)
            self.s.blockSignals(False)
            self.n.setText(f"{n}%")
        self.setVisible(n is not None)
        return n is not None


class Screen(Page):
    TITLE, SUB = "Screen", "Size, sharpness and when it switches off."

    def make(self) -> None:
        self.box = QVBoxLayout()
        self.box.setSpacing(14)
        self.light = Light()
        self.lightcard = card(label("Brightness", "s"), self.light)
        self.ask = card(label("Does the screen look right?", "s"), label("", "dim"), row(None, button("Go back", lambda: self.keep(False)), button("Keep it", lambda: self.keep(True), "go")))
        self.ask.hide()
        off, lock = idle_now()
        mins = [("1 minute", 60), ("5 minutes", 300), ("10 minutes", 600), ("15 minutes", 900), ("30 minutes", 1800), ("1 hour", 3600), ("Never", 0)]
        self.off = options(mins, off, lambda _n: self.idle(), "Switch the screen off after")
        self.lock = options(mins, lock, lambda _n: self.idle(), "Lock the PC after")
        kit.fill(self.v, self.ask, self.box, self.words, self.lightcard, card(label("When nobody is there", "s"), row(wide(label("Switch the screen off after")), self.off), *([] if (read_json(INSTALL, {}) or {}).get("live") else [row(wide(label("Ask for the password after")), self.lock)])), None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.was: Dict[str, Any] = {}
        self.left = 0
        self.t = QTimer(self)
        self.t.timeout.connect(self.tick)

    def shown(self) -> None:
        self.lightcard.setVisible(self.light.look())
        later(outputs, self.got, self)

    def got(self, L: Any) -> None:
        clear(self.box)
        if isinstance(L, Exception) or not L:
            self.box.addWidget(card(label("This screen's sizes can't be read right now.", "dim")))
            return
        for o in L:
            sizes = [(s.replace("x", " x "), s) for s in o["sizes"]][:24] or [(o["mode"], o["mode"])]
            scales = sorted({1.0, 1.25, 1.5, 1.75, 2.0, o["scale"]})
            self.box.addWidget(card(label(o["name"], "s"), row(wide(label("Size of the picture")), options(sizes, o["mode"], lambda v, o=o: self.set(o, mode=v), "Size of the picture")),
                                    row(wide(label("Size of words and windows")), options([(f"{round(x * 100)}%", x) for x in scales], o["scale"], lambda v, o=o: self.set(o, scale=v), "Size of words and windows")),
                                    row(wide(label("Turned")), options([("Not turned", "normal"), ("A quarter to the right", "90"), ("Upside down", "180"), ("A quarter to the left", "270")], o["turn"], lambda v, o=o: self.set(o, turn=v), "Turned"))))

    def set(self, o: Dict[str, Any], **kw: Any) -> None:
        """Tried first: without a yes within 15 seconds it goes back, because a wrong size can leave a screen black."""
        now = {"mode": o["mode"], "scale": o["scale"], "turn": o["turn"]}
        if not self.was:
            self.was = {"id": o["id"], **now}
        self.new = {**now, **kw}
        self.left = 15
        later(lambda: self.put(o["id"], self.new), lambda r: (self.say(r if isinstance(r, Exception) else r, "red"), self.shown()), self)
        self.ask.show()
        self.t.start(1000)
        self.tick(False)

    @staticmethod
    def put(name: str, x: Dict[str, Any]) -> str:
        r = run("wlr-randr", "--output", name, "--mode", x["mode"], "--scale", x["scale"], "--transform", x["turn"], timeout=10)
        return "" if not r.returncode else "The screen can't show that."

    def tick(self, one: bool = True) -> None:
        self.left -= one
        self.ask.findChildren(QLabel)[1].setText(f"It goes back by itself in {self.left} seconds.")
        if self.left <= 0:
            self.keep(False)

    def keep(self, yes: bool) -> None:
        self.t.stop()
        self.ask.hide()
        was, self.was = self.was, {}
        if yes and was:
            f = mine("screens.json")
            d = read_json(f, {})
            write_json(f, {**(d if isinstance(d, dict) else {}), was["id"]: self.new})         # put back at every login (desk.screens)
        elif was:
            later(lambda: self.put(was["id"], was), lambda _r: self.shown(), self)

    def idle(self) -> None:
        write_text(mine("idle"), f"{self.off.currentData()} {self.lock.currentData()}\n")
        QProcess.startDetached("systemctl", ["--user", "restart", "stumf-os-idle.service"])


# ---- time ------------------------------------------------------------------------------------------------------------------------------------------------
def zones(at: Path = Path("/usr/share/zoneinfo")) -> List[str]:
    for f in ("tzdata.zi", "zone1970.tab", "zone.tab"):
        t = _words(at / f)
        L = re.findall(r"(?m)^[ZL] (?:\S+ )?((?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)/\S+)", t) if f.endswith("zi") else re.findall(r"(?m)^[A-Z][^\t]*\t[^\t]+\t(\S+)", t)
        if L:
            return sorted(set(L) | {"UTC"})
    return ["UTC"]


def zone_now() -> str:
    return os.path.realpath("/etc/localtime").split("/zoneinfo/", 1)[-1] if os.path.exists("/etc/localtime") else "UTC"


def nice(z: str) -> str:
    a = z.removeprefix("Etc/").replace("_", " ").split("/")
    return a[-1] + (f" ({', '.join(reversed(a[:-1]))})" if len(a) > 1 else "")


def set_zone(z: str) -> str:
    r = daemon.ask("run", argv=["timedatectl", "set-timezone", z], who="owner", timeout=30)
    return "" if r.get("ok") else str(r.get("error") or r.get("err") or "The time zone couldn't be changed.").strip()


class Time(Page):
    TITLE, SUB = "Time zone", "The clock sets itself over the internet. It only has to know where you are."

    def make(self) -> None:
        self.now, self.where = label("", "h"), label("", "dim")
        self.q = QLineEdit()
        self.q.setPlaceholderText("Find a city")
        self.q.setAccessibleName("Find a city")
        self.L = QListWidget()
        self.L.setAccessibleName("Cities")
        self.L.setMinimumHeight(230)
        self.L.itemActivated.connect(lambda _i: self.use())
        self.q.textChanged.connect(self.find)
        self.q.returnPressed.connect(self.use)
        kit.fill(self.v, card(row(column(self.now, self.where), button("Find where I am", self.here), grow=0)), self.words, self.q, self.L, row(None, button("Use this one", self.use, "go")), None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.all: List[str] = []

    def shown(self) -> None:
        time.tzset()
        self.now.setText(time.strftime("%-I:%M %p"))
        self.where.setText(f"{time.strftime('%A, %B %-d')}, {nice(zone_now())}")
        if not self.all:
            self.all = zones()
            self.find("")

    def find(self, t: str) -> None:
        words = t.lower().split()
        self.L.clear()
        hits = [z for z in self.all if all(w in z.lower().replace("_", " ") for w in words)]
        for z in sorted(hits, key=lambda z: nice(z)) if words else hits:
            self.L.addItem(nice(z))
            self.L.item(self.L.count() - 1).setData(Qt.ItemDataRole.UserRole, z)
        at = hits.index(zone_now()) if not words and zone_now() in hits else 0
        if self.L.count():
            self.L.setCurrentRow(at)
            self.L.scrollToItem(self.L.item(at), QListWidget.ScrollHint.PositionAtCenter)

    def use(self, z: str = "") -> None:
        i = self.L.currentItem()
        z = z or (i.data(Qt.ItemDataRole.UserRole) if i else "")
        if z:
            later(lambda: set_zone(z), lambda why: (self.say(why or f"The clock shows the time of {nice(z)}.", "red" if why else "good"), self.shown()), self)

    def here(self) -> None:
        from . import live
        self.say("Asking the network where this is.")
        later(live.network_zone, lambda z: self.use(z) if isinstance(z, str) and z else self.say("The network doesn't say where this is. Pick your city below.", "amber"), self)


# ---- updates ---------------------------------------------------------------------------------------------------------------------------------------------
class Updates(Page):
    TITLE, SUB = "Updates", "The system and your apps."

    def make(self) -> None:
        self.live = bool((read_json(INSTALL, {}) or {}).get("live"))
        self.head, self.more = label("", "s"), label("", "dim")
        self.b1, self.b2 = button("Look now", self.look, pic="again"), button("Install now", self.install, "go")
        self.a1 = label("Your apps from Flathub", "s")
        self.a2 = label("Press the button to look for newer versions and put them in.", "dim")
        self.ab = button("Update my apps", self.apps)
        kit.fill(self.v, card(self.head, self.more, row(None, self.b1, self.b2)), self.words, card(self.a1, self.a2, row(None, self.ab)), None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)

    def shown(self) -> None:
        if self.live:
            self.head.setText("Started from a USB stick")
            self.more.setText("The system on a stick doesn't update itself. A newer one comes as a new file for the stick.")
            self.b1.hide()
            self.b2.hide()
            return
        self.head.setText("Looking")
        later(lambda: daemon.ask("status", timeout=30), self.got, self)

    def got(self, d: Any) -> None:
        if isinstance(d, Exception) or d.get("error") or not d.get("os"):
            self.head.setText("The update service isn't answering right now")
            return
        n, auto = int((d.get("fedora") or {}).get("count") or 0), bool((d.get("settings") or {}).get("auto_os", True))
        self.b2.setVisible(bool(n) and not d.get("restart") and not d.get("busy"))
        self.head.setText("Restart to use the new system" if d.get("restart") else str(d["busy"]) if d.get("busy") else f"{n} update{'s are' if n != 1 else ' is'} waiting" if n else "The system is up to date")
        self.more.setText(f"STUMF OS {d['os'].get('stumf_os', '')}, on Fedora {d['os'].get('fedora', '')}. " + ("Updates get ready by themselves and are used from the next start." if auto else "Updates wait for you."))

    def look(self) -> None:
        self.say("Looking for updates. This can take a minute.")
        later(lambda: daemon.ask("look", timeout=60), lambda d: (self.say("" if not isinstance(d, Exception) and d.get("ok") else str(getattr(d, "get", lambda *_: "")("error") or "It couldn't look right now."), "amber"), QTimer.singleShot(20000, self.shown)), self)

    def install(self) -> None:
        self.say("The new system is made beside this one, so you can go on working. It's used from the next start.", "good")
        later(lambda: daemon.ask("update-os", timeout=60), lambda _d: QTimer.singleShot(4000, self.shown), self)

    def apps(self) -> None:
        from . import store
        self.ab.setEnabled(False)
        self.a2.setText("Looking for newer versions.")

        def done(r: Any) -> None:
            self.ab.setEnabled(True)
            self.a2.setText(str(r) if isinstance(r, str) else "That didn't work. Is this PC on the internet?")
        later(store.update_all, done, self)


# ---- sharing power ---------------------------------------------------------------------------------------------------------------------------------------
def rules() -> QFrame:
    """What is shared, in plain words. The same on the first start and in Settings."""
    def one(pic: str, head: str, t: str, color: str = kit.AMBER) -> QHBoxLayout:
        i = QLabel()
        i.setPixmap(kit.icon(pic, color, 24))
        i.setAlignment(Qt.AlignmentFlag.AlignTop)
        return row(i, column(label(head, "s"), label(t, "dim"), gap=2), gap=16, grow=1)
    c = card(one("clock", "Nobody at the PC: all of its power", "After 5 minutes without a key or the mouse, and while no film or music plays."),
             one("person", "Somebody at the PC: 30%", "The other 70% is always yours, and your programs come first."),
             one("pause", "Nothing at all", "On battery, when the PC gets too warm, when memory is short, or when you press Pause."),
             one("lock", "Never your things", "Only questions for the AI on this PC come in. Your files, your screen and what you type stay here.", kit.CYAN), gap=16)
    return c


class Code(QFrame):
    """The code that connects this PC to the STUMF that gets its power."""

    def __init__(self, big: bool = False) -> None:
        super().__init__()
        self.setObjectName("card")
        self.code = label("", wrap=False)
        self.code.setStyleSheet(f'font-family: "JetBrains Mono", "Noto Sans Mono", monospace; font-size: {40 if big else 28}px; font-weight: 600; color: {kit.CYAN}; letter-spacing: 1px;')
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.t = label("", "dim")
        self.new = button("Make a new code", lambda: self.ask(True), pic="again")
        kit.fill(QVBoxLayout(self), label("The code for this PC", "s"), self.code, self.t, row(self.new, None), gap=10, margin=20)
        self.until, self.busy = 0.0, False
        self.show_({"code": "", "until": 0, "why": "Making a code."})
        self.timer = kit.every(5000, self.tick, self)

    def ask(self, new: bool = False) -> None:
        if not self.busy:
            self.busy = True
            later(lambda: power.code(new), self.show_, self)

    def show_(self, d: Any) -> None:
        self.busy = False
        d = d if isinstance(d, dict) else {"code": "", "until": 0, "why": str(d)}
        self.until = d["until"]
        self.code.setText(d["code"])
        self.code.setAccessibleName("The code: " + " ".join(d["code"]))
        self.code.setVisible(bool(d["code"]))
        self.t.setText("In STUMF, open Devices, press Add a PC and type this code." + (f" It works once, until {power.clock(self.until)}." if self.until else " It works once, for half an hour.") if d["code"] else d["why"] or "No code could be made. Is this PC on the internet?")
        self.new.setText("Make a new code" if d["code"] else "Try again")

    def tick(self) -> None:
        if self.isVisible() and (not self.code.text() or self.until and time.time() > self.until):
            self.ask(bool(self.code.text()))


class Sharing(Page):
    TITLE, SUB = "Sharing power", "This PC lends the power it doesn't need. You decide, any time."

    def make(self) -> None:
        self.g = Gauge(200, 12)
        self.head, self.more, self.who = label("", "s"), label("", "dim"), label("", "dim")
        self.on = button("Turn sharing on again", lambda: self.do(power.resume), "go")
        self.offs = [button("Pause for an hour", lambda: self.do(lambda: power.pause(1)), pic="pause"), button("Until the next start", lambda: self.do(lambda: power.pause("start"))), button("Until I turn it on", lambda: self.do(lambda: power.pause("always")))]
        self.code = Code()
        self.last = button("End it for good", self.end, "red")
        self.lastly = card(label("Stop sharing for good", "s"), label("The connection is taken apart and the AI's file goes off this PC. Starting again takes a new code from its owner.", "dim"), row(None, self.last))
        kit.fill(self.v, card(row(self.head, None, self.g), self.more, self.who, row(*self.offs, self.on, None, gap=10)), self.words, self.code, rules(), self.lastly, None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.t = kit.every(4000, lambda: self.isVisible() and self.shown(), self)

    def shown(self) -> None:
        later(power.now, self.got, self)

    def got(self, d: Any) -> None:
        if isinstance(d, Exception):
            return self.say(d)
        paused = d["why"] == "paused"
        self.head.setText(power.short(d))
        self.more.setText(power.words(d))
        self.g.show_(d["percent"], paused)
        self.g.setVisible(d["here"])
        self.who.setText((f"Who gets it: {d['who'] or 'the owner of this code'}." + (f" {d['jobs']} job{'s' if d['jobs'] != 1 else ''} done so far." if d["jobs"] else "")) if d["paired"] else "")
        self.who.setVisible(d["paired"])
        self.lastly.setVisible(d["paired"])
        for b in self.offs:
            b.setVisible(d["paired"] and not paused)
        self.on.setVisible(paused)
        if self.code.isHidden() == (not d["paired"]):
            self.code.setVisible(not d["paired"])
        if not d["paired"] and not self.code.code.text():
            self.code.ask()

    def end(self) -> None:
        """Two presses, because it can't be taken back here."""
        if self.last.text() == "End it for good":
            self.last.setText("Really end it?")
            QTimer.singleShot(6000, self, lambda: self.last.setText("End it for good"))
            return
        self.last.setText("End it for good")
        self.do(power.stop)

    def do(self, f: Callable[[], str]) -> None:
        later(f, lambda t: (self.say(t, "good"), self.shown()), self)


# ---- this PC ---------------------------------------------------------------------------------------------------------------------------------------------
class About(Page):
    TITLE, SUB = "This PC", ""

    def make(self) -> None:
        self.line = label("", "s")
        self.g = QGridLayout()
        self.g.setHorizontalSpacing(26)
        self.g.setVerticalSpacing(9)
        self.g.setColumnStretch(1, 1)
        self.sure = card(label("Show your STUMF on this PC?", "s"), label("This PC then belongs to you: it shows your whole STUMF, signed in to your own network, and stops being a plain Linux. You need your phone and your passcode.", "dim"),
                         row(None, button("No", lambda: self.sure.hide()), button("Yes, connect", self.mine, "go")))
        self.sure.hide()
        kit.fill(self.v, card(self.line, self.g), card(label("Is this PC yours?", "s"), label("If you have a STUMF of your own at home, this PC can show it instead of this desktop.", "dim"), row(None, button("This PC is mine", lambda: (self.sure.show(), self.sure.setFocus())))),
                 self.sure, self.words, None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)

    def shown(self) -> None:
        later(device.read, self.got, self)

    def got(self, d: Any) -> None:
        if isinstance(d, Exception):
            return self.say(d)
        clear(self.g)
        self.line.setText(device.GOOD_FOR[device.tier(d)])
        v = read_json("/usr/lib/stumf-os/deployment.json", {}) or {}
        for n, (a, b) in enumerate([*device.facts(d), ("System", f"STUMF OS {v.get('stumf_os', '')} ({v.get('version', 'not installed')})")]):
            self.g.addWidget(label(a, "dim", False), n, 0)
            self.g.addWidget(label(b), n, 1)

    def mine(self) -> None:
        self.sure.hide()
        self.say("The window for that opens in a moment.")
        QProcess.startDetached("/usr/bin/stumf-os", ["open", "stumf-home"])


# ---- what is running -------------------------------------------------------------------------------------------------------------------------------------
def running(root: Path = Path("/proc")) -> List[Dict[str, Any]]:
    """The owner's own programs, put together by name, the biggest first."""
    me, by = os.getuid(), {}  # type: Tuple[int, Dict[str, Dict[str, Any]]]
    page = os.sysconf("SC_PAGE_SIZE")
    for d in root.glob("[0-9]*"):
        try:
            if d.stat().st_uid != me:
                continue
            name = os.path.basename(os.readlink(d / "exe")).removesuffix(" (deleted)")
            mb = int((d / "statm").read_text().split()[1]) - int((d / "statm").read_text().split()[2])
        except (OSError, ValueError, IndexError):
            continue
        x = by.setdefault(name, {"name": name, "mb": 0.0, "pids": []})
        x["mb"] += mb * page / 1048576
        x["pids"].append(int(d.name))
    return sorted(by.values(), key=lambda x: -x["mb"])


KEEP = re.compile(r"^(labwc|systemd|dbus|pipewire|wireplumber|python3|swayidle|Xwayland|at-spi|bash|sh|greetd|gvfs|xdg-|flatpak-session|dconf|p11-kit|\(sd)", re.I)


class Running(Page):
    TITLE, SUB = "Running programs", "What uses the memory. End one that doesn't answer any more."

    def make(self) -> None:
        self.mem = label("", "s")
        self.box = QVBoxLayout()
        self.box.setSpacing(4)
        kit.fill(self.v, card(self.mem, self.box, gap=10), self.words, None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)
        self.t = kit.every(5000, lambda: self.isVisible() and self.shown(), self)

    def shown(self) -> None:
        from .common import memory
        later(lambda: (memory(), running()), self.got, self)

    def got(self, d: Any) -> None:
        if isinstance(d, Exception):
            return self.say(d)
        m, L = d
        self.mem.setText(f"{m['used'] / 1024:.1f} of {device.gb(m['total'])} of memory is in use")
        clear(self.box)
        # the brackets: a program without a window of its own that belongs to the desktop isn't shown
        for x in [x for x in L if not KEEP.match(x["name"]) and x["mb"] >= 3][:14] or [None]:
            self.box.addLayout(row(wide(label(_called(x["name"]), wrap=False)), label(f"{x['mb']:.0f} MB", "dim", False), button("End", lambda x=x: self.end(x), "", tells=f"End {_called(x['name'])}"))) if x else self.box.addWidget(label("No program of yours is open.", "dim"))

    def end(self, x: Dict[str, Any]) -> None:
        for p in x["pids"]:
            try:
                os.kill(p, signal.SIGTERM)
            except OSError:
                pass
        self.say(f"{_called(x['name'])} was asked to end.")
        QTimer.singleShot(1500, self.shown)


def _called(exe: str) -> str:
    return {"chromium-browser": "Browser", "chromium": "Browser", "foot": "Terminal", "pcmanfm-qt": "Files", "featherpad": "Notes", "lximage-qt": "Pictures", "mpv": "Videos and music", "llama-server": "The AI on this PC"}.get(exe, exe[:1].upper() + exe[1:])


# ---- the picture behind ----------------------------------------------------------------------------------------------------------------------------------
class Background(Page):
    TITLE, SUB = "Background", "The picture behind your windows."
    changed: Callable[[], Any] = staticmethod(lambda: None)

    def make(self) -> None:
        self.g = QGridLayout()
        self.g.setSpacing(14)
        self.bs = {}
        for n, (k, s) in enumerate(kit.SCENES.items()):
            b = QPushButton(s["name"])
            b.setObjectName("row")
            b.setCheckable(True)
            b.setIcon(QIcon(QPixmap.fromImage(kit.scene(k, 440, 248))))
            b.setIconSize(QPixmap(220, 124).size())
            b.setMinimumHeight(146)
            b.clicked.connect(lambda _=False, k=k: self.use(k))
            self.g.addWidget(b, n // 2, n % 2)
            self.bs[k] = b
        kit.fill(self.v, card(self.g), row(None, button("Use a picture of mine", self.own, pic="picture")), self.words, None, gap=14)
        self.v.setContentsMargins(2, 0, 14, 10)

    def shown(self) -> None:
        now = background()
        for k, b in self.bs.items():
            b.setChecked(k == now)
            b.setText(kit.SCENES[k]["name"] + ("\nIn use" if k == now else ""))

    def use(self, k: str) -> None:
        write_text(mine("background"), k + "\n")
        self.shown()
        Background.changed()

    def own(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Pick a picture", str(Path.home()), "Pictures (*.jpg *.jpeg *.png *.webp *.bmp)")
        if f:
            if QPixmap(f).isNull():
                return self.say("That picture can't be opened.", "red")
            self.use(f)


def background() -> str:
    return _words(mine("background")).strip() or "night"


PAGES = (("sharing", "bolt", Sharing), ("wifi", "wifi", Wifi), ("sound", "sound", Sound), ("screen", "screen", Screen), ("background", "picture", Background), ("time", "clock", Time), ("updates", "again", Updates), ("running", "list", Running), ("about", "chip", About))
