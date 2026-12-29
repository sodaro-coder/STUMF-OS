"""The first start and the plain desktop of somebody else's PC, without a screen: every page is made, says the right thing, and nothing in it can lock anybody out."""
import importlib.util
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import device_pics as P  # noqa: E402
from stumfos import desk, device, power, windows  # noqa: E402

QT = importlib.util.find_spec("PySide6")
OVER = ROOT / "image/overlay"


class Lend:
    """The functions the desktop uses of lend.py."""

    def __init__(self, **kw):
        self.d = {"on": True, "paired": True, "who": "Sam", "percent": 30, "why": "in use", "until": None, "pause": "", "done": {"jobs": 3, "secs": 20}, **kw}
        self.did = []

    def state(self):
        return self.d

    def pause(self, how):
        self.did.append(("pause", how))
        return {"ok": True}

    def resume(self):
        self.did.append(("resume",))
        return {"ok": True}

    def stop(self):
        self.did.append(("stop",))
        return {"ok": False, "error": "It's asleep."}

    def link(self, line, stick=False):
        self.did.append(("link", line, stick))
        return {"ok": True, "note": "The stick can't be written to."}


class Power(unittest.TestCase):
    def test_words_are_the_services_own(self):
        with mock.patch.object(power, "_lend", return_value=Lend(short="Sharing 30% with Sam")):
            d = power.now()
        self.assertEqual((d["short"], d["here"], power.icon(d)), ("Sharing 30% with Sam", True, True))
        for kw, t, more in (({}, "Sharing 30% with Sam", "30% of its power"), ({"percent": 100, "why": "idle"}, "Sharing 100% with Sam", "all of its power"), ({"percent": 0, "why": "battery"}, "Resting: on its battery", "battery"),
                            ({"percent": 0, "why": "hot"}, "Resting: too warm", "cooled"), ({"percent": 0, "why": "memory"}, "Resting: memory is needed here", "memory"), ({"percent": 0, "why": "paused", "pause": "start"}, "Paused until the next start", "Nothing")):
            d = P.shares(**kw)
            self.assertEqual(d["short"], t)
            self.assertIn(more, d["text"])
        self.assertRegex(P.PAUSED["short"], r"^Paused until \d+:\d\d [AP]M$")
        self.assertEqual((P.NOBODY["short"], P.WAITING["short"], P.shares(paired=False, waiting=True, pipe="offline: there is no way to the internet yet")["short"]), ("Not sharing", "Waiting for your STUMF", "Waiting for the internet"))
        self.assertEqual((power.icon(P.NOBODY), power.icon(P.WAITING)), (False, True))

    def test_buttons(self):
        m = Lend()
        with mock.patch.object(power, "_lend", return_value=m):
            self.assertEqual((power.pause(1), power.pause("start"), power.resume(), power.stop()), ("", "", "", "It's asleep."))
            self.assertEqual(power.link("STUMF link X", True), {"ok": True, "said": "The stick can't be written to."})
        self.assertEqual(m.did, [("pause", 1), ("pause", "start"), ("resume",), ("stop",), ("link", "STUMF link X", True)])

    def test_a_broken_part_never_takes_the_desktop_with_it(self):
        with mock.patch.object(power, "_lend", return_value=None):
            self.assertEqual((power.now()["here"], power.icon(power.now())), (False, False))
            self.assertIn("isn't set up", power.pause(1))
        bad = mock.Mock(state=mock.Mock(side_effect=RuntimeError("x")), pause=mock.Mock(side_effect=OSError("gone")))
        with mock.patch.object(power, "_lend", return_value=bad):
            self.assertEqual((power.now()["percent"], power.now()["short"]), (0, "Not sharing"))
            self.assertIn("gone", power.pause(1))


class Screen(threading.Thread):
    """A window manager, as far as the list of windows goes."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.s = socket.socket(socket.AF_UNIX)
        self.s.bind(path)
        self.s.listen(1)
        self.asked = []
        self.go = threading.Event()
        self.start()

    @staticmethod
    def msg(o, op, b=b""):
        return struct.pack("<IHH", o, op, 8 + len(b)) + b

    @staticmethod
    def text(t):
        t = t.encode() + b"\0"
        return struct.pack("<I", len(t)) + t.ljust((len(t) + 3) // 4 * 4, b"\0")

    def window(self, i, title, app, *state):
        return self.msg(self.mgr, 0, struct.pack("<I", i)) + self.change(i, title, app, *state)

    def change(self, i, title, app, *state):
        return self.msg(i, 0, self.text(title)) + self.msg(i, 1, self.text(app)) + self.msg(i, 4, struct.pack(f"<I{len(state)}I", 4 * len(state), *state)) + self.msg(i, 5)

    def run(self):
        c, _ = self.s.accept()
        self.c, buf = c, b""
        while True:
            b = c.recv(4096)
            if not b:
                return
            buf += b
            while len(buf) >= 8:
                o, op, n = struct.unpack_from("<IHH", buf)
                if len(buf) < n:
                    break
                body, buf = buf[8:n], buf[n:]
                if (o, op) == (1, 1):
                    self.reg = struct.unpack("<I", body)[0]
                    for k, name in enumerate(("wl_compositor", "wl_seat", windows.MANAGER), 1):
                        c.sendall(self.msg(self.reg, 0, struct.pack("<I", k) + self.text(name) + struct.pack("<I", 3)))
                elif (o, op) == (1, 0):
                    c.sendall(self.msg(struct.unpack("<I", body)[0], 0, b"\0\0\0\0"))
                elif o == self.reg:
                    new = struct.unpack("<I", body[-4:])[0]
                    if windows.MANAGER.encode() in body:
                        self.mgr = new
                        out = self.window(0xff000001, "STUMF bar", "stumf-desktop") + self.window(0xff000002, "Notes \u00e9", "featherpad", 2) + self.window(0xff000003, "Web", "chromium-browser", 1)
                        c.sendall(out[:50])                         # cut in the middle of a message, as it happens
                        time.sleep(.02)
                        c.sendall(out[50:])
                else:
                    self.asked.append((o, op, len(body)))


class Windows(unittest.TestCase):
    def test_the_list_and_the_buttons(self):
        with tempfile.TemporaryDirectory() as t:
            s = Screen(t + "/wayland-0")
            w = windows.Windows(t + "/wayland-0")
            self.assertEqual([(x["title"], x["app"], x["front"], x["small"]) for x in w.list], [("Notes \u00e9", "featherpad", True, False), ("Web", "chromium-browser", False, True)])
            s.c.sendall(s.change(0xff000003, "Web 2", "chromium-browser", 2) + s.msg(0xff000002, 6))
            time.sleep(.1)
            self.assertTrue(w.pump())
            self.assertFalse(w.pump())
            self.assertEqual([(x["title"], x["front"]) for x in w.list], [("Web 2", True)])
            w.do(0xff000003, "small")
            w.do(0xff000003, "front")
            w.do(0xff000003, "close")
            w.do(12345, "close")                                           # gone already: nothing is said
            time.sleep(.1)
            self.assertEqual(s.asked, [(0xff000002, 7, 0), (0xff000003, 2, 0), (0xff000003, 4, 4), (0xff000003, 5, 0)])
            s.c.shutdown(socket.SHUT_RDWR)
            time.sleep(.05)
            with self.assertRaises(ConnectionError):
                w.pump()
            w.close()

    def test_a_screen_without_it(self):
        with tempfile.TemporaryDirectory() as t, self.assertRaises(OSError):
            windows.Windows(t + "/none")


class Wiring(unittest.TestCase):
    """The files around it."""

    def test_the_startup_menu(self):
        t = (ROOT / "image/pack.sh").read_text()
        for m in ("admin", "guest"):
            e = re.search(rf'menuentry "([^"]+)" --id {m} \{{\n  linux /boot/vmlinuz \$args [^\n]*stumf\.mode={m}\n  initrd /boot/initramfs\.img\n\}}', t)
            self.assertTrue(e and len(e[1]) < 70)
        self.assertLess(t.index("--id try"), t.index("--id admin"))                 # the first line stays the one that starts by itself

    def test_the_first_start_can_never_keep_the_desktop_away(self):
        u = OVER / "usr/lib/systemd/user"
        first, desktop, session = ((u / n).read_text() for n in ("stumf-first.service", "stumf-desktop.service", "stumf-os-session.target"))
        self.assertRegex(desktop, r"(?m)^After=.*stumf-first\.service")
        self.assertNotRegex(desktop + session, r"(?m)^(Requires|Requisite|BindsTo)=.*stumf-first")
        self.assertRegex(session, r"(?m)^Wants=.*stumf-first\.service")
        self.assertRegex(first, r"(?m)^TimeoutStartSec=\d+min")

    def test_which_desktop_starts(self):
        s = (OVER / "usr/lib/stumf-os/session/desktop").read_text()
        self.assertLess(s.index("stumfos.plain"), s.index("-m native"))
        with tempfile.TemporaryDirectory() as t:                                    # the script itself, with stand-ins for the two programs
            b = Path(t)
            for n, x in (("stumf-os", 'echo "$SAYS"'), ("python3", 'echo "python3 $*"')):
                (b / n).write_text(f"#!/bin/bash\n{x}\n")
                (b / n).chmod(0o755)
            sh = b / "desktop"
            sh.write_text(s.replace("/usr/bin/", t + "/"))
            import subprocess
            (b / "app/native").mkdir(parents=True)
            (b / "app/native/app.py").write_text("--desktop")
            run = lambda says: subprocess.run(["bash", str(sh)], env={**os.environ, "SAYS": says}, capture_output=True, text=True).stdout.strip()      # noqa: E731
            self.assertEqual(run("guest"), "python3 -P -m stumfos.plain")
            self.assertEqual(run(t + "/app"), "python3 -m native --desktop")

    def test_the_desktops_small_windows_have_their_place(self):
        t = (OVER / "etc/xdg/labwc/rc.xml").read_text()
        import xml.dom.minidom
        xml.dom.minidom.parseString(t)
        for n in ("apps", "right", "note"):
            self.assertIn(f'title="STUMF popup {n}"', t)

    def test_nothing_of_the_owner_is_in_the_guests_desktop(self):
        for f in ("plain.py", "plain_pages.py", "store.py", "kit.py", "windows.py", "power.py"):
            t = (ROOT / "stumfos" / f).read_text()
            self.assertNotRegex(t, r"(?i)\b(beelink|renov8|sodaro|wholesale|seller|leads?)\b", f)
            self.assertNotIn("from . import v3", t)

    def test_eyes_and_the_emergency_stop_on_somebody_elses_pc(self):
        from stumfos import cli
        with mock.patch.object(device, "state", return_value={"mode": "guest"}), mock.patch.object(desk, "run"), mock.patch("subprocess.run"), mock.patch.object(power, "_lend", return_value=Lend()) as m, mock.patch("builtins.print"):
            self.assertIn("Nothing on this PC", desk.eyes())
            self.assertEqual(cli.stop_stumf([]), 0)
            self.assertEqual(m.return_value.did, [("pause", "start")])


@unittest.skipUnless(QT, "needs the screen toolkit")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import device_pics
        from PySide6.QtWidgets import QApplication
        from stumfos import lend_ui
        cls.p, cls.ui = device_pics, lend_ui
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.x = self.p.made_up(home=self.t.name)
        self.x.__enter__()
        self.addCleanup(self.x.close)

    def press(self, w, words):
        from PySide6.QtWidgets import QAbstractButton
        b = [b for b in w.findChildren(QAbstractButton) if b.text().replace("&&", "&") == words and not b.isHidden()]
        self.assertTrue(b, f"no button {words!r}")
        b[-1].click()
        self.app.processEvents()

    def words(self, w):
        from PySide6.QtWidgets import QAbstractButton, QLabel
        return " | ".join(x.text() for k in (QLabel, QAbstractButton) for x in w.findChildren(k) if x.isVisibleTo(w))

    # ---- the first start
    def first(self, ask=True, **kw):
        from stumfos import first
        over = []
        m = mock.patch.object(first, "later", lambda work, then, on=None: then(self.p._try(work)))
        m.start()
        self.addCleanup(m.stop)
        f = first.First(self.p.PC, ask=ask, over=lambda: over.append(1), **kw)
        f.resize(1366, 768)
        f.show()
        self.addCleanup(f.stop)
        self.addCleanup(f.close)
        return f, over

    def test_first_start_mine(self):
        f, over = self.first()
        for _ in range(9):
            f.stepped() if f.page == "reading" else None
        self.assertEqual((f.page, f.accessibleName()), ("line", "Managing system efficiently."))
        with mock.patch.object(device, "keep") as k:
            self.press(f, "Go on")
            self.assertEqual(f.page, "whose")
            self.press(f, "Show my STUMF")
        k.assert_called_with(mode="admin")
        self.assertEqual(over, [1])

    def test_first_start_somebody_elses(self):
        f, over = self.first(live=True)
        f.jump("line")
        f.next()
        now = dict(self.p.NOBODY)
        with mock.patch.object(device, "guest") as g, mock.patch.object(power, "now", lambda: now), mock.patch.object(power, "link", return_value={"ok": True, "said": ""}) as k:
            self.press(f, "Make it a plain Linux")
            g.assert_called_once_with(again=False)
            self.assertEqual(f.page, "word")
            w = f.findChildren(self.ui.Word)[-1]
            w.f.setText("7kq2m9xd4tvb")
            w.f.typed(w.f.text())
            now.update(self.p.WAITING)
            self.press(f, "Link this PC")
            k.assert_called_once_with("STUMF link 7KQ2-M9XD-4TVB", True)            # and the stick remembers it
            self.assertEqual(f.page, "shared")                                     # nobody waits for the other side
            self.assertIn("Waiting for your STUMF. This can take up to 5 minutes", self.words(f))
            now.update(self.p.PAIRED)
            f.last = time.monotonic() - 3.1
            f.looked()
            self.assertIn("Linked with Sam", self.words(f))
        self.press(f, "Start using this PC")
        self.assertEqual(over, [1])

    def test_a_pc_the_stick_links_is_asked_nothing(self):
        f, over = self.first(live=True)
        with mock.patch.object(power, "now", lambda: dict(self.p.WAITING)):
            f.lent()
            self.assertEqual(f.page, "shared")
            f.last -= 61
            f.looked()
        self.assertEqual(over, [1])

    def test_the_word_later(self):
        f, over = self.first()
        with mock.patch.object(power, "now", lambda: dict(self.p.NOBODY)):
            f.lent()
            self.press(f, "Later")
        self.assertEqual(over, [1])

    def test_a_no_from_the_system_is_said_and_asked_again(self):
        f, over = self.first()
        f.whose()
        with mock.patch.object(device, "guest", side_effect=RuntimeError("This PC has a STUMF of its own")):
            self.press(f, "Make it a plain Linux")
        self.assertEqual((f.page, over), ("whose", []))
        self.assertIn("STUMF of its own", self.words(f))

    def test_nobody_there(self):
        f, over = self.first()
        f.whose()
        f.last -= 40
        f.looked()
        self.assertEqual(over, [])
        self.assertRegex(self.words(f), r"by itself in \d+ seconds")
        f.last -= 21
        f.looked()
        self.assertEqual((over, device.state()["mode"]), ([1], ""))                   # nothing was decided for anybody

    def test_escape_everywhere(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        for page in ("reading", "line", "whose", "shared"):
            f, over = self.first()
            f.jump(page)
            for _ in range(5):
                if not over:
                    QTest.keyClick(f, Qt.Key.Key_Escape)
            self.assertEqual(over, [1], page)

    def test_a_pc_that_is_known_only_hears_the_line(self):
        f, over = self.first(ask=False)
        f.jump("line")
        self.assertRegex(device.state()["said"], r"^\d{4}-")
        self.assertEqual(device.state()["tier"], "fine")
        f.limit = 0
        f.looked()
        self.assertEqual(over, [1])

    def test_hardware_that_cant_be_read(self):
        f, over = self.first()
        with mock.patch.object(sys, "stderr"):
            f.got(OSError("x"))
        self.assertEqual(over, [1])

    # ---- the desktop
    def desktop(self):
        from stumfos import plain
        d = plain.Desktop(talk=False)
        d.bar.resize(1366, 60)
        d.bar.show()
        self.addCleanup(lambda: [w.close() for w in (d.bar, d.apps, d.right, d.note)])
        return d

    def test_the_only_sign_is_behind_the_arrow(self):
        from PySide6.QtWidgets import QApplication, QPushButton, QToolButton
        d = self.desktop()
        for s, on in ((self.p.PAIRED, True), (self.p.PAUSED, True), (self.p.WAITING, True), (self.p.NOBODY, False)):
            d.bar.power(s)
            self.assertEqual(d.bar.more.isVisibleTo(d.bar), on)
            seen = " ".join(b.text() + b.accessibleName() + b.toolTip() for c in (QPushButton, QToolButton) for b in d.bar.findChildren(c)) + self.words(d.bar)
            self.assertNotRegex(seen, "(?i)shar|power for|sam|%.*shar")
        with mock.patch.object(power, "now", lambda: dict(self.p.PAIRED)), mock.patch.object(power, "pause", return_value="") as p, mock.patch.object(power, "stop", return_value="") as stop, mock.patch.object(d.note, "say") as say:
            d.look_power()
            d.right.open("more")
            self.assertEqual(d.right.icon.toolTip(), "Sharing 30% with Sam")
            d.right.menu()
            m = QApplication.activePopupWidget()
            self.assertEqual([a.text() for a in m.actions() if a.text()], ["Sharing 30% with Sam", "Pause for an hour", "Pause until the next start", "Stop and remove"])
            m.actions()[2].trigger()
            p.assert_called_once_with(1)
            [a for a in m.actions()[-1].menu().actions() if a.isEnabled()][0].trigger()
            stop.assert_called_once_with()
            self.assertFalse(say.called)                                           # no message about any of it
            m.close()
        with mock.patch.object(power, "now", lambda: dict(self.p.PAUSED)), mock.patch.object(power, "resume", return_value="The stick can't be written to.") as r, mock.patch.object(d.note, "say") as say:
            d.look_power()
            d.right.menu()
            m = QApplication.activePopupWidget()
            next(a for a in m.actions() if a.text() == "Go on").trigger()
            r.assert_called_once_with()
            self.assertIn("can't be written", str(say.call_args))
            m.close()
        with mock.patch.object(power, "now", lambda: dict(self.p.NOBODY)):          # it was ended from the other side: the arrow goes too
            d.look_power()
            self.assertFalse(d.right.isVisible() or d.bar.more.isVisibleTo(d.bar))

    def test_open_windows(self):
        d = self.desktop()
        d.front = 1
        d.bar.windows(self.p.WINDOWS)
        self.assertEqual([(t.toolTip(), t.isChecked()) for t in d.bar.tasks.values()], [("Weather for the weekend - Chromium", True), ("Shopping list", False), ("Settings", False)])
        d.bar.windows(self.p.WINDOWS[1:])
        self.assertEqual(len(d.bar.tasks), 2)
        many = [{**self.p.WINDOWS[0], "id": n, "title": f"Window {n} & more"} for n in range(30)]
        d.bar.windows(many)
        self.app.processEvents()
        self.assertTrue(d.bar.off.geometry().right() <= d.bar.width())        # thirty windows push nothing out
        d.win = mock.Mock()
        d.front = 4
        d.task(4)
        d.task(5)
        self.assertEqual(d.win.do.call_args_list, [mock.call(4, "small"), mock.call(5, "front")])

    def test_finding_a_program(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        d = self.desktop()
        with mock.patch.object(d, "start") as s:
            d.apps.up()
            self.assertEqual(len(d.apps.hits), len(self.p.APPS) + 1)
            QTest.keyClicks(d.apps.q, "lett")
            self.assertEqual([a["name"] for a in d.apps.hits], ["LibreOffice Writer"])
            QTest.keyClick(d.apps.q, Qt.Key.Key_Return)
        self.assertEqual(s.call_args[0][0]["id"], "w")
        self.assertFalse(d.apps.isVisible())
        d.apps.up()
        d.apps.q.setText("zebra")
        self.assertIn("Get apps", d.apps.none.text())
        QTest.keyClick(d.apps, Qt.Key.Key_Escape)
        self.assertFalse(d.apps.isVisible())

    def test_every_shortcut_does_something_here(self):
        """rc.xml's keys go through `stumf-os desk ...`, `wish ask` and `wish talk`."""
        d = self.desktop()
        for m in ("chat", "settings", "open"):
            setattr(d, m, mock.Mock())
        d.toggle = mock.Mock()
        keys = re.findall(r'command="stumf-os desk ([a-z ]+)"', (OVER / "etc/xdg/labwc/rc.xml").read_text())
        self.assertEqual(sorted(set(keys)), ["home", "page files", "page ossettings", "page taskman"])
        for k in [*keys, "ask", "talk"]:
            do, *page = k.split()
            self.assertEqual(d.asked({"do": do, **({"page": page[0]} if page else {}), "path": self.t.name}), {"ok": True})
        d.toggle.assert_called_once_with("apps")
        d.open.assert_called_once_with("files", self.t.name)
        self.assertEqual([c.args for c in d.settings.call_args_list], [("wifi",), ("running",)])
        self.assertEqual(d.chat.call_count, 2)
        self.assertIn("error", d.asked({"do": "eval"}))

    def test_its_socket_answers_the_same_words(self):
        d = self.desktop()
        d.toggle = mock.Mock()
        d.listen()
        got = []
        t = threading.Thread(target=lambda: got.append(desk.send("home")))
        t.start()
        end = time.time() + 5
        while t.is_alive() and time.time() < end:
            self.app.processEvents()
            time.sleep(.01)
        self.assertEqual(got, [{"ok": True}])
        d.sock.close()

    def test_settings(self):
        from PySide6.QtCore import QSize
        from stumfos import plain, plain_pages
        s = plain.Settings(QSize(1366, 768))
        s.show()
        self.addCleanup(s.close)
        says = {"sharing": "Sharing 30% with Sam", "wifi": "Connected to Harbor Cafe", "sound": "Living room TV (HDMI)", "screen": "Built-in screen", "background": "Night lake", "time": "Find where I am", "updates": "7 updates are waiting", "running": "Browser", "about": "Intel Celeron N5095"}
        self.assertEqual(set(says), {k for k, _p, _c in plain_pages.PAGES})
        for k, t in says.items():
            s.go(k)
            self.app.processEvents()
            self.assertIn(t, self.words(s), k)
        s.go("nonsense")
        self.assertTrue(s.nav["sharing"].isChecked())
        s.go("background")
        self.press(s.made["background"], "Dawn")
        self.assertEqual(plain_pages.background(), "dawn")
        s.go("time")
        with mock.patch.object(plain_pages, "set_zone", return_value="") as z:
            s.made["time"].page.q.setText("tok")
            s.made["time"].page.use()
        z.assert_called_once_with("Asia/Tokyo")

    def test_a_screen_size_goes_back_without_a_yes(self):
        from stumfos import plain_pages as pp
        p = pp.Screen()
        p.shown()
        did = []
        with mock.patch.object(pp.Screen, "put", staticmethod(lambda n, x: did.append((n, x["mode"])) or "")):
            p.set(self.p.OUTS[0], mode="1280x720")
            for _ in range(15):
                p.tick()
            self.assertEqual(did, [("eDP-1", "1280x720"), ("eDP-1", "1920x1080")])
            self.assertFalse(pp.mine("screens.json").exists())
            p.set(self.p.OUTS[0], scale=1.5)
            p.keep(True)
        self.assertEqual(json.loads(pp.mine("screens.json").read_text()), {"eDP-1": {"mode": "1920x1080", "scale": 1.5, "turn": "normal"}})
        with mock.patch.object(desk, "run") as r:                                # and desk.screens puts it back at the next login
            desk.screens(pp.mine("screens.json"))
        self.assertIn("1.5", r.call_args[0])

    def test_wifi_password(self):
        from PySide6.QtWidgets import QLineEdit
        from stumfos import plain_pages as pp
        p = pp.Wifi()
        p.shown()
        p.ask(self.p.NETS["list"][3], False)
        e = p.findChildren(QLineEdit)[-1]
        self.assertEqual(e.echoMode(), QLineEdit.EchoMode.Password)
        with mock.patch.object(pp, "_join", return_value="") as j:
            e.setText("short")
            e.returnPressed.emit()
            self.assertFalse(j.called)
            e.setText("long enough")
            e.returnPressed.emit()
        j.assert_called_once_with(self.p.NETS["list"][3]["name"], "long enough", False)
        with mock.patch.object(pp, "run", return_value=mock.Mock(returncode=0)) as r:
            pp._join("Cafe", "secret-word", False)
        self.assertNotIn("secret-word", " ".join(map(str, r.call_args[0])))          # never on a command line

    def test_ending_the_sharing_takes_two_presses(self):
        from stumfos import plain_pages as pp
        p = pp.Sharing()
        p.show()
        self.addCleanup(p.close)
        p.shown()
        with mock.patch.object(power, "stop", return_value="") as s:
            self.press(p, "Stop and remove")
            self.assertFalse(s.called)
            self.press(p, "Yes, stop and remove")
            s.assert_called_once_with()

    def test_battery_and_network(self):
        from stumfos import plain, plain_pages as pp
        import importlib
        self.x.close()                                                              # the real ones, on made-up folders
        r = Path(self.t.name) / "sys"
        for p, t in (("power/BAT0/capacity", "41"), ("power/BAT0/status", "Discharging"), ("net/lo/operstate", "unknown"), ("net/wlan0/operstate", "up"), ("net/wlan0/wireless/x", ""), ("net/eth0/operstate", "down"), ("net/eth0/device/x", ""), ("net/docker0/operstate", "up")):
            (r / p).parent.mkdir(parents=True, exist_ok=True)
            (r / p).write_text(t + "\n")
        self.assertEqual(plain.charge(r / "power"), {"percent": 41, "plugged": False, "words": "41%, running on the battery"})
        self.assertIsNone(plain.charge(r / "none"))
        self.assertEqual(pp.net_now(r / "net")["kind"], "wifi")
        (r / "net/eth0/operstate").write_text("up")
        self.assertEqual(pp.net_now(r / "net")["kind"], "cable")
        importlib.invalidate_caches()


@unittest.skipUnless(QT, "needs the screen toolkit")
class Apps(unittest.TestCase):
    def test_what_flatpak_says(self):
        from stumfos import store
        self.assertEqual(store.found("org.kde.krita\tKrita\tPaint\nApplication ID\tName\nNo matches found\ncom.a.b-c\tB\t\n"), [{"id": "org.kde.krita", "name": "Krita", "about": "Paint"}, {"id": "com.a.b-c", "name": "B", "about": ""}])
        for t, n in (("Installing 1/2\u2026 \x1b[?25l 50%  1.2 MB/s", 25), ("Installing 2/2\u2026 50%", 75), ("Installing\u2026 7%", 7), ("Looking for matches", None), ("Installing 2/2\u2026 100%", 99)):
            self.assertEqual(store.percent(t), n, t)

    def test_installing(self):
        """A stand-in for flatpak on a real terminal: how far it is, a no, and stopping it."""
        from stumfos import store
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "flatpak"
            f.write_text('#!/bin/bash\n[ -t 1 ] || exit 3\ncase "$3" in ok) for p in 10 60 100; do printf "\\rInstalling 1/1... $p%%"; sleep .1; done;; slow) sleep 30;; *) echo "error: Unable to connect to dl.flathub.org"; exit 1;; esac\n')
            f.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": f"{t}:{os.environ['PATH']}"}):
                L = []
                self.assertEqual((store.work(["install", "-y", "ok"], L.append), L[-1]), ("", 99))
                self.assertEqual(store.work(["install", "-y", "bad"], L.append), "The internet connection broke off. Try again.")
                a = time.time()
                self.assertEqual(store.work(["install", "-y", "slow"], L.append, lambda: time.time() - a > .5), "Stopped.")
                self.assertLess(time.time() - a, 5)


if __name__ == "__main__":
    unittest.main()
