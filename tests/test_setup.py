"""The installer's window talks to the same program as the terminal: nothing without the exact word, and what he unticks stays."""
import io
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from stumfos import common, onto

LK = {"id": "x", "t": 1, "free": 5, "total": 9, "elsewhere": [], "sign_in_again": [], "home": {"used": [], "unsure": [], "outside": [], "remove": [{"path": "Videos", "size": 3, "folder": True}]},
      "back": {"files": 3, "systems": 2}, "systems": [{"id": "folder:root", "name": "Fedora", "size": 1, "pick": True, "kind": "system"}, {"id": "part:m", "name": "Mint", "size": 1, "pick": True, "kind": "system"}]}


class Plan(unittest.TestCase):
    def go(self, *answers):
        looked, out = [], io.StringIO()

        @contextmanager
        def opened(i, write):
            yield Path("/")
        with tempfile.TemporaryDirectory() as t, mock.patch.object(onto, "AT", Path(t)), mock.patch.object(onto, "opened", opened), \
                mock.patch.object(onto.space, "look", side_effect=lambda extra, say: looked.append(list(extra)) or json.loads(json.dumps(LK))), \
                mock.patch.object(onto.space, "confirm", side_effect=lambda *a, **k: (a, k)), mock.patch("sys.stdin", io.StringIO("".join(json.dumps(a) + "\n" for a in answers))), mock.patch("sys.stdout", out):
            (Path(t) / "home/aj/Videos").mkdir(parents=True)
            w = onto.Window()
            r = onto.replace_plan({"user": "aj", "home_path": "/home/aj"}, w.ask, w.say)
        return r, looked, [json.loads(x[1:]) for x in out.getvalue().splitlines()]

    def test_what_he_unticks_stays(self):
        (a, k), looked, said = self.go({"keep": ["Videos", "../x", "nothing"], "off": ["part:m"], "word": "ERASE"}, {"keep": [], "off": ["part:m"], "word": "ERASE"})
        self.assertEqual((a[:3], k), (("x", True, ["folder:root"]), {"wait": True}))
        self.assertEqual(looked, [[], ["Videos"]])                   # a changed list is shown again before anything counts as a yes
        self.assertEqual([x["off"] for x in said if x["k"] == "ask"], [[], ["part:m"]])

    def test_only_the_exact_word(self):
        for a in ({"keep": [], "off": [], "word": "erase"}, {"keep": [], "off": [], "word": ""}, "", {}, {"word": "ERASE "}):
            with self.assertRaises(common.Stop, msg=str(a)):
                self.go(a)
        with self.assertRaises(common.Stop):                         # the window was closed
            self.go()

    def test_stumf_himself_can_not(self):
        with tempfile.NamedTemporaryFile("w") as f:
            for t, want in (("0::/user.slice/user-1000.slice/user@1000.service/app.slice/stumf.service", True), ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-stumf_install_pc-12.service", False)):
                f.seek(0), f.truncate(), f.write(t), f.flush()
                self.assertEqual(onto.by_stumf(Path(f.name)), want)

    def test_sudo_in_a_session_of_its_own_still_counts_as_stumf(self):
        session, his = "0::/user.slice/user-1000.slice/session-c3.scope", "0::/user.slice/user-1000.slice/user@1000.service/app.slice/stumf-node.service"
        for above, want in ((his, True), ("0::/user.slice/user-1000.slice/session-2.scope", False)):
            with tempfile.TemporaryDirectory() as d:
                for pid, cg, up in (("self", session, 40), ("40", above, 1)):
                    (Path(d) / pid).mkdir()
                    (Path(d) / pid / "cgroup").write_text(cg)
                    (Path(d) / pid / "status").write_text(f"Name:\tx\nPPid:\t{up}\n")
                self.assertEqual(onto.by_stumf(Path(d) / "self" / "cgroup"), want)


if __name__ == "__main__":
    unittest.main()
