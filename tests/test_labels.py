"""Labels the running kernel doesn't know are left for the first start; anything else that goes wrong stops the install."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stumfos import labels
from stumfos.common import Stop

NO = "setfiles: Could not set context for {}:  Invalid argument"


def ran(code, err=""):
    return subprocess.CompletedProcess([], code, "", err)


class Labels(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.new = Path(t.name)
        self.list = Path(t.name + labels.LATER)

    def go(self, *results):
        with mock.patch.object(labels, "run", side_effect=list(results)) as r:
            out = [labels.label(self.new, "/", skip=("/proc",)) for _ in results]
        return out, r

    def test_all_known(self):
        out, r = self.go(ran(0))
        self.assertEqual(out, [[]])
        self.assertFalse(self.list.exists())
        self.assertEqual(r.call_args.args[:6], ("chroot", self.new, "setfiles", "-F", "-e", "/proc"))

    def test_unknown_ones_wait_for_the_first_start(self):
        out, _ = self.go(ran(255, "\n".join(NO.format(f) for f in ("/usr/bin/passt", "/usr/share/a b"))), ran(255, NO.format("/var/lib/containers")))
        self.assertEqual(out[1], ["/var/lib/containers"])
        self.assertEqual(self.list.read_text(), "/usr/bin/passt\n/usr/share/a b\n/var/lib/containers\n")

    def test_any_other_complaint_stops(self):
        for err in ("setfiles: Could not set context for /usr/bin/x:  Read-only file system", NO.format("/a") + "\nsetfiles: error: no memory", "", "setfiles: /etc/x: line 3 has invalid context"):
            with self.subTest(err), self.assertRaises(Stop):
                self.go(ran(255, err))
            self.assertFalse(self.list.exists())

    def test_what_the_start_itself_needs_cant_wait(self):
        for f in ("/usr/lib/systemd/systemd", "/usr/bin/bash", "/usr/lib64/libc.so.6", "/usr/lib/stumf-os/stumfos/cli.py"):
            with self.subTest(f), self.assertRaisesRegex(Stop, "too old"):
                self.go(ran(255, NO.format(f)))


if __name__ == "__main__":
    unittest.main()
