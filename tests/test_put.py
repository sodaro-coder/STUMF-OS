import os
import tempfile
import unittest
from pathlib import Path

from stumfos.common import put


class Put(unittest.TestCase):
    def test_system_files_keep_the_folders_rights_and_belong_to_root(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t, "a/etc/sudoers.d"), Path(t, "b/etc/sudoers.d")
            a.mkdir(parents=True), b.mkdir(parents=True)
            os.chmod(b, 0o750), os.chmod(a, 0o775)
            (a / "x").write_text("new"), (b / "x").write_text("old"), (b / "y").write_text("stays")
            if os.geteuid() == 0:
                os.chown(a, 1234, 1234), os.chown(a / "x", 1234, 1234)
                put(Path(t, "a"), Path(t, "b"), "no", as_root=True)
                self.assertEqual((os.stat(b).st_uid, os.stat(b / "x").st_uid, os.stat(b).st_mode & 0o777), (0, 0, 0o750))
                self.assertEqual(((b / "x").read_text(), (b / "y").read_text()), ("new", "stays"))
            put(a, Path(t, "c"), "no", fresh=True)
            put(b, Path(t, "c"), "no", fresh=True)
            self.assertEqual(sorted(x.name for x in Path(t, "c").iterdir()), sorted(x.name for x in b.iterdir()))
            (a / "z").write_text("z")
            put(a, b, "no", only_new=True)
            self.assertEqual(((b / "z").read_text(), (b / "y").read_text()), ("z", "stays"))
