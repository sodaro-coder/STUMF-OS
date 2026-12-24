#!/usr/bin/env python3
"""Stands in for STUMF V3's own installer (deploy/upgrade.py): it brings the released version in and starts it."""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

app = Path.home() / "stumf/STUMF.v2"
subprocess.run(["systemctl", "--user", "stop", "stumf"], check=True)
r = subprocess.run(["git", "-C", str(app), "-c", "user.name=x", "-c", "user.email=x@x", "merge", "-q", "--no-edit", "origin/stable"])
(Path.home() / ".stumf/upgraded").write_text(" ".join(sys.argv[1:]))
subprocess.run(["systemctl", "--user", "start", "stumf"], check=True)
for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8888/api/auth/status", timeout=3).read()
        sys.exit(r.returncode)
    except OSError:
        time.sleep(1)
sys.exit(1)
