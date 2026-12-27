"""A fresh install can be ahead of the pair STUMF names. It stays: only a newer STUMF OS is ever built."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import manager


class Order(unittest.TestCase):
    def test_only_a_newer_one(self):
        with tempfile.TemporaryDirectory() as t:
            def git(*a):
                return subprocess.run(["git", "-C", t, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q")
            old, new = (git("commit", "-q", "--allow-empty", "-m", m) or git("rev-parse", "HEAD") for m in ("old", "new"))
            with mock.patch.object(manager, "SRC", Path(t)):
                for have, pair, goes in ((new, old, False), (new, new, False), (old, new, True)):
                    with mock.patch.object(manager, "deployment", lambda h=have: {"commit": h}):
                        self.assertEqual(manager.newer(pair), goes)


if __name__ == "__main__":
    unittest.main()
