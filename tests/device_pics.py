"""Pictures of the first start and of the plain desktop, page by page, with made-up answers from the system:  python3 tests/device_pics.py FOLDER
The tests (test_plain.py) use the same made-up PC."""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STUMFOS_SHARE", str(ROOT / "image/overlay/usr/share/stumf-os"))
os.environ.setdefault("STUMF_LOGIN_ART", str(ROOT / "image/overlay/usr/share/stumf-os/login"))

PC = {"cpu": "Intel Celeron N5095", "cores": 4, "threads": 4, "ghz": 2.9, "flags": ["sse4_2"], "ram_mb": 15770, "gpus": [{"name": "UHD Graphics", "maker": "Intel", "vram_mb": 0, "driver": "i915", "shared": True}], "disk_free_mb": 412000, "laptop": False, "ac": True}
WEAK = {**PC, "cpu": "Intel Atom x5-Z8350", "cores": 4, "threads": 4, "ghz": 1.0, "ram_mb": 1880, "disk_free_mb": 9000, "laptop": True, "ac": False}
STRONG = {**PC, "cpu": "AMD Ryzen 7 5800X", "cores": 8, "threads": 16, "ghz": 4.85, "flags": ["avx", "avx2"], "ram_mb": 31900, "gpus": [{"name": "GeForce RTX 3070", "maker": "NVIDIA", "vram_mb": 8192, "driver": "nouveau", "shared": False}]}
BEAST = {**PC, "cpu": "AMD Ryzen Threadripper PRO 7995WX", "cores": 96, "threads": 192, "ghz": 5.1, "flags": ["avx", "avx2", "avx512"], "ram_mb": 515000, "disk_free_mb": 7400000,
         "gpus": [{"name": "GeForce RTX 4090", "maker": "NVIDIA", "vram_mb": 24564, "driver": "nouveau", "shared": False}, {"name": "GeForce RTX 4090", "maker": "NVIDIA", "vram_mb": 24564, "driver": "nouveau", "shared": False}]}
WORD = "7KQ2-M9XD-4TVB"


def shares(**kw):
    """What lend.state() says, in its own words."""
    from stumfos import lend_core
    d = {"here": True, "on": True, "paired": True, "waiting": False, "who": "Sam", "percent": 30, "why": "in use", "until": 0, "pause": "", "said": "", "pipe": "ready", "waited": 0, "stopped": False, "done": {"jobs": 12, "secs": 340}, **kw}
    return {**d, "short": lend_core.short(d), "text": lend_core.sentence(d)}


PAIRED = shares()
PAUSED = shares(percent=0, why="paused", pause="hours", until=time.time() + 3600)
NOBODY = shares(paired=False, who="", percent=0, why="off", done={"jobs": 0, "secs": 0}, pipe="")
WAITING = {**NOBODY, "waiting": True}
WAITING = shares(**{k: WAITING[k] for k in ("paired", "waiting", "who", "percent", "why", "done")})
NETS = {"on": True, "now": "Harbor Cafe", "cable": False, "internet": True, "saved": {"Harbor Cafe", "Home 5G"},
        "list": [{"name": "Harbor Cafe", "signal": 82, "locked": True}, {"name": "Home 5G", "signal": 61, "locked": True}, {"name": "Printer-Setup", "signal": 40, "locked": False}, {"name": "A very long network name with everything in it 2.4", "signal": 22, "locked": True}]}
OUTS = [{"id": "eDP-1", "name": "Built-in screen", "on": True, "mode": "1920x1080", "sizes": ["1920x1080", "1600x900", "1280x720"], "scale": 1.0, "turn": "normal"}]
MICS = [{"id": "m", "name": "Built-in microphone", "on": True, "there": None}]
SPEAKERS = [{"id": "a", "name": "Speakers", "on": True, "there": True}, {"id": "b", "name": "Living room TV (HDMI)", "on": False, "there": False}]


def app(i, name, group, about="", icon=""):
    return {"id": i, "name": name, "about": about, "icon": icon, "exec": "true", "terminal": False, "hidden": False, "wm": "", "file": "", "dir": "", "group": group, "words": ""}


APPS = [app("chromium-browser", "Chromium", "Internet", "Browse the web", "chromium-browser"), app("pcmanfm-qt", "File manager", "System", "Folders and drives", "system-file-manager"), app("featherpad", "Notes", "Office", "Write text"),
        app("lximage-qt", "Pictures", "Create"), app("foot", "Terminal", "Code"), app("mpv", "Videos and music", "Create"), app("stumf-check-pc", "Check this PC", "System"), app("drab", "DrabScan", "System"), app("w", "LibreOffice Writer", "Office", "Letters")]
WINDOWS = [{"id": 1, "title": "Weather for the weekend - Chromium", "app": "chromium-browser", "front": True, "small": False, "full": False}, {"id": 2, "title": "Shopping list", "app": "featherpad", "front": False, "small": False, "full": False},
           {"id": 3, "title": "Settings", "app": "stumf-settings", "front": False, "small": True, "full": False}]


def made_up(paired=PAIRED, hardware=PC, home=None):
    """Every answer a page asks the system for, made up. Use as `with made_up():`."""
    from contextlib import ExitStack
    from stumfos import apps, daemon, device, kit, lend_ui, live, pcsound, plain, plain_pages, power, store
    x = ExitStack()
    d = home or x.enter_context(tempfile.TemporaryDirectory())
    x.enter_context(mock.patch.dict(os.environ, {"HOME": str(d), "XDG_RUNTIME_DIR": str(d), "XDG_CONFIG_HOME": "", "XDG_DATA_HOME": ""}))
    for n in ("VAR", "RUN"):                                                     # never this computer's own file
        x.enter_context(mock.patch.object(device, n, Path(d)))
    x.enter_context(mock.patch.object(device, "note"))
    now = lambda work, then, on=None: then(_try(work))          # noqa: E731
    for m in (kit, lend_ui, plain, plain_pages, store):
        x.enter_context(mock.patch.object(m, "later", now))
    for o, n, v in ((power, "now", lambda: dict(paired)), (power, "link", lambda line, stick=False: {"ok": True, "said": ""}), (power, "pause", lambda how=1: ""), (power, "resume", lambda: ""), (power, "stop", lambda: ""),
                    (device, "read", lambda *_a: hardware), (plain_pages, "_nets", lambda: NETS), (plain_pages, "outputs", lambda: OUTS), (plain_pages, "light", lambda: 70), (plain_pages, "level", lambda kind="speaker": {"volume": 55, "muted": False}),
                    (plain_pages, "set_level", lambda *_a: None), (plain_pages, "net_now", lambda *_a: {"kind": "wifi", "bars": 3, "wifi": True}), (plain, "charge", lambda *_a: {"percent": 84, "plugged": False, "words": "84%, running on the battery"}),
                    (pcsound, "sockets", lambda _sh, kind: SPEAKERS if kind == "speaker" else MICS), (apps, "listing", lambda hidden=False: APPS), (store, "installed", lambda: ["org.videolan.VLC"]), (live, "network_zone", lambda: "Europe/Lisbon"),
                    (daemon, "ask", lambda job, **k: {"ok": True, "os": {"stumf_os": "0.1.0", "fedora": "44"}, "fedora": {"count": 7}, "settings": {"auto_os": True}, "state": {}} if job != "device" else {"ok": True, "state": {k: str(v) for k, v in k.items()}}),
                    (plain_pages, "running", lambda: [{"name": "chromium-browser", "mb": 812.0, "pids": []}, {"name": "featherpad", "mb": 41.0, "pids": []}]), (plain.Desktop, "can_chat", lambda _s: True),
                    (plain_pages, "zones", lambda *_a: ["America/New_York", "America/Los_Angeles", "Asia/Tokyo", "Europe/Lisbon", "Europe/Paris", "UTC"])):
        x.enter_context(mock.patch.object(o, n, v))
    return x


def _try(f):
    try:
        return f()
    except Exception as e:
        return e


def main(out):
    from PySide6.QtCore import QPoint, QSize
    from PySide6.QtGui import QFont, QGuiApplication, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    from stumfos import first, kit, lend_ui, plain, plain_pages, store
    a = QApplication.instance() or QApplication([])
    kit.fonts()
    a.setFont(QFont("Inter"))
    out.mkdir(parents=True, exist_ok=True)
    only = sys.argv[2] if len(sys.argv) > 2 else ""

    def settle(n=4):
        for _ in range(n):
            a.processEvents()
            time.sleep(.01)

    def save(size, name, *parts):
        im = kit.scene("night", size.width(), size.height()) if len(parts) == 1 else QImage(size, QImage.Format.Format_RGB32)
        q = QPainter(im)
        for w, at in parts:
            settle(2)
            w.render(q, at)
        q.end()
        im.save(str(out / f"{size.width()}x{size.height()}-{name}.png"))
    for size in (QSize(1366, 768), QSize(1920, 1080)):
        with made_up(), mock.patch.object(plain.Desktop, "screen_size", lambda _s: size):
            if not only or only in "desktop":
                d = plain.Desktop(talk=False)
                wall = plain.Wall(d)
                wall.resize(size)
                d.bar.setFixedSize(size.width(), plain.TALL)
                d.front = 1
                d.bar.windows(WINDOWS)
                for w in (wall, d.bar):
                    w.show()
                settle()
                d.bar.power(d.shared)
                back = [(wall, QPoint(0, 0)), (d.bar, QPoint(0, 0))]
                save(size, "desktop", *back)
                d.apps.up()
                save(size, "apps", *back, (d.apps, QPoint(8, 56)))
                d.apps.q.setText("zebra")
                save(size, "apps-none", *back, (d.apps, QPoint(8, 56)))
                d.apps.shut()
                for k in ("more", "quick", "clock", "power"):
                    d.right.open(k)
                    save(size, "bar-" + k, *back, (d.right, QPoint(size.width() - d.right.width() - 8, 56)))
                for n, s in (("sharing", PAIRED), ("paused", PAUSED), ("waiting", WAITING)):
                    d.shared = s
                    d.right.open("more")
                    d.right.menu()
                    m = a.activePopupWidget()
                    save(size, "bar-more-" + n, *back, (d.right, QPoint(size.width() - d.right.width() - 8, 56)), (m, QPoint(size.width() - m.width() - 8, 110)))
                    m.close()
                d.right.shut()
                d.note.say(1, "STUMF OS", "Screenshot saved", "It's in Pictures and on the clipboard.", 0, False)
                save(size, "note", *back, (d.note, QPoint(size.width() - 368, 56)))
            if not only or only in "settings":
                s = plain.Settings(size)
                s.show()
                for k, _p, _c in plain_pages.PAGES:
                    s.go(k)
                    save(size, "settings-" + k, (s, QPoint((size.width() - s.width()) // 2, 80)))
                s.made["wifi"].page.ask(NETS["list"][3], False)
                s.go("about")
                s.made["about"].page.sure.show()
                save(size, "settings-about-mine", (s, QPoint((size.width() - s.width()) // 2, 80)))
                s.nav["wifi"].setChecked(True)
                s.st.setCurrentWidget(s.made["wifi"])
                save(size, "settings-wifi-password", (s, QPoint((size.width() - s.width()) // 2, 80)))
                w = store.Store()
                w.resize(860, min(680, size.height() - 110))
                w.show()
                settle()
                L = w.findChildren(store.Item)
                L[0].bar.show()
                L[0].b.setText("Stop")
                L[0].step(45)
                save(size, "store", (w, QPoint((size.width() - w.width()) // 2, 80)))
        for n, x in (("no", NOBODY), ("waiting", WAITING), ("paused", PAUSED)):
            with made_up(x):
                if not only or only in "settings":
                    s = plain.Settings(size)
                    s.show()
                    s.go("sharing")
                    save(size, "settings-sharing-" + n, (s, QPoint((size.width() - s.width()) // 2, 80)))
        if only and only not in "first":
            continue
        for name, pc in (("weak", WEAK), ("fine", PC), ("strong", STRONG), ("beast", BEAST)):
            with made_up(NOBODY, pc):
                f = first.First(pc, ask=True, live=name == "weak")
                f.resize(size)
                f.show()
                settle()
                if name in ("fine", "beast"):
                    f.jump("reading", 3)
                    save(size, f"first-{name}-reading", (f, QPoint(0, 0)))
                f.jump("line")
                save(size, f"first-{name}-line", (f, QPoint(0, 0)))
                if name in ("weak", "fine"):
                    for p in ("whose", "word", "shared"):
                        f.jump(p)
                        settle()
                        save(size, f"first-{name}-{p}", (f, QPoint(0, 0)))
                    f.jump("word")
                    w = f.findChildren(lend_ui.Word)[-1]
                    w.f.setText("7kq2m9x" if name == "weak" else "7kq2m9xd4tvb")
                    w.f.typed(w.f.text())
                    settle()
                    save(size, f"first-{name}-word-typed", (f, QPoint(0, 0)))
                    for n, x in (("waiting", WAITING), ("linked", PAIRED)):
                        f.shared(x)
                        f.told(x)
                        settle()
                        save(size, f"first-{name}-{n}", (f, QPoint(0, 0)))
                f.stop()


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/pics"))
