"""The licences of everything that's built into stumf-pipe.exe, in one packed file.      python3 windows/licences.py OUT.gz [TARGET]"""
import gzip
import json
import subprocess
import sys
from pathlib import Path

target = sys.argv[2] if len(sys.argv) > 2 else "x86_64-pc-windows-msvc"
d = json.loads(subprocess.run(["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", target], cwd=Path(__file__).resolve().parents[1] / "pipe", stdout=subprocess.PIPE, check=True).stdout)
used, todo = set(), [d["resolve"]["root"]]
deps = {n["id"]: [x["pkg"] for x in n["deps"] if any(k["kind"] is None for k in x["dep_kinds"])] for n in d["resolve"]["nodes"]}
while todo:
    x = todo.pop()
    if x not in used:
        used.add(x)
        todo += deps[x]
out = []
for p in sorted((p for p in d["packages"] if p["id"] in used and p["name"] != "stumf-pipe"), key=lambda p: p["name"]):
    out.append("=" * 100 + f"\n{p['name']} {p['version']} | {p['license']}")
    for f in sorted(Path(p["manifest_path"]).parent.iterdir()):
        if f.is_file() and f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "UNLICENSE")):
            out.append("-" * 40 + f" {f.name}\n" + f.read_text(encoding="utf-8", errors="replace"))
Path(sys.argv[1]).write_bytes(gzip.compress("\n".join(out).encode(), 9, mtime=0))
print(len(used) - 1, "parts")
