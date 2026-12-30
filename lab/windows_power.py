"""STUMF Power on a real Windows: puts it on with its one PowerShell line, links it over the public relays with an owner on the same computer, asks a real small AI, lets it update
itself, measures both shares, pauses it, starts it again, takes it off and looks what's left. For a computer that's thrown away afterwards (.github/workflows/windows.yml).
    python lab/windows_power.py FILES PIPE OUT
FILES: a folder with one folder `real` (a version with a small real AI) and one `burn` (a newer version whose AI is tests/stand_brain.py), both from windows/build.py --at
http://127.0.0.1:8123/. PIPE: stumf-pipe.exe for the owner's side. OUT: where pictures, logs and numbers go."""
import ctypes
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stumfos import lend_client as C                     # noqa: E402

FILES, PIPE, OUT = Path(sys.argv[1]).resolve(), str(Path(sys.argv[2]).resolve()), Path(sys.argv[3]).resolve()
HOME = Path(os.environ["LOCALAPPDATA"]) / "STUMF Power"
NAME = "STUMF Power"
QUIET = 15
OWNER = Path(tempfile.mkdtemp())
CORES = os.cpu_count()
os.environ.update(STUMF_POWER_LIST="http://127.0.0.1:8123/power.json", STUMF_POWER_QUIET=str(QUIET), STUMF_LEND_TEST_HAS="1")
os.environ.pop("PSMODULEPATH", None)                    # GitHub's own PowerShell is a newer one, and Windows' own doesn't find its parts with that
bad, marks = [], []


def check(what, ok, more=""):
    line = f"{'ok   ' if ok else 'FAULT'} {what}{': ' + str(more) if more != '' else ''}"
    print(line, flush=True)
    marks.append(line)
    if not ok:
        bad.append(what)
    return ok


def ps(t, timeout=300):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", t], capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    return (r.stdout + r.stderr).strip()


def put(*words):
    t = ps(f"& ([scriptblock]::Create((Get-Content -Raw -LiteralPath '{ROOT / 'tools/power.ps1'}'))) " + " ".join(words), 900)
    print(t, flush=True)
    return t


def app():
    return max(HOME.glob(f"app-*/{NAME}.exe"), key=lambda f: f.stat().st_mtime)


def tell(*words):
    r = subprocess.run([str(app()), *words], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": r.stdout + r.stderr, "code": r.returncode}


def wait(f, seconds, every=1.0):
    end = time.monotonic() + seconds
    while True:
        r = f()
        if r or time.monotonic() > end:
            return r
        time.sleep(every)


def ours():
    """[(pid, name, seconds of processor time, shown name)] of every program that runs from its folder."""
    t = ps(f"Get-Process | Where-Object {{ $_.Path -and $_.Path.StartsWith('{HOME}\\', 'OrdinalIgnoreCase') }} | ForEach-Object {{ '{{0}}|{{1}}|{{2}}|{{3}}|{{4}}' -f $_.Id, $_.ProcessName, $_.CPU, $_.Description, $_.PriorityClass }}")
    return [x.split("|") for x in t.splitlines() if x.count("|") == 4]


def key(path, name=None):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0] if name else True
    except OSError:
        return None


def times():
    """(idle, all) seconds of all processors together."""
    a, b, c = (ctypes.c_ulonglong() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(a), ctypes.byref(b), ctypes.byref(c))
    return a.value / 1e7, (b.value + c.value) / 1e7


def used(pid):
    """Seconds of processor time this program used so far, asked straight from Windows: a look through PowerShell takes seconds while the PC is busy."""
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, int(pid))
    t = [ctypes.c_ulonglong() for _ in range(4)]
    ok = h and k.GetProcessTimes(ctypes.c_void_p(h), *(ctypes.byref(x) for x in t))
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
    return (t[2].value + t[3].value) / 1e7 if ok else 0.0


def share_of(seconds=12):
    """Percent of all processors its programs really used, by their own clocks and by the whole PC's."""
    pids = [p[0] for p in ours()]
    a, i, t = [used(p) for p in pids], times(), time.monotonic()
    time.sleep(seconds)
    b, j, s = [used(p) for p in pids], times(), time.monotonic() - t
    return round(100 * sum(max(0.0, y - x) for x, y in zip(a, b)) / s / CORES, 1), round(100 * (1 - (j[0] - i[0]) / (j[1] - i[1])), 1)


class Somebody(threading.Thread):
    """Moves the mouse a little every second, as somebody at the PC does."""

    def __init__(self):
        super().__init__(daemon=True)
        self.over = threading.Event()

    def run(self):
        n = 1
        while not self.over.wait(1):
            ctypes.windll.user32.mouse_event(1, n, n, 0, 0)
            n = -n

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_a):
        self.over.set()


def picture(name):
    f = OUT / f"{name}.png"
    print(ps("Add-Type -AssemblyName System.Windows.Forms, System.Drawing; $b = [Windows.Forms.SystemInformation]::VirtualScreen; $i = New-Object Drawing.Bitmap $b.Width, $b.Height; "
             f"[Drawing.Graphics]::FromImage($i).CopyFromScreen($b.Location, [Drawing.Point]::Empty, $b.Size); $i.Save('{f}')")[-300:])
    print("picture", name, f.stat().st_size if f.exists() else "none", flush=True)


def press_icon():
    """What a press on the icon does, from another program."""
    d = app().parent
    return subprocess.run([str(next(HOME.glob("python-*/python.exe"))), "-c", f"import sys; sys.path.insert(0, r'{d}'); from power import tray; print(tray.press('{NAME}'))"], capture_output=True, text=True, timeout=30).stdout.strip()


def serve(folder):
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 8123), functools.partial(H, directory=str(folder)))
    threading.Thread(target=s.serve_forever, daemon=True).start()


def question(dev, box, **d):
    box.append(C.ask(dev, [{"role": "user", "content": json.dumps(d)}], 50))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    now = Path(tempfile.mkdtemp())
    for f in (FILES / "real").iterdir():
        shutil.copy(f, now)
    serve(now)
    rules = lambda: ps("(Get-NetFirewallApplicationFilter | Where-Object { $_.Program -like '*STUMF Power*' } | Measure-Object).Count")       # noqa: E731

    word = C.new_word()
    line = C.line(word, PIPE, OWNER)
    check("the one line puts it on", "READY" in put(f"'{line}'"))
    P = ours()
    check("its own name in Task Manager", any(p[3] == NAME for p in P), P)
    check("Startup apps", str(app()) in str(key(r"Software\Microsoft\Windows\CurrentVersion\Run", NAME)))
    check("Installed apps", key(rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}", "DisplayName") == NAME)
    d = tell("state")
    check("it waits for its STUMF", d.get("waiting") or d.get("paired"), d)
    dev = wait(lambda: C.visit_desk(word, "Sam", PIPE, OWNER), 240, 3)
    if not check("linked through the public relays", dev):
        return
    s = wait(lambda: (lambda x: x if x.get("ok") else None)(C.state(dev)), 90, 2) or {}
    check("its STUMF sees it", s.get("system") == "Windows" and s.get("pc") == dev["pc"], s)
    u = ps("(Get-CimInstance Win32_ComputerSystemProduct).UUID").lower()
    print("the number Windows' own tools show:", u, flush=True)

    # the AI: its program and a small real model come by themselves
    s = wait(lambda: (lambda x: x if x.get("ai", {}).get("state") in ("ready", "running") else print(x.get("ai"), x.get("share"), flush=True))(C.state(dev)), 1500, 15) or {}
    if check("a real AI is here", s, s.get("ai")):
        r = C.ask(dev, [{"role": "user", "content": "What colour is the sky on a clear day? One word."}], 60)
        check("it answers", r.get("ok") and "blue" in r["text"].lower(), r)
        box = []
        t = threading.Thread(target=lambda: box.append(C.ask(dev, [{"role": "user", "content": "A boat sails for 900 days. Write the number of every day."}], 1500, {"type": "array", "items": {"type": "integer"}, "minItems": 600})))      # a shape it can't end early
        t.start()
        time.sleep(6)
        print("share while the real AI writes, nobody there (it uses the real cores only):", share_of(4), ours(), flush=True)
        L = ps("(Get-Process llama-server).Modules | Where-Object { $_.ModuleName -match '^(msvcp|vcruntime|libomp|ggml|vulkan)' } | ForEach-Object { $_.FileName }").splitlines()
        check("the AI's program brings what it needs along", L and all(str(HOME).lower() in x.lower() for x in L if "msvcp140" in x.lower() or "vcruntime" in x.lower()), L)
        t0 = time.monotonic()
        tell("pause", "1")
        gone = wait(lambda: not [p for p in ours() if p[1] == "llama-server"], 10, .3)
        check("a pause in the middle ends the AI", gone, f"{time.monotonic() - t0:.1f} s")
        t.join(60)
        check("and says so to its STUMF", box and not box[0]["ok"], box and str(box[0])[:300])
        check("while paused it takes nothing", C.ask(dev, [{"role": "user", "content": "x"}], 5).get("why") == "paused")
        tell("resume")
    log = (HOME / "data/log.txt").read_text(encoding="utf-8")
    check("no question in its log", "boat" not in log and "sky" not in log)

    # nobody from outside can knock: only 127.0.0.1 listens, and nothing waits for packets, so Windows' firewall has nothing to ask about
    ids = ",".join(p[0] for p in ours())
    tcp = ps(f"Get-NetTCPConnection -State Listen | Where-Object {{ $_.OwningProcess -in {ids} }} | ForEach-Object {{ $_.LocalAddress }}").split()
    udp = ps(f"Get-NetUDPEndpoint | Where-Object {{ $_.OwningProcess -in {ids} }} | ForEach-Object {{ $_.LocalAddress + ':' + $_.LocalPort }}").split()
    check("listens on 127.0.0.1 only", tcp and set(tcp) <= {"127.0.0.1"}, tcp)
    check("no open UDP port", not udp, udp)
    check("no rule in the firewall", rules() == "0", rules())
    picture("1-screen")
    print("press:", press_icon())
    time.sleep(2)
    picture("2-menu")
    ctypes.windll.user32.keybd_event(0x1b, 0, 0, 0)
    ctypes.windll.user32.keybd_event(0x1b, 0, 2, 0)
    print("where Windows put the icon:", ps("Get-ChildItem 'HKCU:\\Control Panel\\NotifyIconSettings' -ErrorAction SilentlyContinue | ForEach-Object { Get-ItemProperty $_.PSPath } | Where-Object { $_.ExecutablePath -like '*STUMF Power*' } | Format-List ExecutablePath, InitialTooltip, IsPromoted"), flush=True)

    # a newer version: found, checked and used by itself, still linked
    for f in (FILES / "burn").iterdir():
        shutil.copy(f, now)
    (HOME / "data/looked").unlink(missing_ok=True)
    v = wait(lambda: (lambda x: x if x.get("version") == "9.0.0" and x.get("paired") else None)(tell("state")), 240, 5)
    if not check("it updates itself while nobody is there, and stays linked", v, v and v["short"]):
        print(tell("state"))
        put()
    wait(lambda: C.state(dev).get("ok"), 60, 2)
    check("the old version is gone", wait(lambda: len(list(HOME.glob("app-*"))) == 1, 30), [x.name for x in HOME.iterdir()])

    # the share, measured from outside while a program wants every processor
    wait(lambda: C.state(dev).get("share", {}).get("percent") == 100, 60)
    box = []
    t = threading.Thread(target=question, args=(dev, box), kwargs={"say": "x", "burn": 75})
    t.start()
    time.sleep(5)
    idle = share_of()
    check("nobody there: about all of the processor", idle[0] > 90, f"{idle[0]}% (the whole PC {idle[1]}%)")
    with Somebody():
        a = time.monotonic()
        there = wait(lambda: tell("state").get("percent") == 30, 15, .2)
        check("somebody comes: 30%", there, f"seen after {time.monotonic() - a:.1f} s; {tell('state').get('short')}")
        time.sleep(1)
        part = share_of()
        check("measured about 30%", 25 <= part[0] <= 34, f"{part[0]}% (the whole PC {part[1]}%)")
        hogs = [subprocess.Popen([sys.executable, "-S", "-c", "import time\ne = time.time() + 22\nwhile time.time() < e: pass"]) for _ in range(CORES)]
        time.sleep(3)
        busy = share_of()
        check("still about 30% while the PC's own programs want everything", 20 <= busy[0] <= 34, f"{busy[0]}%")
        print(ours(), flush=True)
        [h.wait() for h in hogs]
    check("and all of it again when they've left", wait(lambda: tell("state").get("percent") == 100, QUIET + 10, 1))
    t.join(120)
    check("the job came to its end through all of that", box and box[0].get("ok"), box)

    # as after a new sign-in: what stands in Startup apps is started
    tell("quit")
    check("it ends when it's told", wait(lambda: not ours(), 20), ours())
    subprocess.Popen(key(r"Software\Microsoft\Windows\CurrentVersion\Run", NAME), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    s = wait(lambda: (lambda x: x if x.get("ok") else None)(C.state(dev)), 90, 2) or {}
    check("started again it's the same PC, with nothing typed", s.get("pc") == dev["pc"], s.get("share"))
    check("the line once more mends it", "linked with Sam" in put())
    subprocess.Popen([str(app())])
    time.sleep(3)
    check("only one of it runs", len([p for p in ours() if p[3] == NAME and p[1] == NAME]) <= 3, ours())
    print("Defender:", ps(f"& \"$env:ProgramFiles\\Windows Defender\\MpCmdRun.exe\" -Scan -ScanType 3 -DisableRemediation -File '{HOME}'", 600)[-600:], flush=True)

    # away with it, the way Installed apps does it
    shutil.copy(HOME / "data/log.txt", OUT / "log.txt")
    print(subprocess.run(key(rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}", "UninstallString"), capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL).stdout)
    left = [str(x) for x in HOME.rglob("*")][:5] if HOME.exists() else []
    check("its folder is gone", not HOME.exists(), left or "")
    check("nothing of it runs", not ours(), ours())
    check("nothing of it stands in the registry", not (key(r"Software\Microsoft\Windows\CurrentVersion\Run", NAME) or key(rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}") or key(rf"Software\{NAME}")))
    check("no rule in the firewall was left", rules() == "0")
    check("its STUMF can't reach it any more", not C.state(dev, 40).get("ok"))

    # put on once more, it's the same PC to its STUMF; and off again with what the icon's menu does
    check("put on again", "READY" in put(f"'{line}'"))
    dev = wait(lambda: C.visit_desk(word, "Sam", PIPE, OWNER), 240, 3)
    check("it's the same PC as before", dev and dev["pc"] == s.get("pc"), dev and dev["pc"])
    tell("remove")
    check("Stop and remove in the menu takes it all away", wait(lambda: not HOME.exists() and not key(rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}"), 60), [str(x) for x in HOME.rglob("*")][:5] if HOME.exists() else "")
    check("nothing of it runs then", not ours(), ours())


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    bad.append("the test itself broke off")
finally:
    C.close()
    for f in (HOME / "data/log.txt", HOME / "data/now/get.json"):
        if f.exists():
            shutil.copy(f, OUT / f.name)
            print(f"--- {f.name}\n{f.read_text(encoding='utf-8', errors='replace')[-4000:]}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### STUMF Power on a real Windows\n```\n" + "\n".join(marks) + "\n```\n" + (f"Not right: {', '.join(bad)}\n" if bad else "Everything is right.\n"))
sys.stdout.flush()
os._exit(1 if bad else 0)
