"""Where the link word is typed: the first start and the guest desktop's Settings show it. The work is done by lend.py's service, which this only asks.

    page(parent, done, live)     a widget; done() is called once the word is taken: from then on the PC links itself in the background, nobody waits for it"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

from . import kit, lend_core as core, power
from .kit import button, label, later, row

from PySide6.QtWidgets import QCheckBox, QFrame, QLineEdit, QVBoxLayout, QWidget


def check(t: Any) -> Tuple[bool, str]:
    """What to say about a word that is being typed. -> (is it one, words)"""
    s = core.signs(t)
    bad = next((c for c in s if c not in core.SIGNS), "")
    if not s:
        return False, "12 letters and numbers. Your STUMF shows them: Devices, Add a PC."
    if bad:
        return False, "A link word never has a U in it. Is it a V?" if bad == "U" else f"A link word never has \u201c{bad}\u201d in it."
    n = 12 - len(s)
    return not n, "That's all of it." if not n else f"{n} more." if n > 0 else f"That's {-n} too many."


class Field(QLineEdit):
    """Shows what is typed as XXXX-XXXX-XXXX, however it's typed. A whole link line can be pasted."""

    def __init__(self, changed: Callable[[], Any]):
        super().__init__()
        self.changed, self.them = changed, ""
        self.setPlaceholderText("XXXX-XXXX-XXXX")
        self.setAccessibleName("The link word")
        self.setMaxLength(300)
        self.textEdited.connect(self.typed)

    def typed(self, t: str) -> None:
        word, them = core.read_line(t)
        self.them = them
        at = len(core.signs(t[:self.cursorPosition()]))
        out = core.shown(word or t)
        if out != t:
            self.setText(out)
            self.setCursorPosition(len(out) if word else min(len(out), at + max(0, at - 1) // 4))
        self.changed()

    def line(self) -> str:
        return core.line(self.text(), self.them)


class Word(QFrame):
    def __init__(self, parent: Optional[QWidget], done: Callable[[], Any], live: bool):
        super().__init__(parent)
        self.setObjectName("card")
        self.done, self.live, self.busy = done, live, False
        self.f = Field(self.look)
        self.f.setStyleSheet('QLineEdit { font-family: "JetBrains Mono", "Noto Sans Mono", monospace; font-size: 30px; font-weight: 600; letter-spacing: 2px; padding: 10px 16px; }')
        self.f.returnPressed.connect(self.link)
        self.said = label("", "dim")
        self.keep = QCheckBox("Remember on this stick")
        self.keep.setChecked(True)
        self.more = label("Every other PC started from it as someone else's links itself then, with nothing typed.", "faint")
        for w in (self.keep, self.more):
            w.setVisible(live)
        self.go = button("Link this PC", self.link, "go")
        kit.fill(QVBoxLayout(self), self.f, self.said, self.keep, self.more, row(None, self.go), gap=10, margin=20)
        self.setFocusProxy(self.f)
        self.look()

    def say(self, t: str, name: str = "dim") -> None:
        self.said.setText(t)
        self.said.setObjectName(name)
        self.said.style().unpolish(self.said)
        self.said.style().polish(self.said)

    def look(self) -> None:
        ok, t = check(self.f.text())
        self.say(t, "good" if ok else "amber" if "never" in t or "too many" in t else "dim")
        self.go.setEnabled(ok and not self.busy)

    def link(self) -> None:
        if self.busy or not check(self.f.text())[0]:
            return
        self.busy = True
        self.go.setEnabled(False)
        self.f.setEnabled(False)
        self.say("One moment.")
        line, stick = self.f.line(), self.live and self.keep.isChecked()
        later(lambda: power.link(line, stick), self.linked, self)

    def linked(self, d: Dict[str, Any]) -> None:
        self.busy = False
        self.f.setEnabled(True)
        if isinstance(d, Exception) or not d.get("ok"):
            self.go.setEnabled(True)
            return self.say(str(d if isinstance(d, Exception) else d.get("said") or "That didn't work. Try again."), "red")
        self.f.clear()
        self.look()
        if d.get("said"):                                      # linked, but the stick couldn't remember it
            self.say(d["said"], "amber")
        self.done()


def page(parent: Optional[QWidget], done: Callable[[], Any], live: Optional[bool] = None) -> Word:
    return Word(parent, done, power.on_stick() if live is None else live)
