"""Finding STUMF V3 on the stick, whatever people do to his zip, and saying plainly what's wrong when he isn't there."""
import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from stumfos import live

V3 = {"stumf.py": "print(1)", "launcher.py": "print(2)", "native/app.py": "x"}


def make(f, files):
    f.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(f, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return f


class Bring(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.at, self.app = Path(t.name) / "stick", Path(t.name) / "home/stumf"
        self.at.mkdir()

    def go(self):
        @contextmanager
        def stick(write=False):
            yield self.at
        with mock.patch.object(live, "stick_files", stick):
            return live.bring(self.app)

    def here(self):
        return (self.app / "STUMF.v2/launcher.py").is_file() and (self.app / "STUMF.v2/native/app.py").is_file() and [x.name for x in self.app.iterdir()] == ["STUMF.v2"]

    def test_as_github_makes_it(self):
        make(self.at / "STUMF.v2-MAIN-BRANCH.zip", {f"STUMF.v2-MAIN-BRANCH/{k}": v for k, v in V3.items()})
        self.assertEqual(self.go(), "")
        self.assertTrue(self.here())

    def test_zipped_again_in_a_folder_and_in_capitals(self):
        make(self.at / "my files/STUMF.ZIP", {f"a/STUMF.v2-MAIN-BRANCH/{k}": v for k, v in V3.items()} | {"__MACOSX/x": "", "a/other.txt": ""})
        self.assertEqual(self.go(), "")
        self.assertTrue(self.here())

    def test_a_zip_in_a_zip(self):
        f = make(self.at.parent / "STUMF.v2.zip", {f"x/{k}": v for k, v in V3.items()})
        make(self.at / "download.zip", {"STUMF.v2.zip": f.read_bytes()})
        self.assertEqual(self.go(), "")
        self.assertTrue(self.here())

    def test_unzipped_folder(self):
        for k, v in V3.items():
            p = self.at / "STUMF.v2-MAIN-BRANCH/STUMF.v2-MAIN-BRANCH" / k
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(v)
        self.assertEqual(self.go(), "")
        self.assertTrue(self.here())

    def test_downloaded_on_the_stick_itself(self):
        make(self.app.parent / "Downloads/STUMF.v2-MAIN-BRANCH.zip", {f"S/{k}": v for k, v in V3.items()})
        self.assertEqual(self.go(), "")

    def test_the_systems_own_code_is_named(self):
        make(self.at / "STUMF-OS-main.zip", {"STUMF-OS-main/stumfos/live.py": "", "STUMF-OS-main/README.md": ""})
        self.assertIn("STUMF OS's own code", self.go())

    def test_damaged(self):
        f = make(self.at / "STUMF.v2.zip", {f"S/{k}": v * 500 for k, v in V3.items()})
        f.write_bytes(f.read_bytes()[:200])
        self.assertIn("damaged", self.go())

    def test_nothing_there(self):
        (self.at / "STUMF-OS.iso").write_text("")
        self.assertIn("isn't on the stick. On it: STUMF-OS.iso", self.go())

    def test_no_room(self):
        make(self.at / "STUMF.v2.zip", {f"S/{k}": v for k, v in V3.items()})
        with mock.patch.object(live.shutil, "disk_usage", lambda p: mock.Mock(free=1000)):
            self.assertIn("there is room for 0 MB", self.go())

    def test_nothing_escapes(self):
        make(self.at / "STUMF.v2.zip", {f"S/{k}": v for k, v in V3.items()} | {"S/../../../evil": "x"})
        self.go()
        self.assertFalse(any(p.name == "evil" and "STUMF.v2" not in str(p) for p in self.at.parent.parent.glob("evil")))


if __name__ == "__main__":
    unittest.main()
