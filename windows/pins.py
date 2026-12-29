"""The two parts of STUMF Power that other people make, pinned in windows/pins.json: python.org's embeddable Python and llama.cpp's own program for Windows.
    python3 windows/pins.py FILE        looks both up where they're published and writes the file with everything filled in. It ends with a fault when a number
                                        that's already in windows/pins.json isn't what their makers publish
Needs `gh` signed in, or a token in GH_TOKEN, because GitHub answers strangers only a few times an hour (.github/workflows/windows.yml)."""
import hashlib
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://api.github.com/repos/ggml-org/llama.cpp/"


def read(url, whole=False):
    h = {"User-Agent": "stumf-os", **({"Authorization": f"Bearer {os.environ['GH_TOKEN']}"} if os.environ.get("GH_TOKEN") and url.startswith("https://api.github.com/") else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120) as r:
        b = r.read()
    return b if whole else json.loads(b)


def python(p):
    url = f"https://www.python.org/ftp/python/{p['version']}/python-{p['version']}-embed-amd64.zip"
    b = read(url, True)
    said = re.findall(r'"checksumValue": "([0-9a-f]{64})"', read(url + ".spdx.json", True).decode())
    if hashlib.sha256(b).hexdigest() not in said:
        raise SystemExit("python.org's own list doesn't have the sum of its file")
    return {"version": p["version"], "url": url, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}


def ai(p):
    """The first release that has the commit the PCs with Linux use (image/llm.sh), so both are the same program; a later one when there's none for that very commit."""
    if p["version"]:
        R = [read(API + "releases/tags/" + p["version"])]
    else:
        R, n = [], 1
        when = read(API + "commits/" + p["commit"])["commit"]["committer"]["date"]
        while n < 40:
            L = [x for x in read(API + f"releases?per_page=100&page={n}") if re.fullmatch(r"b\d+|v[\d.]+", x["tag_name"])]
            R += [x for x in L if x["created_at"] >= when]
            if not L or min(x["created_at"] for x in L) < when:
                break
            n += 1
        R.sort(key=lambda x: x["created_at"])
    for r in R:
        a = next((a for a in r["assets"] if re.search(r"win-vulkan-x64\.zip$", a["name"])), None)
        if a and read(API + f"compare/{p['commit']}...{r['tag_name']}")["status"] in ("identical", "ahead"):
            b = read(a["browser_download_url"], True)
            s = hashlib.sha256(b).hexdigest()
            if a.get("digest") not in (None, "", "sha256:" + s):
                raise SystemExit("GitHub's own sum for llama.cpp's file is another one")
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                L = {x.rsplit("/", 1)[-1] for x in z.namelist()}
            if not {"llama-server.exe", "ggml-vulkan.dll", "ggml-cpu-haswell.dll"} <= L or not L & {"ggml-cpu-x64.dll", "ggml-cpu-sse42.dll"}:
                raise SystemExit(f"llama.cpp's file for Windows isn't put together as it was: {sorted(L)}")
            return {"version": r["tag_name"], "commit": p["commit"], "url": a["browser_download_url"], "bytes": len(b), "sha256": s}
    raise SystemExit("no release of llama.cpp with this commit has a file for Windows and Vulkan")


if __name__ == "__main__":
    old = json.loads((HERE / "pins.json").read_text())
    new = {"python": python(old["python"]), "ai": ai(old["ai"])}
    Path(sys.argv[1]).write_text(json.dumps(new, indent=1) + "\n")
    print(json.dumps(new, indent=1))
    for k in new:
        for x in ("bytes", "sha256", "url"):
            if old[k][x] and old[k][x] != new[k][x]:
                raise SystemExit(f"{k}: {x} in windows/pins.json isn't what its maker publishes")
