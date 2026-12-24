"""Proof that everything of STUMF came along. Before the install changes anything, this lists what will carry over, in plain words, and
stops when something can't be read. After the first good start it checks every item again and ticks the same list off. Nothing is erased
anywhere before the whole list matches.

What is written down is kept for the administrator only and holds no key: for each key its name and a fingerprint made with a random number
that never leaves the record, so two values can be compared and none can be worked out."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import keep
from .common import VAR, Stop, read_json, write_json

RECORD, RESULT = "carry.json", "carry-result.json"
SECRET = re.compile(r"(?:_key|_token|_secret|_pass|_password|_pw|_cookie|_auth|webhook_url)$", re.I)          # the same rule as his own core/secretstore.py
NOT_SECRET = {"passcode_hash", "passcode_salt", "recovery_hashes", "recovery_ts", "api_tokens", "voice_key", "hotkey", "sort_key", "push_key_public"}
NAMES = {
    "groq": "Groq", "groq_voice": "Groq for voice", "gemini": "Google Gemini", "cerebras": "Cerebras", "mistral": "Mistral", "openrouter": "OpenRouter", "sambanova": "SambaNova", "nvidia": "NVIDIA",
    "ollama": "Ollama Cloud", "tailqwen": "The AI on your other PC", "freellmapi": "FreeLLMAPI", "cj": "CJ Dropshipping", "re_rentcast": "RentCast", "re_email": "STUMF's Gmail", "watch_inbox_1": "Your inbox 1",
    "watch_inbox_2": "Your inbox 2", "watch_inbox_3": "Your inbox 3", "telegram_bot": "Telegram", "discord_bot": "Discord", "slack_app": "Slack app", "slack_bot": "Slack bot", "gumroad": "Gumroad",
    "github": "GitHub", "github_push": "GitHub for STUMF's upgrades", "github_app": "GitHub app", "cloudflare": "Cloudflare", "bigcartel": "Big Cartel", "ecwid": "Ecwid", "yt_client": "YouTube", "stripe": "Stripe",
}
KEYS, MEMORY, CHATS, PEOPLE, WORK, SHOPS, SETTINGS, FILES, OTHER = (
    "Keys and sign-ins", "Memory", "Chats", "Contacts, leads and deals", "Projects and jobs", "Shops and websites", "Settings", "Documents and pictures", "Everything else of STUMF")
ORDER = [KEYS, MEMORY, CHATS, PEOPLE, WORK, SHOPS, SETTINGS, FILES, OTHER]
KINDS: List[Tuple[str, str]] = [         # the first that fits, on the path inside ~/.stumf
    (r"^(secret\.key|wallet-keys\.json|vapid_private\.pem|sessions\.json|connections\.json|gvoice.*|browser/.*|signal.*|recovery.*|.*\.(pem|key))$", KEYS),
    (r"chat\.jsonl|chat|messages|history|os/search\.db|^streams/", CHATS),
    (r"contact|lead|wholesale|renov8ers|buyer|seller|offer|followup|outbox|texts_sent|inbox|phone", PEOPLE),
    (r"^shop|dropship|sitebuilder|sitesprint|sponsor|products?|gumroad", SHOPS),
    (r"goals|projects\.db|autopilot|automation|tasks|workflow|schedule|operator|jobscout|money", WORK),
    (r"^memory|facts\.db|^(diary|vault|school|skills)/|notes|episodes|research|briefings", MEMORY),
    (r"^(uploads|downloads|docstudio|media|pets|camera|voice|vision)/", FILES),
    (r"^[^/]+\.json$", SETTINGS),
]
SKIP = re.compile(r"^(logs|\.cache|cache|tmp|staging|broken|models|small-ai|backups|backups-local|qa|dev)(/|$)|\.(log|tmp|lock|pid|sock|db-shm|db-wal|db-journal)$|(^|/)__pycache__/")
OUTSIDE = [(".config/gh/hosts.yml", "GitHub sign-in"), (".ssh", "SSH keys"), (".local/share/signal-cli", "Signal"), (".config/gcloud", "Google Cloud sign-in"), (".config/rclone/rclone.conf", "Drive sign-in")]
BIG = 256 << 20            # above this a file is read to its end but only its size is compared
OPENER = r"""
import base64,hashlib,hmac,json,sys
d=json.load(sys.stdin); out={}
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except Exception:
    print(json.dumps({"none":1})); sys.exit(0)
for n,v in d["sealed"].items():
    try:
        b=base64.b64decode(v[7:]); t=AESGCM(base64.b64decode(d["key"])).decrypt(b[:12],b[12:],("stumf:"+n).encode())
        out[n]=hmac.new(bytes.fromhex(d["salt"]),t,hashlib.sha256).hexdigest()
    except Exception:
        out[n]=""
print(json.dumps({"out":out}))
"""


def key_name(k: str) -> str:
    base = re.sub(r"_(api_key|key|token|secret|pass|password|pw|cookie|auth|webhook_url)$", "", k.split(".")[-1], flags=re.I)
    what = "password" if re.search(r"(pass|password|pw)$", k, re.I) else "sign-in" if re.search(r"(token|secret|cookie|auth)$", k, re.I) else "address" if k.endswith("url") else "key"
    who = NAMES.get(base) or base.replace("_", " ").strip().capitalize() or k
    return f"{who} {what}" if not re.search(rf"\b{what}$", who) else who


def _secrets(d: Any, at: str = "") -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in d.items() if isinstance(d, dict) else enumerate(d) if isinstance(d, list) else ():
        n = f"{at}.{k}" if at else str(k)
        if isinstance(v, (dict, list)):
            out.update(_secrets(v, n))
        elif isinstance(v, str) and v.strip() and str(k) not in NOT_SECRET and SECRET.search(str(k)):
            out[n] = v
    return out


def _open_sealed(sealed: Dict[str, str], key: str, salt: str, pythons: Iterable[Sequence[str]]) -> Dict[str, str]:
    """name -> fingerprint of what is inside, '' when it doesn't open. Runs outside this process, so no key stays in its memory."""
    for py in pythons:
        try:
            r = subprocess.run([*py, "-c", OPENER], input=json.dumps({"sealed": sealed, "key": key, "salt": salt}), capture_output=True, text=True, timeout=120)
            d = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if "out" in d:
            return d["out"]
    return {n: "?" for n in sealed}


def _rows(p: Path) -> int:
    c = keep.open_db(p)
    try:
        return sum(c.execute('select count(*) from "' + t.decode(errors="replace").replace('"', '""') + '"').fetchone()[0]
                   for (t,) in c.execute("select name from sqlite_master where type='table' and sql not like '%virtual%'").fetchall())
    finally:
        c.close()


def _file(p: Path, root: Path = Path("/")) -> Dict[str, Any]:
    """What one file is, to compare it later. `bad` says why it can't be trusted. `root`: where that PC's own files begin, seen from a stick."""
    out: Dict[str, Any] = {"size": 0}
    if p.is_symlink() and root != Path("/") and os.readlink(p).startswith("/"):
        p = root / os.readlink(p).lstrip("/")
        if not p.exists():
            return {**out, "bad": "it's a link to a file that is gone"}
    try:
        st = p.stat()
        out["size"], out["mtime"] = st.st_size, st.st_mtime_ns
        bad = keep.opens(p)
        if bad:
            return {**out, "bad": bad}
        if keep.is_db(p):
            out["rows"] = _rows(p)
        elif out["size"] <= BIG:
            b = p.read_bytes()
            out["sum"] = hashlib.sha256(b).hexdigest()
            if p.suffix == ".jsonl":
                out["lines"] = b.count(b"\n")
    except sqlite3.Error:
        out["bad"] = "its rows are damaged"
    except OSError as e:
        out["bad"] = "it's a link to a file that is gone" if p.is_symlink() and not p.exists() else "the drive can't read it" if e.errno == 5 else f"it can't be read ({e.strerror})"
    return out


def inventory(home: Path, app: Optional[Path] = None, more: Iterable[str] = (), salt: str = "", pythons: Iterable[Sequence[str]] = (), root: Path = Path("/")) -> Dict[str, Any]:
    """Everything of STUMF in `home`: his keys one by one, his files, and what is wrong. `more`: his own documents that STUMF uses."""
    home = Path(home)
    d, salt = home / ".stumf", salt or secrets.token_hex(32)
    r: Dict[str, Any] = {"t": int(time.time()), "salt": salt, "keys": {}, "files": {}, "settings": 0, "wrong": []}
    wrong: List[Dict[str, str]] = r["wrong"]
    if not d.is_dir():
        raise Stop("STUMF's data folder isn't there, so nothing can be carried over.")
    # keys and settings
    cfg = d / "config.json"
    try:
        c = json.loads(cfg.read_text(encoding="utf-8"))
        r["settings"] = len(c)
    except FileNotFoundError:
        c = {}
        wrong.append({"name": "STUMF's settings and keys", "path": ".stumf/config.json", "why": "it's missing"})
    except (OSError, ValueError):
        c = {}                                # the file list below says what is wrong with it
    plain = {k: v for k, v in _secrets(c).items() if not v.startswith("enc:v1:")}
    sealed = {k: v for k, v in _secrets(c).items() if v.startswith("enc:v1:")}
    r["keys"] = {k: hmac.new(bytes.fromhex(salt), v.encode(), hashlib.sha256).hexdigest() for k, v in plain.items()}
    if sealed:
        try:
            lock = (d / "secret.key").read_text().strip()
        except FileNotFoundError:
            lock = ""
            wrong.append({"name": f"{len(sealed)} locked keys", "path": ".stumf/secret.key", "why": "the file that unlocks them is missing"})
        except (OSError, ValueError):
            lock = ""
        got = _open_sealed(sealed, lock, salt, [[sys.executable], ["/usr/bin/python3"], *pythons]) if lock else {}
        for k in sealed:
            r["keys"][k] = got.get(k, "")
            if lock and got.get(k, "") in ("", "?"):
                wrong.append({"name": key_name(k), "path": ".stumf/config.json", "key": k, "why": "it can't be unlocked" if got.get(k) == "" else "it couldn't be tested here"})
    # files; a folder the drive can't list is never passed over in silence
    def gone(e: OSError) -> None:
        if e.errno != 2:
            wrong.append({"name": os.path.basename(e.filename or ""), "path": os.path.relpath(e.filename or d, home), "why": "the drive can't list this folder" if e.errno == 5 else f"this folder can't be read ({e.strerror})"})
    for _ in os.walk(d, onerror=gone):
        pass
    L: List[Tuple[Path, str]] = []
    for f in keep._walk(d):
        rel = str(f.relative_to(d))
        if not SKIP.search(rel) and not keep.ASIDE.search(rel):
            L.append((f, next((g for rx, g in KINDS if re.search(rx, rel, re.I)), OTHER)))
    for rel, _n in OUTSIDE:
        p = home / rel
        L += [(f, KEYS) for f in ([p] if p.is_file() else keep._walk(p) if p.is_dir() else []) if not re.search(r"known_hosts|\.lock$", f.name)]
    for rel in more:
        p = home / rel
        L += [(f, FILES) for f in ([p] if p.is_file() else keep._walk(p) if p.is_dir() else [])]
    for f, g in L:
        rel = str(f.relative_to(home))
        x = r["files"][rel] = {"group": g, **_file(f, root)}
        if x.get("bad") and not (x["bad"] == "it's empty" and rel not in (".stumf/config.json", ".stumf/secret.key")):
            wrong.append({"name": os.path.basename(rel), "path": rel, "why": x["bad"], "copy": str(keep.good_copy(home, rel) or "")})
    # his code, with the changes made on this PC
    if app and (Path(app) / ".git").exists():
        g = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(app), "rev-parse", "HEAD"], capture_output=True, text=True)
        r["code"] = {"dir": str(app), "head": g.stdout.strip()}
    return r


def _n(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def lines(r: Dict[str, Any], after: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The list he reads: one line a group, the keys by name. With `after` every line says whether it matches."""
    bad: Dict[str, List[str]] = {}
    for x in (after or {}).get("differ", []):
        bad.setdefault(x["group"], []).append(f"{x['name']}: {x['why']}")
    out = []
    for g in ORDER:
        F = {k: v for k, v in r["files"].items() if v["group"] == g}
        dbs = [v for v in F.values() if "rows" in v]
        parts: List[str] = []
        if g == KEYS and r["keys"]:
            parts.append(", ".join(sorted({key_name(k) for k in r["keys"]}, key=str.lower)))
        if g == SETTINGS and r["settings"]:
            parts.append(_n(r["settings"], "setting"))
        if dbs:
            parts.append(_n(sum(v["rows"] for v in dbs), "entry", "entries"))
        n = sum(v.get("lines", 0) for v in F.values())
        if n:
            parts.append(_n(n, "line"))
        if F:
            parts.append(_n(len(F), "file"))
        if parts:
            out.append({"name": g, "text": " \u00b7 ".join(parts), "count": len(r["keys"]) if g == KEYS else len(F), **({"ok": g not in bad, "why": bad.get(g, [])[:6]} if after else {})})
    if r.get("code", {}).get("head"):
        out.append({"name": "STUMF's own code", "text": "with every change made on this PC", "count": 1, **({"ok": "code" not in bad, "why": bad.get("code", [])} if after else {})})
    return out


def show(r: Dict[str, Any], say: Callable[[str], None] = print, after: Optional[Dict[str, Any]] = None) -> None:
    say("\nWHAT COMES ALONG" if after is None else "\nWHAT CAME ALONG")
    for x in lines(r, after):
        say(f"  {'' if after is None else '[ok] ' if x['ok'] else '[NOT THE SAME] '}{x['name']}: {x['text']}")
        for w in x.get("why", []):
            say(f"      {w}")


def problems(r: Dict[str, Any]) -> str:
    L = [f"  {x['name'] if x.get('key') else x['path']}: {x['why']}" + (f". A good copy is in {x['copy']}" if x.get("copy") else "") for x in r["wrong"]]
    return "\n".join(L[:20] + ([f"  and {len(L) - 20} more"] if len(L) > 20 else []))


def before(home: Path, app: Optional[Path], more: Iterable[str] = (), pythons: Iterable[Sequence[str]] = (), say: Callable[[str], None] = print, anyway: bool = False,
           ask: Optional[Callable[[str], str]] = None, root: Path = Path("/")) -> Dict[str, Any]:
    """Before anything is changed: the list, and a stop when something of STUMF can't be read."""
    say("Reading and opening everything of STUMF. Nothing is changed.")
    r = inventory(home, app, more, pythons=pythons, root=root)
    show(r, say)
    if r["wrong"]:
        say(f"\nTHIS CAN'T BE READ ({len(r['wrong'])})\n{problems(r)}")
        if not anyway and not (ask and ask("\nType GO to go on without these (they stay where they are), or press Enter to stop: ").strip() == "GO"):
            raise Stop(f"{_n(len(r['wrong']), 'thing')} of STUMF's can't be read, so nothing was installed or changed. They are listed above.")
        r["accepted"] = [x["path"] for x in r["wrong"] if not x.get("key")]          # one key that didn't open doesn't excuse the whole settings file
    return r


def compare(was: Dict[str, Any], home: Path, pythons: Iterable[Sequence[str]] = ()) -> Dict[str, Any]:
    """Every item of the record against what is there now."""
    home = Path(home)
    c = was.get("code") or {}
    now = inventory(home, Path(c["dir"]) if c.get("dir") else None, (), was["salt"], pythons)
    differ: List[Dict[str, str]] = []
    was_bad = set(was.get("accepted") or [])
    for k, f in was["keys"].items():
        g = now["keys"].get(k)
        if f == "?":                  # it couldn't be opened there; here it can, or something is wrong
            if not g or g == "?":
                differ.append({"group": KEYS, "name": key_name(k), "why": "it's missing" if g is None else "it can't be unlocked"})
        elif g != f and f:
            differ.append({"group": KEYS, "name": key_name(k), "why": "it's missing" if g is None else "it can't be unlocked" if not g else "it isn't the same"})
    for rel, w in was["files"].items():
        if rel in was_bad or w.get("bad"):
            continue
        p = home / rel
        n = now["files"].get(rel) or (_file(p) if p.exists() or p.is_symlink() else None)
        why = ""
        if n is None:
            why = "" if w["group"] == OTHER else "it's missing"               # he tidies his own working files; what matters has a group of its own
        elif n.get("bad"):
            why = n["bad"]
        elif "rows" in w and n.get("rows", 0) < w["rows"] * .9:
            why = f"it had {w['rows']:,} entries and has {n.get('rows', 0):,}"
        elif "lines" in w and n.get("lines", 0) < w["lines"] * .5:
            why = f"it had {w['lines']:,} lines and has {n.get('lines', 0):,}"
        elif w.get("sum") and n.get("sum") != w["sum"] and not rel.startswith(".stumf/"):
            try:
                why = "" if p.stat().st_mtime > was["t"] or p.stat().st_mtime_ns > w.get("mtime", 1 << 63) else "it isn't the same"       # changed by him since: fine (the stick's clock may differ)
            except OSError:
                why = "it can't be read"
        if why:
            differ.append({"group": w["group"], "name": os.path.basename(rel), "path": rel, "why": why})
    if c.get("head") and subprocess.run(["git", "-c", "safe.directory=*", "-C", c["dir"], "cat-file", "-e", c["head"] + "^{commit}"], capture_output=True).returncode:
        differ.append({"group": "code", "name": "the version from before", "why": "it isn't in the history any more"})
    if now["settings"] < was["settings"] * .9:
        differ.append({"group": SETTINGS, "name": "settings", "why": f"there were {was['settings']} and there are {now['settings']}"})
    return {"t": int(time.time()), "ok": not differ, "differ": differ, "checked": len(was["files"]) + len(was["keys"]), "left_out": sorted(was_bad)}


def after(home: Path, var: Path = VAR) -> Optional[Dict[str, Any]]:
    """After the first good start: the same list, ticked off. None when there is no record."""
    was = read_json(var / RECORD)
    if not isinstance(was, dict) or "salt" not in was:
        return None
    res = compare(was, home)
    res["lines"] = lines(was, res)
    write_json(var / RESULT, res, 0o644)              # names and numbers only: his desktop shows it
    return res


def state(var: Path = VAR) -> Dict[str, Any]:
    r = read_json(var / RESULT)
    return r if isinstance(r, dict) else {}
