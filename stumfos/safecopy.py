"""One button on the stick: a locked copy of STUMF from the PC's own drive, on the stick, read back and compared before it says it's good.

It only reads the PC; the drive stays locked. In the copy: STUMF's data and keys, his code with every change that was only ever on that PC,
your sign-ins he uses, and the documents his records name. It's locked with a passphrase only the owner knows (restic: AES-256, and every
piece signed), so a lost stick gives nothing away. It can be opened on any computer with the free program restic, also without STUMF OS.

A file the drive can't read is named, and what can still be got out of it past the drive's own check is put in the copy beside it."""
from __future__ import annotations

import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from . import keep, live
from .common import RUN, Stop, note, run

RAW, SAVED = RUN / "raw", RUN / "saved"
NAME = "STUMF safe copy"
LEAST = 10                                       # letters of a passphrase
HEAVY = re.compile(r"(^|/)(__pycache__|node_modules|\.venv|venv|\.pytest_cache|\.ruff_cache|\.mypy_cache)(/|$)|^\.stumf/(models|small-ai|cache|\.cache|tmp|staging|browser/[^/]+/(Cache|Code Cache|GPUCache))(/|$)")
SIGNINS = (".ssh", ".gnupg", ".gitconfig", ".git-credentials", ".netrc", ".config/gh", ".config/gcloud", ".config/rclone", ".config/systemd/user", ".config/stumf-os", ".config/autostart", ".config/environment.d",
           ".local/share/signal-cli", ".local/share/keyrings", ".local/bin")
README = """This folder is a locked copy of STUMF, made {when} from {model}.
It holds his data, keys and code. Without the passphrase nobody can read it, and nobody can find the passphrase again.

To open it on any computer: get the free program restic (restic.net), open a terminal on this stick and type
    restic -r "{name}" restore latest --target FOLDER
In STUMF OS:
    stumf-os safe-copy open "{name}" FOLDER
"""


# ---- past the drive's own check ---------------------------------------------------------------------------------------------------------------------
@contextmanager
def raw_home(i: Dict[str, Any]) -> Iterator[Path]:
    """The PC's home folder the way it lies on the drive, also where a checksum doesn't match. Only for reading, and only while nothing else has that drive open."""
    RAW.mkdir(parents=True, exist_ok=True)
    why = ""
    for _ in range(20):
        r = run("mount", "-o", f"ro,subvol={i['home_subvol']},rescue=nologreplay,rescue=ignoredatacsums", f"UUID={i['btrfs_uuid']}", RAW)
        if not r.returncode:
            if any(f" {RAW} " in x and "ignoredatacsums" in x for x in Path("/proc/self/mountinfo").read_text().splitlines()):
                break
            run("umount", RAW)
        # the kernel still has the drive open the ordinary way, and a second look gets the same rules as the first
        why = r.stderr.strip()[-160:] or "still open elsewhere: " + "; ".join(x.split(" - ")[0].split(" ", 4)[-1] for x in Path("/proc/self/mountinfo").read_text().splitlines() if " btrfs " in x)[:300]
        time.sleep(.5)
    else:
        raise Stop(f"The drive couldn't be opened past its own check ({why}).")
    try:
        yield RAW / i["user"]
    finally:
        run("umount", RAW)


def raw_copy(src: Path, dst: Path) -> int:
    """Copy all that can be read, 4 KB at a time around a bad spot. -> how many bytes couldn't be"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    lost, pos = 0, 0
    with open(src, "rb", buffering=0) as f, open(dst, "wb") as o:
        size = os.fstat(f.fileno()).st_size
        while pos < size:
            n = min(1 << 20, size - pos)
            try:
                b = os.pread(f.fileno(), n, pos)
            except OSError:
                b = b""
                for p in range(pos, pos + n, 4096):
                    k = min(4096, size - p)
                    try:
                        b += os.pread(f.fileno(), k, p).ljust(k, b"\0")
                    except OSError:
                        b += b"\0" * k
                        lost += k
            if not b:
                break
            o.write(b)
            pos += len(b)
    return lost


def sound(p: Path, name: str) -> bool:
    """Does what was read past the drive's check make sense from end to end? Only for kinds of file where that can be told."""
    n = name.lower()
    try:
        if keep.is_db(p):
            return not keep.opens(p)
        if n.endswith((".jsonl", ".json", ".txt", ".md", ".csv", ".py", ".html", ".css", ".js", ".toml", ".yaml", ".yml", ".ini", ".env", ".key", ".pem", ".service")):
            t = p.read_bytes().decode("utf-8")
            if "\0" in t or not t.strip():
                return False
            if n.endswith(".jsonl"):
                for ln in t.splitlines():
                    if ln.strip():
                        json.loads(ln)
            if n.endswith(".json"):
                json.loads(t)
            if n.endswith(".py"):
                compile(t, name, "exec", dont_inherit=True)
            return True
    except (OSError, ValueError, SyntaxError):
        pass
    return False


# ---- what goes in ------------------------------------------------------------------------------------------------------------------------------------
def files(home: Path, tops: Iterable[str], bad: List[str]) -> List[str]:
    out: Dict[str, None] = {}

    def lost(e: OSError) -> None:
        if e.errno != 2:
            bad.append(os.path.relpath(e.filename or home, home) + "/")
    for t in tops:
        p = home / t
        if p.is_symlink() or p.is_file():
            out[t] = None
            continue
        for d, dirs, names in os.walk(p, onerror=lost):
            r = os.path.relpath(d, home)
            links = [x for x in dirs if os.path.islink(os.path.join(d, x))]
            dirs[:] = sorted(x for x in dirs if x not in links and not HEAVY.search(f"{r}/{x}"))
            for f in sorted(names) + links:
                q = os.path.join(d, f)
                try:
                    if os.path.islink(q) or os.path.isfile(q):
                        out[f"{r}/{f}"] = None
                except OSError:
                    out[f"{r}/{f}"] = None
    return list(out)


def tops(home: Path) -> Tuple[List[str], List[str]]:
    """STUMF's own places, and the big older backups that only go in when there is room (the newest one always does)."""
    L = [x for x in sorted(os.listdir(home)) if "stumf" in x.lower() and x != "stumf-backups"] + [x for x in SIGNINS if os.path.lexists(home / x)]
    b = home / "stumf-backups"
    old = [f"stumf-backups/{x}" for x in sorted(os.listdir(b), reverse=True)] if b.is_dir() else []
    return L + old[:1], old[1:]


def size(home: Path, L: Iterable[str]) -> int:
    n = 0
    for f in L:
        try:
            n += os.lstat(home / f).st_size
        except OSError:
            pass
    return n


def code_state(app: Path) -> Dict[str, Any]:
    """His code on that PC: how many changes were never sent to GitHub, and can the drive still read all of them?"""
    if not (app / ".git").exists():
        return {}

    def git(*a: str, timeout: float = 1200) -> Any:
        return run("git", "-c", "safe.directory=*", "-C", app, *a, timeout=timeout)
    mine = ("rev-list", "--branches", "HEAD", "--not", "--remotes")
    n = git(*mine, "--count").stdout.strip()
    f = git("fsck", "--full", "--no-dangling", "--no-progress")
    broken = set(re.findall(r"\b([0-9a-f]{40})\b", "\n".join(re.sub(r"\b([0-9a-f]{2})/([0-9a-f]{38})\b", r"\1\2", x) for x in (f.stdout + f.stderr).splitlines() if not re.match(r"notice|dangling|unreachable", x))))
    if f.returncode < 0:                          # git dies ("Bus error") at a spot the drive can't read, so which files are they?
        for x in keep._walk(app / ".git"):
            try:
                with open(x, "rb") as o:
                    while o.read(1 << 20):
                        pass
            except OSError:
                m = re.search(r"/objects/([0-9a-f]{2})/([0-9a-f]{38})$", str(x))
                broken.add("".join(m.groups()) if m else "*" if "/objects/" in str(x) else "older")       # * a whole pack: it can hold anything
    own = git(*mine, "--objects")
    hit = broken & {"*", *(x[:40] for x in own.stdout.splitlines())} if not own.returncode else broken
    unsaved = [x for x in git("status", "--porcelain", "--untracked-files=normal").stdout.splitlines() if x.strip()]
    return {"mine": int(n) if n.isdigit() else -1, "unsaved": len(unsaved), "broken": len(broken) or int(bool(f.returncode)), "hurt": bool(hit) or bool(own.returncode)}


def code_line(c: Dict[str, Any]) -> str:
    if not c:
        return ""
    n = c["mine"]
    t = "STUMF's own code: " + ("how many changes are only on this PC can't be told" if n < 0 else f"{n:,} change{'' if n == 1 else 's'} that {'is' if n == 1 else 'are'} only on this PC" if n else "everything is on GitHub too") + (
        f", and {c['unsaved']} file{'' if c['unsaved'] == 1 else 's'} he hasn't put in a change yet" if c["unsaved"] else "")
    if not c["broken"]:
        return t + ". All of it can be read."
    return t + (". Part of their history can't be read from the drive; the files as they are now come along as one step." if c["hurt"] else ". The drive can't read some older parts, but GitHub has those. All of this PC's own changes can be read.")


# ---- the copy ------------------------------------------------------------------------------------------------------------------------------------------
def restic(repo: Path, phrase: str, *a: Any, cwd: Any = None, each: Optional[Callable[[Dict[str, Any]], None]] = None, timeout: float = 6 * 3600) -> Tuple[int, List[Dict[str, Any]], str]:
    """-> code, its lines, what went wrong. The passphrase goes in the program's own environment, which only the administrator can see."""
    env = {**os.environ, "RESTIC_PASSWORD": phrase, "RESTIC_PROGRESS_FPS": "1", "GOMAXPROCS": "2"}
    a = (*a, "--no-lock") if a[0] in ("check", "ls", "restore") else a         # reading opens the stick read-only, where it would wait a quarter of an hour for a lock file
    with subprocess.Popen(["restic", "-r", str(repo), "--no-cache", "--json", *[str(x) for x in a]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="surrogateescape", cwd=cwd, env=env) as p:
        try:
            return _read(p, each, time.time() + timeout)
        except BaseException:
            p.kill()
            raise


def _read(p: Any, each: Optional[Callable[[Dict[str, Any]], None]], end: float) -> Tuple[int, List[Dict[str, Any]], str]:
    L: List[Dict[str, Any]] = []
    other: List[str] = []
    for ln in p.stdout:
        try:
            d = json.loads(ln)
        except ValueError:
            d = None
        if not isinstance(d, dict):
            other.append(ln.strip())
        elif d.get("message_type") == "status":
            if each:
                each(d)
        else:
            L.append(d)
        if time.time() > end:
            p.kill()
    return p.wait(), L, " ".join(other[-4:])[-300:]


def _put(repo: Path, phrase: str, at: Path, L: List[str], tag: str, each: Optional[Callable[[Dict[str, Any]], None]]) -> List[str]:
    """Files under `at` into the copy. -> the ones the drive couldn't read"""
    RUN.mkdir(parents=True, exist_ok=True)
    f = RUN / "copy-list"
    f.write_bytes(b"\0".join(os.fsencode(x) for x in L) + b"\0")
    try:
        code, out, why = restic(repo, phrase, "backup", "--files-from-raw", f, "--tag", tag, "--host", "stumf", cwd=at, each=each)
    finally:
        f.unlink(missing_ok=True)
    if code not in (0, 3):
        full = shutil.disk_usage(repo.parent).free < 50_000_000
        raise Stop("The stick is full, so the copy isn't complete." if full else "The copy couldn't be written to the stick. " + why)
    here = str(at) + "/"
    return sorted({(x.get("item") or "").removeprefix(here).lstrip("/") for x in out if x.get("message_type") == "error"} - {""})


def listed(repo: Path, phrase: str, tag: str) -> Dict[str, int]:
    code, L, why = restic(repo, phrase, "ls", "latest", "--tag", tag)
    if code:
        raise Stop("The copy can't be read back from the stick. " + why)
    return {x["path"].lstrip("/"): int(x.get("size") or 0) for x in L if x.get("struct_type") == "node" and x.get("type") != "dir"}


def _digest(repo: Path, phrase: str, rel: str, tag: str) -> str:
    h = hashlib.sha256()
    with subprocess.Popen(["restic", "-r", str(repo), "--no-cache", "--no-lock", "dump", "latest", "--tag", tag, "/" + rel], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={**os.environ, "RESTIC_PASSWORD": phrase}) as p:
        assert p.stdout
        while b := p.stdout.read(1 << 20):
            h.update(b)
    return h.hexdigest() if p.returncode == 0 else ""


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{round(n / 1e6)} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


def save(i: Dict[str, Any], phrase: str, say: Callable[[str], None] = print, opened: Any = None) -> Dict[str, Any]:
    """The whole thing. Nothing on the PC is changed. `opened`: onto.opened. A copy that broke off doesn't stay on the stick under a good copy's name."""
    name = f"{NAME} {time.strftime('%Y-%m-%d %H%M%S')}"
    try:
        return _save(i, phrase, say, opened, name)
    except BaseException:
        try:
            with live.stick_files(True) as d:
                if (d / name).is_dir():
                    os.rename(d / name, d / name.replace(NAME, "STUMF copy that is not whole"))
        except (Stop, OSError):
            pass
        raise


def _save(i: Dict[str, Any], phrase: str, say: Callable[[str], None], opened: Any, name: str) -> Dict[str, Any]:
    if len(phrase) < LEAST:
        raise Stop(f"The passphrase needs at least {LEAST} letters.")
    if not shutil.which("restic"):
        raise Stop("The program that locks the copy isn't here.")
    damaged: List[str] = []
    seen = [0.0]

    def each(d: Dict[str, Any]) -> None:
        if time.time() - seen[0] > 2:
            seen[0] = time.time()
            say(f"Copying: {100 * float(d.get('percent_done') or 0):.0f}%")
    with opened(i, False) as root:
        home = root / "home" / i["user"]
        say("Looking for everything of STUMF. Nothing on this PC is changed.")
        first, older = tops(home)
        k = keep.Keep(home, i["home_path"], root).look()
        docs = [x["path"] for x in k["used"] + k["unsure"]]
        L = files(home, first + docs, damaged)
        away = files(root, [x["path"].lstrip("/") for x in k["outside"] if not keep.VENDOR.match(x["path"])], [])
        code = code_state(home / "stumf/STUMF.v2")
        if code:
            say(code_line(code))
        need = size(home, L) + size(root, away)
        with live.stick_files(True) as d:
            room = shutil.disk_usage(d).free - 300_000_000
            if need > room:
                raise Stop(f"The copy needs {gb(need)}, and the stick has {gb(max(0, room))} free. Take something off the stick and try again.")
            for b in older:                      # his older backups, as far as there is room
                more = files(home, [b], damaged)
                n = size(home, more)
                if need + n < room * .9:
                    L, need = L + more, need + n
            repo = d / name
            say(f"Copying {len(L) + len(away):,} files, {gb(need)}, to the stick.")
            code_, _o, why = restic(repo, phrase, "init")
            if code_:
                raise Stop("The stick can't be written to. " + why)
            (d / name / "READ ME.txt").write_text(README.format(when=time.strftime("%Y-%m-%d %H:%M"), model=i["model"], name=name).replace("\n", "\r\n"), encoding="utf-8")
            damaged += _put(repo, phrase, home, L, "stumf", each)
            if away:
                damaged += ["/" + x for x in _put(repo, phrase, root, away, "outside", each)]
        sums = {}
        for r in (".stumf/config.json", ".stumf/secret.key"):
            try:
                sums[r] = hashlib.sha256((home / r).read_bytes()).hexdigest()
            except OSError:
                pass
        want = {r: 0 if (home / r).is_symlink() else os.lstat(home / r).st_size for r in L if os.path.lexists(home / r)}
    damaged = sorted(set(damaged))
    got: Dict[str, Any] = {}
    if damaged:                                  # what lies on the drive, past its own check
        say(f"{len(damaged)} files can't be read the normal way. Getting out of them what is there.")
        shutil.rmtree(SAVED, ignore_errors=True)
        try:
            with raw_home(i) as h:
                left = shutil.disk_usage(RUN).free * .5
                for r in damaged:
                    if r.startswith("/") or r.endswith("/") or not (h / r).is_file() or (h / r).stat().st_size > left:
                        continue
                    left -= (h / r).stat().st_size
                    lost = raw_copy(h / r, SAVED / r)
                    got[r] = "whole" if not lost and sound(SAVED / r, r) else f"{gb(lost)} of it is gone" if lost else "all of it, but it can't be told whether every letter is right"
            if got:
                with live.stick_files(True) as d:
                    _put(d / name, phrase, SAVED, sorted(got), "damaged", None)
        except (Stop, OSError) as e:             # everything that can be read is in the copy already; the list says what isn't
            say(str(e))
            got = {}
        finally:
            shutil.rmtree(SAVED, ignore_errors=True)
    say("Reading all of it back from the stick.")
    os.sync()
    try:
        Path("/proc/sys/vm/drop_caches").write_text("3")          # from the stick, not from memory
    except OSError:
        pass
    with live.stick_files() as d:
        repo = d / name
        code_, out, why = restic(repo, phrase, "check", "--read-data")
        if code_:
            raise Stop("The copy didn't come back from the stick the way it was written, so don't count on it. Try another stick. " + why)
        have = listed(repo, phrase, "stumf")
        miss = [r for r, n in want.items() if r not in damaged and have.get(r, -1) != n and not (n == 0 and r in have)]
        for r, s in sums.items():
            if r not in damaged and _digest(repo, phrase, r, "stumf") != s:
                miss.append(r)
        used = sum(f.stat().st_size for f in repo.rglob("*") if f.is_file())
    if miss:
        raise Stop(f"{len(miss)} files aren't the same in the copy, so don't count on it: " + ", ".join(miss[:5]))
    note("live", "Saved a locked copy of STUMF onto the stick.", True)
    return {"name": name, "files": len(have), "size": need, "on_stick": used, "damaged": [{"path": r, "got": got.get(r, "nothing could be read")} for r in damaged], "code": code_line(code)}


def words(r: Dict[str, Any]) -> str:
    t = f"{r['files']:,} files of STUMF, {gb(r['size'])}, are on the stick in \"{r['name']}\", locked. All of it was read back and is the same."
    if r["code"]:
        t += "\n" + r["code"]
    if r["damaged"]:
        t += f"\n\nThis PC's drive can't read {len(r['damaged'])} files the normal way:\n" + "\n".join(f"  {x['path']}: {x['got']}" for x in r["damaged"][:40]) + (f"\n  and {len(r['damaged']) - 40} more" if len(r["damaged"]) > 40 else "")
    return t


def main(a: List[str]) -> int:
    """stumf-os safe-copy [--window] | open NAME FOLDER | list NAME"""
    import getpass
    import sys

    from . import onto
    if onto.by_stumf():
        raise Stop("Only the owner makes or opens this copy. STUMF himself can't.")
    if a and a[0] in ("open", "list"):
        p = Path(a[1])
        phrase = sys.stdin.readline().rstrip("\n") if not sys.stdin.isatty() else getpass.getpass("Passphrase: ")

        def do(repo: Path) -> int:
            if a[0] == "list":
                code, L, why = restic(repo, phrase, "ls", "latest")
                print("\n".join(x["path"] for x in L if x.get("path")))
            else:
                for tag, sub in (("stumf", ""), ("outside", "outside the home folder"), ("damaged", "read past the drive's check")):
                    code, L, why = restic(repo, phrase, "restore", "latest", "--tag", tag, "--target", Path(a[2]) / sub, "--verify")
                    if code and tag == "stumf":
                        break
                    code = 0
            if code:
                raise Stop("It couldn't be opened. " + ("The passphrase isn't right." if "wrong password" in why or code == 12 else why))
            print("Opened, and every file was checked." if a[0] == "open" else "")
            return 0
        if p.exists():
            return do(p)
        with live.stick_files() as d:
            return do(d / a[1])
    if not live.is_live():
        raise Stop("This is for the USB stick. On the PC itself STUMF makes his own backups.")
    w = onto.Window() if "--window" in a else onto.Words()
    try:
        L = onto.find()
        if not L:
            raise Stop("Your STUMF isn't on this PC, so there's nothing to copy.")
        offer(L[0], w)
        return 0
    except Stop as e:
        if "--window" not in a:
            raise
        w.show("stop", t=str(e))
        return 1


@contextmanager
def _until_closed(window: bool) -> Iterator[None]:
    """Closing the window, or Stop in it, ends the copy too, so nothing still writes to a stick he is about to pull out."""
    over = threading.Event()

    def watch() -> None:
        p = select.poll()
        p.register(0, select.POLLHUP)
        while not over.is_set():
            if any(e & (select.POLLHUP | select.POLLERR) for _f, e in p.poll(500)):
                if not over.is_set():
                    os.kill(os.getpid(), signal.SIGINT)
                return
    if window:
        threading.Thread(target=watch, daemon=True).start()
    try:
        yield
    except KeyboardInterrupt:
        raise Stop("Stopped. The copy isn't whole, so it's marked that way on the stick.") from None
    finally:
        over.set()


def offer(i: Dict[str, Any], w: Any, back: bool = False) -> bool:
    """Ask for the passphrase, make the copy, say what came of it. False when he stopped."""
    from . import onto
    q = f"Passphrase for the copy, at least {LEAST} letters. Without it nobody gets in, not even you (Enter: stop): "
    a = str(w.ask(q, "lock", least=LEAST, pc={k: i[k] for k in ("model", "size", "name", "user")}, back=back)).strip("\r\n")
    if not a:
        if back:
            return False
        raise Stop("Nothing was changed.")
    with _until_closed(isinstance(w, onto.Window)):
        r = save(i, a, w.say, onto.opened)
    w.say("\n" + words(r))
    w.ask("Press Enter to go on: ", "saved", words=words(r), damaged=r["damaged"], back=back)
    return True
