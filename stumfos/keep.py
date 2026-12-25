"""What STUMF uses, found on the drive itself, so that everything else can be removed and nothing of his is.

Three answers for every file in the home folder:
  keep     STUMF's own folders, his settings and sign-ins, every file and folder his records name by its place, and what links there
  unsure   a file whose name (not its place) stands in his records. It's kept, and shown as unsure
  remove   nothing of STUMF names it. Shown with its size; removed only after the owner's own confirmation

It only reads. It never prints or stores what is inside a file: only places, sizes, counts and fingerprints. Standard library only, because it
also runs from the USB stick on a PC that isn't started."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import stat
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Set, Tuple

from .common import run

BIG = ("Documents", "Downloads", "Desktop", "Pictures", "Videos", "Music", "Public", "Templates")
# hidden folders that are only copies of what can be fetched or made again. Every other hidden file is a setting or a sign-in, and stays
JUNK = (".cache", ".local/share/Trash", ".thumbnails", ".local/share/Steam", ".steam", ".wine", ".npm", ".gradle", ".m2", ".local/share/gnome-shell", ".local/share/flatpak/repo", ".local/share/baloo",
        ".local/share/tracker", ".local/share/tracker3", ".local/share/recently-used.xbel", ".nv", ".var/app")
MODELS = (".cache/huggingface", ".cache/whisper", ".cache/torch", ".cache/piper", ".cache/ms-playwright", ".cache/uv")      # STUMF's own voice, hearing and browser parts
BROWSER_APPS = re.compile(r"^\.var/app/(com\.google\.Chrome|org\.chromium|org\.mozilla|com\.brave|com\.microsoft\.Edge)", re.I)
COMMON = {"index.html", "readme.md", "readme.txt", "main.py", "app.py", "style.css", "script.js", "package.json", "config.json", "settings.json", "data.json", "notes.txt", "test.txt", "image.png", "image.jpg", "logo.png",
          "favicon.ico", "license.txt", "requirements.txt", "untitled.txt", "document.pdf", "download.pdf", "photo.jpg", "main.js"}
OUTSIDE = ("/opt/", "/srv/", "/usr/local/", "/root/", "/data/", "/mnt/", "/media/", "/run/media/", "/var/lib/", "/etc/")
OS_OWN = re.compile(r"^/(var/lib/(systemd|dnf|rpm|NetworkManager|tailscale|flatpak|containers|docker|cups|bluetooth|alsa|AccountsService|gdm|colord|fwupd|PackageKit|selinux|stumf-os)|etc/(passwd|group|shadow|hosts|fstab|os-release|"
                    r"resolv\.conf|ssl|pki|localtime|hostname|machine-id|systemd/system|ssh|sudoers|fonts|yum\.repos\.d|dnf|crontab|environment|profile|bashrc|login\.defs|services|protocols|mime\.types|timezone|locale\.conf|cron))(/|$)")
VENDOR = re.compile(r"^/opt/(google|brave\.com|microsoft|containerd|cni|rh|vivaldi|zoom|Signal|discord)(/|$)|^/usr/local/(s?bin/stumf|(s?bin|lib|lib64|share|etc|src|include|man|games|libexec)$)")     # programs with a package of their own, and STUMF's own admin helper
ASIDE = re.compile(r"\.damaged(-wal|-shm|-journal)?$")          # what put_copy sets aside
CHUNK, LAP = 8 << 20, 2048
STOP = rb"\x00-\x1f\"'<>|*?`\\"


def _size(p: Path) -> int:
    """What a file, or a folder with all in it, takes on the drive."""
    try:
        st = p.lstat()
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode):
        return st.st_blocks * 512
    n = 0
    for d, dirs, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            try:
                n += os.lstat(os.path.join(d, f)).st_blocks * 512
            except OSError:
                pass
    return n


def _walk(p: Path) -> Iterator[Path]:
    """Every file under p; links are given, not followed."""
    if p.is_symlink() or p.is_file():
        yield p
        return
    for d, dirs, files in os.walk(p, onerror=lambda e: None):
        dirs.sort()
        for x in dirs:
            if os.path.islink(os.path.join(d, x)):
                yield Path(d, x)
        for f in sorted(files):
            yield Path(d, f)


def _worth(f: Path) -> bool:
    """Can this file of STUMF's name a place at all?"""
    return not ("/.git/objects/" in str(f) or "/objects/pack/" in str(f) or "/__pycache__/" in str(f) or not f.is_symlink() and f.name.endswith((".pyc", ".onnx", ".bin", ".gguf", ".mp3", ".wav", ".mp4", ".jpg", ".png", ".webp", ".woff2")))


def bring_away(L: Iterable[Dict[str, Any]], old: Path, home: Path, as_: str, new: Path, uid: int) -> List[str]:
    """STUMF's files outside the home folder: a copy in ~/stumf-from-fedora (once: what is there already is newer), and at the old place in
    the new system a link to it, so every version of STUMF OS uses the same one. -> what couldn't be copied"""
    safe, bad = home / "stumf-from-fedora", []
    for x in L:
        p = x["path"]
        a, b, c = old / p.lstrip("/"), safe / p.lstrip("/"), new / p.lstrip("/")
        if not os.path.lexists(a) or x["size"] > 20 << 30 or VENDOR.match(p):
            continue
        if not os.path.lexists(b):
            b.parent.mkdir(parents=True, exist_ok=True)
            part = b.with_name(b.name + ".half")              # a whole copy gets the real name, so one that was cut off is never taken for it
            shutil.rmtree(part) if part.is_dir() and not part.is_symlink() else part.unlink(missing_ok=True)
            if run("cp", "-a", "--reflink=auto", "-T", a, part, timeout=6 * 3600).returncode:
                bad.append(p)
                continue
            run("chown", "-Rh", f"{uid}:", part)
            os.rename(part, b)
        if p.startswith(("/opt/", "/srv/", "/usr/local/", "/data/")) and not os.path.lexists(c):
            try:
                c.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(f"{as_}/stumf-from-fedora/{p.lstrip('/')}", c)
            except OSError:                                  # the running system's own folders are sealed; it was linked when it was installed
                pass
    if safe.exists():
        run("chown", f"{uid}:", safe, *[d for d in safe.rglob("*") if d.is_dir() and not d.is_symlink() and d.stat().st_uid != uid][:2000])
    return bad


def is_db(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(16) == b"SQLite format 3\0"
    except OSError:
        return False


def open_db(p: Path) -> sqlite3.Connection:
    """Read-only, with nothing written beside it. A database that was in use has its newest rows in a -wal file: that needs a copy to read."""
    wal = os.path.exists(f"{p}-wal") and os.path.getsize(f"{p}-wal") > 0
    if wal and not os.access(os.path.dirname(p) or ".", os.W_OK):          # on a drive opened only for reading: a copy, gone again when it's closed
        with tempfile.TemporaryDirectory() as t:
            for x in ("", "-wal"):
                shutil.copyfile(f"{p}{x}", f"{t}/db{x}")
            c = sqlite3.connect(f"{t}/db", timeout=5)
            c.text_factory = bytes
            c.execute("select count(*) from sqlite_master").fetchone()
            return c
    c = sqlite3.connect(f"file:{urllib.parse.quote(str(p))}?mode=ro" + ("" if wal else "&immutable=1"), uri=True, timeout=5)
    c.text_factory = bytes
    return c


class Keep:
    def __init__(self, home: Path, as_: str = "", root: Path = Path("/"), extra: Iterable[str] = (), say: Callable[[str], None] = lambda t: None):
        """`home` is where the home folder is mounted now, `as_` how STUMF knows it (/home/aj), `root` where his Fedora's own / is now."""
        self.home, self.as_, self.root = Path(home), (as_ or str(home)).rstrip("/"), Path(root)
        self.extra = [self._rel(x) for x in extra]
        self.say = say
        self.used: Dict[str, str] = {}          # place in the home folder -> why
        self.names: Dict[str, str] = {}         # the same, only by name: unsure
        self.outside: Dict[str, str] = {}
        self.damaged: List[str] = []
        self._seen: Dict[bytes, None] = {}
        self._by_name: Dict[bytes, List[str]] = {}
        self._stop = re.compile(rb"[" + STOP + rb"]")
        h = re.escape(self.as_.encode())
        self._path = re.compile(rb"(?:file://)?(?:" + h + rb"|/var" + h + rb"|~|\$HOME|\$\{HOME\}|%h)/([^" + STOP + rb"]{1,400})")
        self._tops = self._listing()
        self._out = re.compile(rb"(?<![\w/.~-])(?:" + b"|".join(re.escape(x.encode()) for x in OUTSIDE) + rb")[^" + STOP + rb"\s,;:)\]}]{1,300}")

    def _listing(self) -> List[str]:
        try:
            return os.listdir(self.home)
        except OSError:
            return []

    def _skip(self, raw: bytes) -> bool:
        """Is it plain from the first name alone that this place is STUMF's own, or isn't there? Nearly everything his records name is, and
        looking on the drive for each one, shortened word by word, is what takes the time."""
        if b"%" in raw or b".." in raw or b"//" in raw or raw[:1] in b"/.":
            return raw.startswith(b".stumf/") and b"%" not in raw and b".." not in raw and ".stumf" in self._tops
        a, cut, _ = raw.partition(b"/")
        t = a.decode("utf-8", "surrogateescape")
        if cut and t in self._tops:
            return self._own(t)
        return not any(t.startswith(x) for x in self._tops)

    # ---- STUMF's own places -----------------------------------------------------------------------------------------------------------------
    def _rel(self, p: str) -> str:
        p = str(p)
        for b in (str(self.home), self.as_, "~"):
            if p == b or p.startswith(b + "/"):
                p = p[len(b):]
        return os.path.normpath(p.strip("/")) if p.strip("/") else ""

    def always(self) -> List[str]:
        """Hidden settings and sign-ins, and everything with STUMF's name on it."""
        out = []
        for x in sorted(os.listdir(self.home)):
            if x.startswith(".") or "stumf" in x.lower():
                out.append(x)
        return out

    def sources(self) -> List[Tuple[Path, str]]:
        """What to read for places: his data, his settings and services (strong), his own code folder (weak: only whole places count)."""
        L: List[Tuple[Path, str]] = []
        for x in sorted(os.listdir(self.home)):
            if x.startswith(".stumf"):
                L.append((self.home / x, "data"))
            elif "stumf" in x.lower() and (self.home / x).is_dir():
                L.append((self.home / x, "code"))
        for x in (".config/systemd/user", ".config/stumf-os", ".config/autostart", ".config/environment.d", ".local/share/applications", ".local/bin", ".bashrc", ".bash_profile", ".profile", ".config/rclone"):
            if (self.home / x).exists():
                L.append((self.home / x, "setting"))
        u = os.path.basename(self.as_)
        for y in (f"var/spool/cron/{u}", "etc/crontab", "etc/environment"):
            if (self.root / y).is_file():
                L.append((self.root / y, "setting"))
        for d in ("etc/systemd/system", "etc/cron.d", "etc/default", "etc/profile.d"):
            for f in sorted((self.root / d).rglob("*")) if (self.root / d).is_dir() else []:
                if f.is_file() and not f.is_symlink():
                    try:
                        if b"stumf" in f.read_bytes().lower():
                            L.append((f, "setting"))
                    except OSError:
                        pass
        return L

    # ---- finding places in his records -------------------------------------------------------------------------------------------------------
    def _exists(self, raw: bytes) -> str:
        """The longest beginning of `raw` that is really there. Names may hold spaces, so it's shortened word by word from the end."""
        t = raw.decode("utf-8", "surrogateescape").rstrip().lstrip("/")       # "~//" is still the home folder, never the drive's own /
        while t:
            q = t.rstrip(" ,;:.)]}!") if not os.path.lexists(self.home / t) else t
            for c in dict.fromkeys((t, q, urllib.parse.unquote(q))):
                c = os.path.normpath(c)
                if c not in (".", "") and not c.startswith(("..", "/")) and "\0" not in c and os.path.lexists(self.home / c):
                    return c
            m = re.search(r"[\s,;:)\]}(\[{=&#@]+[^\s,;:)\]}(\[{=&#@]*$", t)
            if not m:
                return ""
            t = t[:m.start()]
        return ""

    def _found(self, rel: str, why: str, strong: bool) -> None:
        p = self.home / rel
        if rel in BIG and not strong:               # a log line that says "Downloads" doesn't make every download his
            return
        if rel not in self.used:
            self.used[rel] = why
        if p.is_symlink():                          # and where it leads
            t = os.path.normpath(os.path.join(os.path.dirname(f"{self.as_}/{rel}"), os.readlink(p)))
            r = self._rel(t)
            if t.startswith(self.as_ + "/") and r not in self.used and os.path.lexists(self.home / r):
                self._found(r, why, True)
            elif not t.startswith(self.as_ + "/"):
                self._away(t, why)

    def _away(self, p: str, why: str) -> None:
        p = os.path.normpath(p)
        if p.startswith(OUTSIDE) and not OS_OWN.match(p) and not VENDOR.match(p) and p not in self.outside and (self.root / p.lstrip("/")).exists():
            self.outside[p] = why

    def scan(self, blob: bytes, why: str, kind: str) -> None:
        if b"\\/" in blob:
            blob = blob.replace(b"\\/", b"/")
        if b"\\u" in blob:
            blob = re.sub(rb"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)).encode("utf-8", "replace"), blob)
        strong = kind not in ("log", "code")      # his code may say "~/Downloads" for where a new file goes: that doesn't make everything in there his
        for m in self._path.finditer(blob):
            raw = m.group(1)
            k = raw + (b"\1" if strong else b"\0")
            if k in self._seen:
                continue
            self._seen[k] = None
            if self._skip(raw):
                continue
            rel = self._exists(raw)
            if rel and not self._own(rel):
                self._found(rel, why, strong)
        for m in self._out.finditer(blob):
            k = m.group(0) + b"\2"
            if k not in self._seen:
                self._seen[k] = None
                self._away(m.group(0).decode("utf-8", "surrogateescape").rstrip("."), why)
        if kind in ("data", "log") and self._by_name:
            end = 0
            for m in self._named.finditer(blob):     # from the ending back to where the name can begin: many times faster than looking for a name at every letter
                b = max(end, m.start() - 160)
                line = blob[b:m.start()]
                cut = max((x.end() for x in self._stop.finditer(line)), default=0)
                if cut == len(line):
                    continue
                end = m.end()
                w = blob[b + cut:end].lower()
                i = 0
                while True:                          # "see the file My invoice 3.pdf" -> "My invoice 3.pdf"
                    if w[i:] in self._by_name:
                        for rel in self._by_name[w[i:]]:
                            self.names.setdefault(rel, why)
                        break
                    j = re.compile(rb"[\s(\[:=/]").search(w, i)
                    if not j:
                        break
                    i = j.end()

    def _own(self, rel: str) -> bool:
        a = rel.split("/", 1)[0]
        return a.startswith(".stumf") or ("stumf" in a.lower())

    def read(self, f: Path, kind: str) -> None:
        why = self._where(f)
        if f.is_symlink():
            t = os.path.normpath(os.path.join(os.path.dirname(self._as(f)), os.readlink(f)))
            r = self._rel(t)
            if t.startswith(self.as_ + "/") and r and not self._own(r) and os.path.lexists(self.home / r):
                self._found(r, f"{why} leads there", True)
            else:
                self._away(t, why)
            return
        if kind == "data" and re.search(r"(^|/)logs?/|\.log(\.|$)", why):
            kind = "log"
        try:
            if not stat.S_ISREG(f.lstat().st_mode):
                return
            if is_db(f):
                try:
                    return self._read_db(f, why, kind)
                except sqlite3.Error:
                    pass                             # read below as plain bytes
            with (gzip.open(f, "rb") if f.suffix == ".gz" else open(f, "rb")) as o:
                rest = b""
                while True:
                    b = o.read(CHUNK)
                    if not b:
                        break
                    self.scan(rest + b, why, kind)
                    rest = b[-LAP:]
        except (EOFError, zlib.error):
            return
        except OSError as e:
            if e.errno == 5 or isinstance(e, gzip.BadGzipFile) is False and e.errno not in (None, 2, 13, 40):
                self.damaged.append(why)

    def _read_db(self, f: Path, why: str, kind: str) -> None:
        c = open_db(f)
        try:
            for (t,) in c.execute("select name from sqlite_master where type='table' and sql not like '%virtual%'").fetchall():
                q = t.decode().replace('"', '""')
                for row in c.execute(f'select * from "{q}"'):
                    for v in row:
                        if isinstance(v, bytes) and len(v) > 3 and (b"/" in v or b"." in v):
                            self.scan(v, why, kind)
        finally:
            c.close()

    def _as(self, f: Path) -> str:
        try:
            return f"{self.as_}/{f.relative_to(self.home)}"
        except ValueError:
            return "/" + str(f.relative_to(self.root))

    def _where(self, f: Path) -> str:
        a = self._as(f)
        return "~" + a[len(self.as_):] if a.startswith(self.as_ + "/") else a

    # ---- the answer ---------------------------------------------------------------------------------------------------------------------------
    def look(self) -> Dict[str, Any]:
        t0 = time.time()
        self.say("Listing the files in the home folder.")
        mine: List[str] = []                        # everything that isn't hidden or STUMF's
        for x in sorted(os.listdir(self.home)):
            if not x.startswith(".") and "stumf" not in x.lower():
                mine += [str(f.relative_to(self.home)) for f in _walk(self.home / x)]
        for r in mine:
            b = os.path.basename(r).lower()
            if len(b) >= 6 and "." in b and b not in COMMON:
                self._by_name.setdefault(b.encode("utf-8", "surrogateescape"), []).append(r)
        ext = sorted({k.rsplit(b".", 1)[1] for k in self._by_name if re.fullmatch(rb"[a-z0-9]{1,8}", k.rsplit(b".", 1)[1])}, key=len, reverse=True)
        self._named = re.compile(rb"(?i)\.(?:" + (b"|".join(ext) or b"\0") + rb")(?![a-z0-9])")
        self.say("Reading STUMF's records for every place they name.")
        self._read_all((), "Reading STUMF's records for every place they name")
        for r in self.extra:
            if r and os.path.lexists(self.home / r):
                self.used[r] = "you added it"
        kept = {**{r: "his own, settings and sign-ins" for r in self.always()}, **self.used}
        unsure = {r: w for r, w in self.names.items() if not self._under(r, kept)}
        junk = [j for j in JUNK if os.path.lexists(self.home / j)]
        remove = self._rest(kept, unsure, junk)
        return {"t": int(time.time()), "took": round(time.time() - t0, 1), "home": self.as_, "own": [self._item(r, "") for r in self.always() if r not in junk],
                "used": [self._item(r, w) for r, w in sorted(self.used.items()) if not r.startswith(".")], "unsure": [self._item(r, w) for r, w in sorted(unsure.items())],
                "remove": [self._item(r, "") for r in remove], "outside": [{"path": p, "why": w, "size": _size(self.root / p.lstrip("/"))} for p, w in sorted(self.outside.items())], "damaged": sorted(set(self.damaged))}

    def _read_all(self, but: Iterable[str], what: str) -> None:
        """Every file of his that can name a place, and every few seconds how far it is."""
        L = [(f, kind) for p, kind in self.sources() if p.name not in but for f in _walk(p) if _worth(f)]
        n = [_size(f) for f, _k in L]
        total, done, t = sum(n) or 1, 0, time.time()
        for (f, kind), m in zip(L, n):
            if time.time() - t > 5:
                t = time.time()
                self.say(f"{what}: {100 * done // total}%")
            self.read(f, kind)
            done += m

    def away(self) -> List[Dict[str, Any]]:
        """Only the files outside the home folder that STUMF names: for the install, which takes them along."""
        self._read_all(("stumf-backups", "stumf-from-fedora"), "Looking through STUMF's files for what he uses elsewhere on this PC")      # an older copy names nothing he uses now
        return [{"path": p, "why": w, "size": _size(self.root / p.lstrip("/"))} for p, w in sorted(self.outside.items())]

    def _item(self, r: str, why: str) -> Dict[str, Any]:
        p = self.home / r
        return {"path": r, "size": _size(p), "folder": p.is_dir() and not p.is_symlink(), **({"why": why} if why else {})}

    @staticmethod
    def _under(r: str, places: Iterable[str]) -> bool:
        parts = r.split("/")
        s = places if isinstance(places, (dict, set)) else set(places)
        return any("/".join(parts[:i]) in s for i in range(1, len(parts) + 1))

    def _rest(self, kept: Dict[str, str], unsure: Dict[str, str], junk: List[str]) -> List[str]:
        """The fewest places that hold nothing to keep: a whole folder where that's true, single files where it isn't."""
        stay: Set[str] = set(self.used) | set(unsure)
        above = {"/".join(r.split("/")[:i]) for r in stay for i in range(1, len(r.split("/")))}
        out: List[str] = []

        def down(r: str) -> None:
            if r in stay:
                return
            p = self.home / r
            if r in above and p.is_dir() and not p.is_symlink():
                for x in sorted(os.listdir(p)):
                    down(f"{r}/{x}")
            else:
                out.append(r)
        for x in sorted(os.listdir(self.home)):
            if not x.startswith(".") and "stumf" not in x.lower():
                down(x)
        for j in junk:                               # copies that can be made again, but never a browser's sign-ins or STUMF's models
            for m in MODELS:
                if m.startswith(j + "/") and os.path.lexists(self.home / m):
                    stay.add(m)
                    above.update("/".join(m.split("/")[:i]) for i in range(1, len(m.split("/"))))
            if j == ".var/app":
                for x in sorted(os.listdir(self.home / j)):
                    if not BROWSER_APPS.match(f"{j}/{x}"):
                        down(f"{j}/{x}")
            else:
                down(j)
        return out


# ---- proof that what is kept is whole ------------------------------------------------------------------------------------------------------------
def fingerprint(p: Path) -> str:
    h = hashlib.sha256()
    if p.is_symlink():
        return "link:" + os.readlink(p)
    with open(p, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)


def opens(p: Path) -> str:
    """'' when the file reads to its end and, for a database or a JSON file, makes sense. Otherwise why not."""
    try:
        if is_db(p):
            c = open_db(p)
            try:
                r = c.execute("pragma quick_check").fetchone()[0]
                return "" if r == b"ok" else "its rows are damaged"
            finally:
                c.close()
        with open(p, "rb") as f:
            if p.suffix == ".json" and p.stat().st_size < 64 << 20:
                b = f.read()
                if not b.strip():
                    return "it's empty"
                json.loads(b)
            else:
                while f.read(1 << 20):
                    pass
        return ""
    except sqlite3.Error as e:
        try:                                     # the drive's fault, or the database's own?
            with open(p, "rb") as f:
                while f.read(1 << 20):
                    pass
        except OSError as x:
            if x.errno == 5:
                return "the drive can't read it"
        return f"its database doesn't open ({type(e).__name__})"
    except ValueError:
        return "its text is broken"
    except OSError as e:
        return "the drive can't read it" if e.errno == 5 else f"it can't be read ({e.strerror})"


def counts(home: Path) -> Dict[str, Any]:
    """Numbers and names only, to compare before and after: rows in each of his databases, and which settings and keys are set."""
    out: Dict[str, Any] = {"databases": {}, "settings": 0, "keys": []}
    d = home / ".stumf"
    for f in _walk(d) if d.is_dir() else []:
        if not f.is_symlink() and is_db(f):
            try:
                c = open_db(f)
                try:
                    out["databases"][str(f.relative_to(home))] = sum(c.execute('select count(*) from "' + t.decode().replace('"', '""') + '"').fetchone()[0]
                                                                     for (t,) in c.execute("select name from sqlite_master where type='table' and sql not like '%virtual%'").fetchall())
                finally:
                    c.close()
            except sqlite3.Error:
                out["databases"][str(f.relative_to(home))] = "damaged"
    try:
        c2 = json.loads((d / "config.json").read_text(encoding="utf-8"))
        out["settings"] = len(c2)
        out["keys"] = sorted(k for k, v in c2.items() if v and isinstance(v, str) and re.search(r"(_key|_token|_secret|_pass|_password|_pw|api_key|_auth|_cookie|webhook_url)$", k, re.I))
    except (OSError, ValueError):
        pass
    return out


def good_copy(home: Path, rel: str, more: Iterable[Path] = ()) -> Optional[Path]:
    """The newest whole copy of a damaged file: STUMF's own backups, and the hourly copies of the home folder."""
    name, best = os.path.basename(rel), None
    places = [home / x for x in os.listdir(home) if re.match(r"\.?stumf.*(backup|rescue|bak)", x, re.I)] + [home / ".stumf" / x for x in ("backups", "backup", "snapshots", "bak")]
    L = [home / f"{rel}{s}" for s in (".bak", ".old", "~", ".prev", ".good")] + [Path(m) / rel for m in more]
    for p in places:
        if p.is_dir():
            L += [f for f in _walk(p) if f.name in (name, name + ".bak") and not f.is_symlink()]
    for f in L:
        try:
            t = f.stat().st_mtime
        except OSError:
            continue
        if (best is None or t > best[0]) and f != home / rel and not opens(f):
            best = (t, f)
    return best[1] if best else None


def put_copy(src: Path, p: Path, uid: int) -> None:
    """A whole copy in the place of a damaged file. The damaged one stays beside it, and for a database so do the unfinished rows that belong to it."""
    st = p.lstat() if os.path.lexists(p) else None
    new = p.with_name(p.name + ".whole")
    shutil.copyfile(src, new)
    os.chmod(new, stat.S_IMODE(st.st_mode) if st and stat.S_ISREG(st.st_mode) else 0o600)
    os.chown(new, uid, -1)
    with open(new, "rb") as f:
        os.fsync(f.fileno())
    for x in ("-wal", "-shm", "-journal"):
        if os.path.exists(f"{p}{x}"):
            os.replace(f"{p}{x}", f"{p}.damaged{x}")
    if st:
        os.replace(p, p.with_name(p.name + ".damaged"))
    os.replace(new, p)
