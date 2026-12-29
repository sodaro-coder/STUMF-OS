"""Where everything of this helper is, how its parts come here, and how Windows knows it: one folder of the person who is signed in, and three entries of theirs in the registry.

    %LOCALAPPDATA%\\STUMF Power
        power.json           the list this version is made of: every part with its address, size and sum
        app-1.0.0            this program with its name, and stumf-pipe
        python-3.13.17       python.org's own files, unchanged
        ai-b1234             llama.cpp's own files, unchanged
        data                 who gets the power, the keys, the AI's model, a small log without any question or answer

A part lies in a folder with its version in the name, so a new one is put beside the old one, tried, and used from the next start; the old one goes then."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import win

NAME = "STUMF Power"
LIST = "https://github.com/sodaro-coder/STUMF-OS/releases/download/power/power.json"
FROM = ("https://github.com/sodaro-coder/STUMF-OS/releases/download/", "https://www.python.org/ftp/python/", "https://github.com/ggml-org/llama.cpp/releases/download/")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + NAME
OWN_KEY = "Software\\" + NAME


def home() -> Path:
    from stumfos.common import HOME
    return HOME


def app() -> Path:
    return Path(__file__).resolve().parents[1]


def exe(at: Optional[Path] = None) -> Path:
    return (at or app()) / f"{NAME}.exe"


def me(*words: str) -> List[str]:
    """How this program starts another one of itself."""
    return [str(exe()), *words] if exe().is_file() else [sys.executable, "-X", "utf8", "-B", str(app() / "start.py"), *words]


# ---- the list ----------------------------------------------------------------------------------------------------------------------------------------
class Wrong(Exception):
    """The list or a file isn't what it should be. Nothing of it is used."""


def look_through(d: Any, test: bool = False) -> Dict[str, Any]:
    """A list that came from the internet: only parts we know, only from the three places they come from, only as folders beside each other."""
    try:
        ok = re.fullmatch(r"\d{1,3}(\.\d{1,4}){2}", d["version"]) and [p["name"] for p in d["parts"]] == ["app", "python", "ai"]
        for p in d["parts"]:
            ok = ok and re.fullmatch(p["name"] + r"-[0-9A-Za-z.]{1,40}", p["folder"]) and ".." not in p["folder"] and re.fullmatch(r"[0-9a-f]{64}", p["sha256"]) and type(p["bytes"]) is int and 0 < p["bytes"] < 2 << 30
            ok = ok and isinstance(p["url"], str) and (p["url"].startswith(FROM) or test and p["url"].startswith("http://127.0.0.1:")) and not re.search(r"[\s\"'?#]|\.\.", p["url"])
    except (KeyError, TypeError):
        ok = None
    if not ok:
        raise Wrong("the list of the newest version isn't one")
    return d


def listed() -> Dict[str, Any]:
    """What this PC has."""
    try:
        return look_through(json.loads((home() / "power.json").read_text(encoding="utf-8")), True)
    except (OSError, ValueError, Wrong):
        return {"version": "0.0.0", "parts": []}


def part(name: str, d: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return next((p for p in (d or listed())["parts"] if p["name"] == name), {})


def newer(a: str, b: str) -> bool:
    return [int(x) for x in a.split(".")] > [int(x) for x in b.split(".")]


# ---- bringing it -------------------------------------------------------------------------------------------------------------------------------------
def open_url(q: Any, timeout: float = 40) -> Any:
    """urlopen. Windows brings the roots of trust for a web address only when one of its own programs first asks for it, so on a fresh PC Python finds none:
    then Windows' own curl asks once, with its own checks, and it's tried again."""
    try:
        return urllib.request.urlopen(q, timeout=timeout)
    except urllib.error.URLError as e:
        if not isinstance(e.reason, ssl.SSLCertVerificationError):
            raise
    subprocess.run([str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/curl.exe"), "-sIL", "-m", "30", "-o", "NUL", getattr(q, "full_url", str(q))], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, creationflags=win.NO_WINDOW if os.name == "nt" else 0)
    return urllib.request.urlopen(q, timeout=timeout)


def newest(address: str = "") -> Dict[str, Any]:
    own = address or os.environ.get("STUMF_POWER_LIST") or ""
    with open_url(urllib.request.Request(own or LIST, headers={"User-Agent": "stumf-power"})) as r:
        try:
            return look_through(json.loads(r.read(100_000)), bool(own))
        except ValueError:
            raise Wrong("the list of the newest version isn't one") from None


def bring(p: Dict[str, Any], go_on: Callable[[], bool] = lambda: True, tell: Callable[[float], Any] = lambda pc: None) -> Path:
    """One part into its folder: size and sum are right before anything is unpacked, and the folder has its name only when it's whole."""
    to = home() / p["folder"]
    if to.is_dir():
        return to
    down = home() / "data" / "down"
    down.mkdir(parents=True, exist_ok=True)
    z, h, n = down / (p["folder"] + ".zip"), hashlib.sha256(), 0
    try:
        with open_url(urllib.request.Request(p["url"], headers={"User-Agent": "stumf-power"})) as r, open(z, "wb") as o:
            while b := r.read(1 << 18):
                n += len(b)
                if n > p["bytes"] or not go_on():
                    break
                o.write(b)
                h.update(b)
                tell(100 * n / p["bytes"])
        if not go_on():
            raise Wrong("it isn't wanted any more")
        if n != p["bytes"] or h.hexdigest() != p["sha256"]:
            raise Wrong(f"what came down isn't the file that was tested ({p['folder']})")
        new = down / p["folder"]
        shutil.rmtree(new, ignore_errors=True)
        with zipfile.ZipFile(z) as a:
            a.extractall(new)
        move(new, to)
    finally:
        z.unlink(missing_ok=True)
    return to


def move(a: Path, b: Path) -> None:
    """The antivirus program looks at new files for a moment, and nothing can be moved then."""
    for again in range(40):
        try:
            return os.replace(a, b)
        except PermissionError:
            if again == 39:
                raise
            time.sleep(.25)


def ai_program() -> str:
    """llama.cpp's server on this PC, or ''."""
    p = part("ai")
    return next((str(x) for x in (home() / p["folder"]).rglob("llama-server.exe")), "") if p else ""


def bring_ai(go_on: Callable[[], bool] = lambda: True) -> str:
    """llama.cpp's program, with Microsoft's C++ runtime beside it: many PCs have that already, a fresh one doesn't, and putting it in for all would take an administrator."""
    bring(part("ai"), go_on)
    x = ai_program()
    if not x:
        raise Wrong("the AI's program isn't in its file")
    for f in (app() / "runtime").glob("*.dll"):
        to = Path(x).with_name(f.name)
        if not to.exists():
            shutil.copyfile(f, to)
    return x


def tidy() -> None:
    """What an earlier version left. Only folders with our own kind of name, only here."""
    keep = {p["folder"] for p in listed()["parts"]}
    if app().name not in keep:                                      # started from somewhere else: nothing is known, so nothing goes
        return
    for x in home().iterdir():
        if re.fullmatch(r"(app|python|ai)-[0-9A-Za-z.]{1,40}", x.name) and x.name not in keep:
            shutil.rmtree(x, ignore_errors=True)
    shutil.rmtree(home() / "data" / "down", ignore_errors=True)


def update(go_on: Callable[[], bool]) -> Optional[Path]:
    """-> the program of a newer version that is here now and works, or None. The AI's program comes later, when the new version asks for it."""
    d = newest()
    if not newer(d["version"], listed()["version"]):
        return None
    for p in d["parts"][1::-1]:                                     # python first, then the app
        bring(p, go_on)
    x = exe(home() / part("app", d)["folder"])
    if subprocess.run([str(x), "check"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, creationflags=win.NO_WINDOW if os.name == "nt" else 0).returncode:
        shutil.rmtree(home() / part("app", d)["folder"], ignore_errors=True)
        raise Wrong("the newest version doesn't run on this PC, so the one that's here stays")
    from stumfos.lend_core import save
    save(home() / "power.json", d)
    return x


# ---- how Windows knows it ----------------------------------------------------------------------------------------------------------------------------
def entries(d: Dict[str, Any], at: Path) -> Dict[str, Dict[str, Any]]:
    """Every entry in the registry, all under HKEY_CURRENT_USER: {key: {name: value}}. It starts with the sign-in, and stands in Startup apps and in Installed apps with its real name."""
    a = at / part("app", d)["folder"]
    # as text and not as a file: some PCs only let signed script files run, and that's theirs to decide. "Installed apps" shows the window while it works
    out = f"powershell.exe -NoProfile -Command \"& ([scriptblock]::Create((Get-Content -Raw -LiteralPath '{str(a / 'power.ps1').replace(chr(39), chr(39) * 2)}'))) -Remove\""
    return {RUN_KEY: {NAME: f'"{exe(a)}"'},
            APP_KEY: {"DisplayName": NAME, "DisplayVersion": d["version"], "DisplayIcon": str(exe(a)), "Publisher": "STUMF OS project", "InstallLocation": str(at), "UninstallString": out,
                      "URLInfoAbout": "https://github.com/sodaro-coder/STUMF-OS/blob/main/docs/WINDOWS_POWER.md", "Comments": "Shares this PC's spare power with one person's STUMF. Its icon is behind the arrow beside the clock.",
                      "EstimatedSize": sum(p["bytes"] for p in d["parts"]) * 3 // 1024, "NoModify": 1, "NoRepair": 1}}


def sign_in(d: Dict[str, Any]) -> None:
    import winreg
    for key, values in entries(d, home()).items():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            for n, v in values.items():
                winreg.SetValueEx(k, n, 0, winreg.REG_DWORD if isinstance(v, int) else winreg.REG_SZ, v)


def this_start() -> str:
    """A word that is another one after every start of the PC, or sign-in. It's kept where Windows itself forgets it at sign-out: "Shut down" often only sleeps underneath, and no clock tells that."""
    import winreg
    k = win.forgetful_key(OWN_KEY)
    try:
        return str(winreg.QueryValueEx(k, "start")[0])
    except OSError:
        w = os.urandom(8).hex()
        winreg.SetValueEx(k, "start", 0, winreg.REG_SZ, w)
        return w
    finally:
        winreg.CloseKey(k)
