"""Everything of STUMF comes along: a made-up, full STUMF with every kind of key, checked before and after, with things damaged and lost."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from stumfos import carry
from stumfos.common import Stop

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lab"))
from fullstumf import KEYS, full  # noqa: E402

class Carry(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home, self.var, self.said = Path(t.name) / "home", Path(t.name) / "var", []
        self.home.mkdir()
        self.var.mkdir()

    def before(self, **kw):
        r = carry.before(self.home, self.home / "stumf/STUMF.v2", say=self.said.append, **kw)
        (self.var / carry.RECORD).write_text(json.dumps(r))
        return r

    def after(self):
        return carry.after(self.home, self.var)

    def text(self):
        return "\n".join(self.said)

    def test_every_kind_of_key_and_all_his_data(self):
        full(self.home)
        r = self.before()
        self.assertEqual(len(r["keys"]), len(KEYS) + 1)                       # and the one inside a list
        t = self.text()
        for w in ("Groq key", "Google Gemini key", "Gmail password", "GitHub sign-in", "Some new key", "Memory: 420 entries", "Chats: 400 lines", "Contacts, leads and deals", "Settings", "Projects and jobs", "Documents and pictures"):
            self.assertIn(w, t)
        self.assertNotIn("Empty", t)
        res = self.after()
        self.assertTrue(res["ok"], res["differ"])
        self.assertTrue(all(x["ok"] for x in res["lines"]))

    def test_no_value_is_ever_written_down_or_shown(self):
        full(self.home)
        self.before()
        self.after()
        everything = self.text() + (self.var / carry.RECORD).read_text() + (self.var / carry.RESULT).read_text()
        self.assertNotIn("value-of", everything)
        self.assertNotIn("nested-value", everything)
        self.assertNotIn("A Person", everything)

    def test_locked_keys_are_opened_to_check_them(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("no cryptography here")
        full(self.home, sealed=True)
        r = self.before()
        self.assertTrue(all(len(v) == 64 for v in r["keys"].values()))
        # locked again with another key, as an update might do: the same values
        shutil.rmtree(self.home / ".stumf")
        h2 = self.home.parent / "other"
        h2.mkdir()
        full(h2, sealed=True)
        shutil.copytree(h2 / ".stumf", self.home / ".stumf")
        res = self.after()
        self.assertFalse([x for x in res["differ"] if x["group"] == carry.KEYS and x["name"].endswith(("key", "password", "sign-in"))], res["differ"])
        (self.home / ".stumf/secret.key").unlink()
        self.assertGreaterEqual(len([x for x in self.after()["differ"] if "unlocked" in x["why"]]), len(KEYS))
        with self.assertRaises(Stop):
            self.before()
        self.assertIn("the file that unlocks them is missing", self.text())

    def test_locked_keys_that_nothing_here_can_open(self):
        """The list names each one, and afterwards they are checked where they can be opened."""
        full(self.home, sealed=True)
        with mock.patch.object(carry, "OPENER", 'print("{\\"none\\": 1}")'):
            self.assertRaises(Stop, self.before)
            self.assertIn("  Groq key: it couldn't be tested here", self.text())
            r = self.before(ask=lambda q: "GO")
            self.assertNotIn(".stumf/config.json", r["accepted"])
            self.assertFalse(self.after()["ok"])
        with mock.patch.object(carry, "OPENER", 'import json,sys;print(json.dumps({"out":{k:"f" for k in json.load(sys.stdin)["sealed"]}}))'):
            self.assertTrue(self.after()["ok"], self.after()["differ"])

    def test_a_damaged_file_stops_it_before_anything_is_changed(self):
        full(self.home)
        f = self.home / ".stumf/memory_v3.db"
        b = bytearray(f.read_bytes())
        b[4096 * 2:4096 * 6] = os.urandom(4096 * 4)
        f.write_bytes(b)
        (self.home / ".stumf/wholesale.json").write_text('{"leads": [1, 2')
        with self.assertRaises(Stop) as e:
            self.before()
        self.assertIn("nothing was installed or changed", str(e.exception))
        self.assertIn(".stumf/memory_v3.db: ", self.text())
        self.assertIn(".stumf/wholesale.json: its text is broken", self.text())
        self.assertNotIn("empty.json", self.text())
        # only his own GO, or --anyway, goes on, and those are left out of the comparison
        self.assertRaises(Stop, self.before, ask=lambda q: "yes")
        r = self.before(ask=lambda q: "GO")
        self.assertEqual(sorted(r["accepted"]), [".stumf/memory_v3.db", ".stumf/wholesale.json"])
        self.assertTrue(self.after()["ok"])

    def test_a_drive_that_cant_read_a_file(self):
        full(self.home)
        real = Path.read_bytes

        def bad(p):
            if p.name == "lease.pdf":
                raise OSError(5, "Input/output error")
            return real(p)
        with mock.patch.object(Path, "read_bytes", bad), self.assertRaises(Stop):
            self.before()
        self.assertIn("uploads/lease.pdf: the drive can't read it", self.text())

    def test_no_settings_file_at_all(self):
        full(self.home)
        (self.home / ".stumf/config.json").unlink()
        self.assertRaises(Stop, self.before)
        self.assertIn("it's missing", self.text())

    def test_what_is_lost_afterwards_is_named(self):
        full(self.home)
        self.before()
        d = self.home / ".stumf"
        c = json.loads((d / "config.json").read_text())
        del c["groq_api_key"]
        c["github_token"] = "another"
        (d / "config.json").write_text(json.dumps(c))
        (d / "text_contacts.json").unlink()
        q = sqlite3.connect(d / "memory_v3.db")
        q.execute("delete from t where rowid > 20")
        q.commit()
        q.close()
        (self.home / ".ssh/id_ed25519").write_text("changed")
        os.utime(self.home / ".ssh/id_ed25519", (1, 1))
        subprocess.run(["rm", "-rf", str(self.home / "stumf/STUMF.v2/.git")], check=True)
        res = self.after()
        why = {x["name"]: x["why"] for x in res["differ"]}
        self.assertFalse(res["ok"])
        self.assertEqual(why["Groq key"], "it's missing")
        self.assertEqual(why["GitHub sign-in"], "it isn't the same")
        self.assertEqual(why["text_contacts.json"], "it's missing")
        self.assertEqual(why["memory_v3.db"], "it had 300 entries and has 20")
        self.assertEqual(why["id_ed25519"], "it isn't the same")
        self.assertIn("the version from before", why)
        self.assertEqual({x["name"] for x in res["lines"] if not x["ok"]}, {carry.KEYS, carry.MEMORY, carry.PEOPLE, "STUMF's own code"})

    def test_his_own_work_in_between_is_fine(self):
        full(self.home)
        self.before()
        time.sleep(1.1)
        d = self.home / ".stumf"
        with open(d / "memory/chat.jsonl", "a") as f:
            f.write("{}\n")
        (d / "os/goals.json").write_text("[]")
        (d / "memory/new.json").write_text("{}")
        (d / "empty.json").unlink()
        c = json.loads((d / "config.json").read_text())
        c["new_api_key"] = "x"
        (d / "config.json").write_text(json.dumps(c))
        self.assertTrue(self.after()["ok"], self.after()["differ"])

    def test_nothing_is_erased_until_it_all_matches(self):
        from stumfos import space
        full(self.home)
        with mock.patch.object(space, "VAR", self.var), mock.patch.object(carry, "VAR", self.var):
            self.assertTrue(space.all_there(), "a PC without a list")
            self.before()
            self.assertFalse(space.all_there())
            (self.var / carry.RESULT).write_text('{"ok": false}')
            self.assertFalse(carry.state(self.var).get("ok"))
            (self.var / carry.RESULT).write_text('{"ok": true}')
            self.assertTrue(carry.state(self.var)["ok"])


if __name__ == "__main__":
    unittest.main()
