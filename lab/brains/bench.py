"""Which AI is worth how much, and how heavy it is: run by hand on GitHub (.github/workflows/brains.yml), its result goes into stumfos/brain_marks.py.

    bench.py pins OUT            the commit and the sum of every file in CATALOG, asked from huggingface.co        -> OUT/pins.json
    bench.py run ID OUT          downloads it with brain.py's own code, measures speed and memory, asks the quiz   -> OUT/ID.json, OUT/ID.log
    bench.py score OUT           the table, and the finished brain_marks.py                                        -> OUT/RESULTS.txt, OUT/brain_marks.txt

The speed of two free GitHub computers is never the same, so every job also measures one small AI, and only the ratio between the two counts."""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2]), str(HERE.parent)]
from stumfos import brain_marks as M  # noqa: E402

REF = "minicpm5-1b"
TOO_BIG = ("qwen3.8-27b", "qwen4-35b")            # a free GitHub computer has 16 GB of memory: these keep their estimate, and say so


def use(out: Path) -> Any:
    """brain.py with the commits and sums that `pins` found."""
    for i, p in json.loads((out / "pins.json").read_text()).items():
        M.MARKS[i].update(p)
    from stumfos import brain
    return brain


def pins(out: Path) -> None:
    from stumfos import brain
    P: Dict[str, Any] = {}
    for m in brain.CATALOG:
        repo = re.match(r"https://huggingface\.co/([^/]+/[^/]+)/", m["url"])[1]                 # type: ignore[index]
        with urllib.request.urlopen(urllib.request.Request(f"https://huggingface.co/api/models/{repo}?blobs=true", headers={"User-Agent": "stumf-os"}), timeout=60) as r:
            d = json.load(r)
        F = {x["rfilename"]: x for x in d["siblings"]}
        L = [str(x) for x in d.get("tags") or []]
        for p in m["parts"]:
            if F[p["file"]]["size"] != p["bytes"]:
                raise SystemExit(f"{p['file']} has {F[p['file']]['size']} bytes now, not {p['bytes']}: look at it first")
        if "license:apache-2.0" not in L:
            raise SystemExit(f"{repo}: its licence isn't Apache 2.0 any more")
        P[m["id"]] = {"commit": d["sha"], "sha256": [F[p["file"]]["lfs"]["sha256"] for p in m["parts"]]}
        print(m["id"], d["sha"], *P[m["id"]]["sha256"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "pins.json").write_text(json.dumps(P, indent=1))


def run(id: str, out: Path) -> None:
    import os
    brain = use(out)
    import quiz
    say = lambda *a: print(time.strftime("%H:%M:%S"), *a, flush=True)            # noqa: E731
    d = brain.look()
    say("this computer:", json.dumps({k: v for k, v in d.items() if k != "gpus"}), f"{brain.points(d):.1f} points")
    R: Dict[str, Any] = {"id": id, "points": brain.points(d)}
    for i in dict.fromkeys([REF, id]):
        m, t0, said = brain.model(i), time.time(), [0]

        def tell(pc: float) -> None:
            if pc >= said[0]:
                said[0] += 25
                say(f"{i} {pc:.0f}%")
        brain.get(m, tell, polite=False)
        say(f"{i}: downloaded and its sum is right, {m['bytes'] / 1e6 / max(1, time.time() - t0):.0f} MB a second")
        R["ref" if i == REF else "own"] = r = brain.measure(m, d)
        say(i, json.dumps(r))
        if i != id:
            for f in brain.files(m):
                f.unlink()
    R.setdefault("own", R["ref"])
    m = brain.model(id)
    os.environ["STUMF_BRAIN_LOG"] = "4"
    p = brain.start(100, d=d, only=m)
    say("runs with", json.dumps({k: p[k] for k in ("where", "ctx", "words")}))
    right: List[bool] = []
    asked, wrote = time.time(), 0
    for n, (kind, q, most, schema, ok) in enumerate(quiz.QUIZ, 1):
        try:
            a = brain.ask([{"role": "user", "content": q}], most, schema)
        except brain.Stop as e:
            a = {"text": "", "tokens": 0, "why": str(e)}
        good = bool(a["text"]) and bool(ok(a["text"]))
        right.append(good)
        wrote += a["tokens"]
        print(f"{'ok   ' if good else 'WRONG'} {n:2} {kind:8} {' '.join(q.split())[-70:]!r} -> {' '.join(a['text'].split())[:230]!r} {a.get('why', '')}", flush=True)
    u = dict(x.split("=", 1) for x in brain.run("systemctl", "--user", "show", brain.UNIT, "-p", "MemoryPeak,MemoryCurrent").stdout.splitlines() if "=" in x)
    pid = brain.run("pgrep", "-n", "-f", "llama-server --model").stdout.strip()
    st = Path(f"/proc/{pid or 0}/status")
    held = re.search(r"RssAnon:\s+(\d+)", st.read_text()) if st.exists() else None
    brain.stop()
    log = brain.run("journalctl", "--user", "-u", brain.UNIT, "--no-pager", "-o", "cat").stdout
    parts = re.findall(r"(\S+)\s+(model|KV|RS|compute|output)\s+buffer size\s*=\s*([\d.]+) MiB", log)
    own = sum(float(x) for _, k, x in parts if k != "model")             # only this start wrote so much down
    say("memory parts:", parts[-12:])
    kv4 = m["kv_kb"] * (p["ctx"] - brain.CTX) / 1024
    R.update(quiz.marks(right), wrote=wrote, quiz_s=round(time.time() - asked), ctx=p["ctx"], peak_mb=int(u["MemoryPeak"]) >> 20 if u.get("MemoryPeak", "").isdigit() else 0, own_mb=int(held[1]) >> 10 if held else 0,
             needs_mb=round(((m["bytes"] >> 20) + (own or 400) - kv4 + 150) / 50 + .5) * 50)
    say(json.dumps(R))
    (out / f"{id}.json").write_text(json.dumps(R, indent=1))


def score(out: Path) -> str:
    P = json.loads((out / "pins.json").read_text())
    from stumfos import brain
    R = {f.stem: json.loads(f.read_text()) for f in out.glob("*.json") if f.stem in M.MARKS}
    L, new = ["| AI | smart | " + " | ".join(["facts", "sums", "orders", "data", "reading", "sorting", "code", "honest"]) + " | writes a second | reads a second | against the small one | peak memory | needs |", "|" + "---|" * 14], {}
    base = M.MARKS[REF]["active_mb"]
    rates = sorted(r["ref"]["tok_s"] * base / 1024 / r["points"] for r in R.values())
    rate = rates[len(rates) // 2] if rates else M.RATE
    for m in brain.CATALOG:
        i, r = m["id"], R.get(m["id"])
        k = {**M.MARKS[i], **P.get(i, {})}
        if r:
            k.update(smart=r["smart"], needs_mb=r["needs_mb"], active_mb=round(base * r["ref"]["tok_s"] / max(.01, r["own"]["tok_s"])), tested=True)
            L.append(f"| {m['name']} | **{r['smart']}** | " + " | ".join("{}/{}".format(*r["kinds"][x]) for x in ("facts", "sums", "orders", "data", "reading", "sorting", "code", "honest"))
                     + f" | {r['own']['tok_s']} | {r['own']['read_s']} | {r['own']['tok_s'] / max(.01, r['ref']['tok_s']):.2f} | {r['peak_mb']} MB | {k['needs_mb']} MB |")
        else:
            k = {**(k if i in TOO_BIG else M.MARKS[i]), "tested": M.MARKS[i].get("tested", False)}       # one that didn't run here is never handed to a PC on a guess
            L.append(f"| {m['name']} | {k['smart']} (estimate: {'too big for this computer' if i in TOO_BIG else 'not tested this time'}) |" + " |" * 12)
        new[i] = k
    best = max([k["smart"] for k in new.values() if k["tested"]] or [0])
    for n, i in enumerate(TOO_BIG, 1):                                      # bigger ones of the same family: at least as good as the best one tested
        new[i]["smart"] = max(new[i]["smart"], min(99, best + n))
    head = Path(M.__file__).read_text().split("PROVISIONAL = ")[0]
    text = (head + f"PROVISIONAL = {not all(k['tested'] for i, k in new.items() if i not in TOO_BIG)}\nVERSION = {M.VERSION + 1}                       # goes up with every new test, so each PC chooses again\n"
            f"RATE = {rate:.2f}                       # GB of an AI read in a second for each point of the processor (device.points)\n\nMARKS: Dict[str, Dict[str, Any]] = {{\n"
            "    # commit, sha256 (one for each file), smart (0-100, our own questions), active_mb (read for each word), needs_mb (with 4096 of context), tested\n"
            + "".join(f"    {json.dumps(i)}: {{" + ", ".join(f"{json.dumps(a)}: {b if isinstance(b, bool) else json.dumps(b)}" for a, b in k.items()) + "},\n" for i, k in new.items()) + "}\n")
    (out / "brain_marks.txt").write_text(text)
    t = "\n".join(L)
    (out / "RESULTS.txt").write_text(t + "\n")
    return t


if __name__ == "__main__":
    c, *a = sys.argv[1:]
    if c == "pins":
        pins(Path(a[0]))
    elif c == "run":
        run(a[0], Path(a[1]))
    else:
        print(score(Path(a[0])))
