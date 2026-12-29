"""The helper for Windows (windows/): puts its folder together as the release has it, and lets tests/inside_windows_power.py try it in a program of its own, because in there
`stumfos` is the small one that goes to Windows. On Linux Windows itself is a made-up one; what only a real one can show is in .github/workflows/windows.yml."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Whole(unittest.TestCase):
    def test_inside(self):
        sys.path.insert(0, str(ROOT / "windows"))
        try:
            import build
            F = build.files()
        finally:
            sys.path.pop(0)
        self.assertEqual(F["python.txt"], b"python-3.13.17\\python313.dll\n")
        with tempfile.TemporaryDirectory() as d:
            for name, b in F.items():
                f = Path(d) / "app-1.0.0" / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b)
            r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "tests/inside_windows_power.py"), str(Path(d) / "app-1.0.0"), *(["-v"] if "-v" in sys.argv else [])], capture_output=True, text=True, timeout=300,
                               env={**os.environ, "STUMF_POWER_HOME": d, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-6000:])

    def test_versions_and_words(self):
        """The version stands in two places that have to agree, the script is plain letters only (a file without a mark is read in the PC's old code page), and the guide says what the menu says."""
        v = re.search(r'^VERSION = "([\d.]+)"', (ROOT / "windows/power/main.py").read_text(), re.M)[1]
        self.assertIn(f'\nversion = "{v}"\n', (ROOT / "windows/start/Cargo.toml").read_text())
        ps = (ROOT / "tools/power.ps1").read_bytes()
        self.assertTrue(ps.isascii())
        for t in (b"Bypass", b"Set-ExecutionPolicy", b"Hidden", b"Set-MpPreference", b"RunAs"):               # nothing of what only something shady needs
            self.assertNotIn(t, ps)
        guide = (ROOT / "docs/WINDOWS_POWER.md").read_text()
        for t in ("Pause for an hour", "Pause until the next start", "Go on", "Stop and remove"):
            self.assertIn(t, guide)
            self.assertIn(t, (ROOT / "windows/power/tray.py").read_text())
        pins = json.loads((ROOT / "windows/pins.json").read_text())
        self.assertRegex(pins["python"]["sha256"], "^[0-9a-f]{64}$")
        self.assertIn(pins["ai"]["commit"], (ROOT / "image/llm.sh").read_text())        # the same program as on STUMF OS


if __name__ == "__main__":
    unittest.main()
