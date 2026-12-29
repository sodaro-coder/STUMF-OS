"""The programs on this PC, from their .desktop files, and how to start them. Used by the menu, STUMF's PC tools and the plain desktop.
(STUMF's own desktop reads the same list through `stumf-os apps`.)"""
from __future__ import annotations

import configparser
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .common import INSTALL, read_json

SKIP = re.compile(r"^(labwc|foot(client|-server)|org\.freedesktop\.|xdg-|qt.*settings|lxqt-|pcmanfm-qt-desktop|cups|chromium-browser-privacy|qterminal)", re.I)
NAMES = {"foot": "Terminal", "lximage-qt": "Pictures", "featherpad": "Notes", "pcmanfm-qt": "File manager", "chromium-browser": "Chromium", "mpv": "Videos and music"}     # what they are, for programs with a name of their own
BROWSERS = ("google-chrome", "com.google.Chrome", "chromium-browser", "org.chromium.Chromium", "brave-browser", "microsoft-edge", "org.mozilla.firefox", "firefox")
GROUPS = (("Internet", ("Network", "WebBrowser", "Email", "Chat")), ("Create", ("Graphics", "AudioVideo", "Audio", "Video", "Photography")),
          ("Office", ("Office", "TextEditor", "Viewer")), ("Games", ("Game",)), ("Code", ("Development", "TerminalEmulator")),
          ("System", ("System", "Settings", "Utility", "FileManager")))


def folders() -> List[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    dirs = [home, home / "flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    dirs += [Path(x) for x in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if x]
    out: List[Path] = []
    for d in dirs:
        if d / "applications" not in out:
            out.append(d / "applications")
    return out


def read(f: Path) -> Optional[Dict[str, Any]]:
    c = configparser.RawConfigParser(strict=False, interpolation=None)
    c.optionxform = str                                             # type: ignore[assignment,method-assign]
    try:
        c.read_string(f.read_text(encoding="utf-8", errors="replace"))
        e = c["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return None
    if e.get("Type", "Application") != "Application" or not e.get("Exec") or e.get("Name") is None:
        return None
    t = (e.get("TryExec") or "").strip()
    if t and not shutil.which(t):
        return None
    cats = [x for x in (e.get("Categories") or "").split(";") if x]
    return {"id": f.stem, "name": NAMES.get(f.stem, e["Name"]), "about": e.get("Comment") or e.get("GenericName") or "", "icon": e.get("Icon") or "", "exec": e["Exec"],
            "terminal": e.get("Terminal", "false").lower() == "true", "hidden": e.get("NoDisplay", "false").lower() == "true" or e.get("Hidden", "false").lower() == "true",
            "wm": e.get("StartupWMClass") or "", "file": str(f), "dir": e.get("Path") or "",
            "group": next((g for g, k in GROUPS if any(x in cats for x in k)), "System"), "words": (e.get("Keywords") or "").replace(";", " ")}


STICK_ONLY = ("stumf-install-pc", "stumf-safe-copy", "stumf-home")               # they work on the PC the stick was put into, or from it


def _can_install() -> bool:
    from . import live
    return live.released()


def listing(hidden: bool = False) -> List[Dict[str, Any]]:
    seen: Dict[str, Dict[str, Any]] = {}
    from . import device
    live, laptop = os.path.isdir("/run/initramfs/live/LiveOS"), bool((read_json(INSTALL, {}) or {}).get("whole"))
    guest = device.state()["mode"] == "guest"                                     # somebody else's PC: what is about the owner's STUMF isn't in his way (it's in Settings, This PC)
    for d in folders():
        if d.is_dir():
            for f in sorted(d.rglob("*.desktop")):
                if f.stem not in seen and (live or f.stem not in STICK_ONLY or f.stem == "stumf-home" and laptop):
                    a = read(f)
                    if a and f.stem == "stumf-install-pc" and not _can_install():
                        a.update(name="Install STUMF OS (needs the other file)", about="This stick's file is only for trying. The file that installs is on the releases page: docs/USB.md says which.")
                    if a:
                        a["hidden"] = a["hidden"] or guest and f.stem in ("stumf-home", "stumf-safe-copy")
                        seen[f.stem] = a
    return sorted((a for a in seen.values() if hidden or not (a["hidden"] or SKIP.match(a["id"]))), key=lambda a: a["name"].lower())


def find(q: str) -> Optional[Dict[str, Any]]:
    """The app somebody means: "browser", "chrome", "files", an exact id, or the closest name."""
    q = q.strip().lower()
    L = listing(hidden=True)
    if q in ("browser", "the browser", "web", "internet", "web browser"):
        by = {a["id"].lower(): a for a in L}
        return next((by[b.lower()] for b in BROWSERS if b.lower() in by), None)
    if q in ("terminal", "console", "command line"):
        q = "foot"
    if q in ("files", "file manager"):
        q = "pcmanfm-qt"

    def score(a: Dict[str, Any]) -> int:
        n, i = a["name"].lower(), a["id"].lower()
        return (100 if q in (n, i) else 80 if n.startswith(q) or i.startswith(q) else 60 if q in n.split() else 40 if q in n or q in i
                else 20 if q in (a["words"] + " " + a["about"]).lower() else 0) - (15 if a["hidden"] else 0)
    best = max(L, key=score, default=None)
    return best if best and score(best) >= 20 else None


def command(a: Dict[str, Any], files: Optional[List[str]] = None) -> List[str]:
    """The Exec line as a list of words. No shell is involved, so a file name can never become a command."""
    out: List[str] = []
    for w in shlex.split(a["exec"]):
        if w in ("%f", "%u"):
            out += (files or [])[:1]
        elif w in ("%F", "%U"):
            out += files or []
        elif w == "%i":
            out += ["--icon", a["icon"]] if a["icon"] else []
        elif w == "%c":
            out.append(a["name"])
        elif w == "%k":
            out.append(a["file"])
        elif re.fullmatch(r"%[a-zA-Z]", w):
            continue
        else:
            out.append(w.replace("%%", "%"))
    return ["foot", *out] if a["terminal"] else out


def start(a: Dict[str, Any], files: Optional[List[str]] = None) -> None:
    """In its own unit: one app that eats memory or crashes takes nothing else with it."""
    cmd = command(a, files)
    if a["id"] in BROWSERS and not a["id"].startswith("chromium"):       # (Chromium's own settings file does this, see image/build.sh)
        subprocess.run(["busctl", "--user", "set-property", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status", "IsEnabled", "b", "true"], capture_output=True, timeout=5)
    if cmd and os.path.basename(cmd[0]) == "flatpak":                  # programs from Flathub keep their own look and their own Open window: only what came with the system wears STUMF's colors
        cmd = ["env", "-u", "QT_QPA_PLATFORMTHEME", *cmd]
    unit = "app-" + re.sub(r"[^A-Za-z0-9]", "_", a["id"])[:60] + f"-{os.getpid()}"
    if shutil.which("systemd-run") and os.environ.get("XDG_RUNTIME_DIR"):
        r = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--slice=app.slice", f"--unit={unit}", f"--description={a['name']}",
                            *([f"--working-directory={a['dir']}"] if a["dir"] and os.path.isdir(a["dir"]) else [f"--working-directory={Path.home()}"]), "--", *cmd],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def menu_xml() -> str:
    from xml.sax.saxutils import quoteattr as q
    out = ["<openbox_pipe_menu>"]
    for g, _ in GROUPS:
        L = [a for a in listing() if a["group"] == g]
        if L:
            out.append(f"<menu id={q('g-' + g)} label={q(g)}>")
            out += [f'<item label={q(a["name"])}><action name="Execute" command={q("stumf-os open " + shlex.quote(a["id"]))}/></item>' for a in L]
            out.append("</menu>")
    return "".join(out + ["</openbox_pipe_menu>"])
