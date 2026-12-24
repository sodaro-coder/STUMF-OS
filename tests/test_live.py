"""STUMF V3 on the stick: GitHub's own zip is unpacked, and anything else is left alone."""
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from stumfos import live


class Released(unittest.TestCase):
    def test_only_a_stick_marked_after_the_install_tests_installs(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "LiveOS").mkdir()
            here = {"version": "f44-20261224-1200"}
            f = Path(d) / "LiveOS/released.json"
            real = live.read_json
            with mock.patch.object(live, "STICK", Path(d)), mock.patch.object(live, "read_json", lambda p, x=None: here if str(p).endswith("deployment.json") else real(p, x)):
                self.assertFalse(live.released())
                f.write_text('{"version": "f44-20261223-0900"}')
                self.assertFalse(live.released())
                f.write_text("[]")
                self.assertFalse(live.released())
                f.write_text('{"version": "f44-20261224-1200"}')
                self.assertTrue(live.released())


if __name__ == "__main__":
    unittest.main()
