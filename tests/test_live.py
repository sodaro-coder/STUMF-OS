"""STUMF V3 on the stick: GitHub's own zip is unpacked, and anything else is left alone."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from stumfos import live


class Unpack(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def zip(self, *names):
        p = self.d / "a.zip"
        with zipfile.ZipFile(p, "w") as z:
            for n in names:
                z.writestr(n, "x")
        return p

    def test_githubs_zip_becomes_the_app_folder(self):
        p = self.zip("STUMF.v2-MAIN-BRANCH/stumf.py", "STUMF.v2-MAIN-BRANCH/launcher.py", "STUMF.v2-MAIN-BRANCH/core/a.py")
        self.assertTrue(live.unpack(p, self.d / "app"))
        self.assertEqual(sorted(x.name for x in (self.d / "app/STUMF.v2").iterdir()), ["core", "launcher.py", "stumf.py"])

    def test_another_zip_is_left_alone(self):
        for names in (["photos/a.jpg"], ["a/stumf.py", "b/launcher.py"], ["stumf.py", "launcher.py"]):
            with self.subTest(names):
                self.assertFalse(live.unpack(self.zip(*names), self.d / "app"))
                self.assertFalse((self.d / "app/STUMF.v2").exists())

    def test_a_damaged_zip_is_left_alone(self):
        p = self.d / "bad.zip"
        p.write_bytes(b"PK not a zip")
        self.assertFalse(live.unpack(p, self.d / "app"))

    def test_names_that_climb_out_stay_inside(self):
        p = self.zip("S/stumf.py", "S/launcher.py", "S/../../../out.txt")
        live.unpack(p, self.d / "app")
        self.assertFalse((self.d / "out.txt").exists())
        self.assertFalse((self.d.parent / "out.txt").exists())


if __name__ == "__main__":
    unittest.main()
