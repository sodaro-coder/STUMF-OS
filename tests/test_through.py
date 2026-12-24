"""An admin job's words reach the asker, whatever he listens with."""
import os
import subprocess
import tempfile
import unittest

from stumfos.daemon import through


class Through(unittest.TestCase):
    def go(self, cmd, text=b"", timeout=20):
        with tempfile.TemporaryFile() as i, tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            i.write(text)
            i.seek(0)
            code = through(["sh", "-c", cmd], [i.fileno(), o.fileno(), e.fileno()], {"PATH": "/usr/bin:/bin"}, timeout)
            o.seek(0), e.seek(0)
            return code, o.read(), e.read()

    def test_all_three(self):
        self.assertEqual(self.go("cat; echo bad >&2; exit 3", b"hello"), (3, b"hello", b"bad\n"))

    def test_a_lot(self):
        self.assertEqual(len(self.go("head -c 5000000 /dev/zero")[1]), 5000000)

    def test_too_long(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.go("sleep 9", timeout=0.3)

    def test_nobody_listens_any_more(self):
        r, w = os.pipe()
        os.close(r)
        with open(os.devnull, "r+b") as n:
            self.assertEqual(through(["sh", "-c", "head -c 300000 /dev/zero; exit 4"], [n.fileno(), w, n.fileno()], {"PATH": "/usr/bin:/bin"}, 20), 4)
        os.close(w)


if __name__ == "__main__":
    unittest.main()
