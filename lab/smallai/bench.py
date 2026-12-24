"""Runs one model through the made-up examples and writes what happened, every answer included.

    python3 lab/smallai/bench.py MODEL_ID model.gguf llama-server OUT_DIR
    python3 lab/smallai/bench.py --score OUT_DIR            reads every result there, writes RESULTS.txt and RESULTS.json

THE MARKS, set before any model was run. A job is passed when, on the NEW examples, which tuned nothing,
  * at least 85 in 100 of the answers it was sure of are right (90 for sorting and tagging), and
  * it was sure of at least half of them (less than that saves too little), and
  * at least 99 in 100 of all its answers are valid JSON of the right form.
A model is out when everything it uses (its file, its working space, its cache of earlier questions) goes over 3072 MB. The winner passes the most jobs; then the most right answers it was sure of; when two are
within 3 in 100 of each other, the one that needs less work (seconds for the whole test) wins."""
from __future__ import annotations

import hashlib
import json
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent.parent)]
from examples import all_examples                 # noqa: E402
from stumfos import smallai as S                  # noqa: E402

RIGHT = {S.SORT: .90, S.TAG: .90, S.ROUTE: .85, S.FIELDS: .85, S.SUMMARY: .85}
KEPT, VALID, MEMORY_MB = .5, .99, 3072
STEPS = (.5, .6, .7, .8, .85, .9, .95, .97, .99)
TUNE = .95


def same(a: Any, b: Any) -> bool:
    """One pulled-out detail against the right one: the same words or number, a word more or less around it is fine."""
    if not a or not b:
        return not a and not b
    x, y = S._flat(a), S._flat(b)
    if x == y or S._numbers(a) and S._numbers(a) == S._numbers(b):
        return True
    p, q = set(x.split()), set(y.split())
    return (p <= q or q <= p) and len(p & q) / max(len(p), len(q)) >= .5


def right(job: str, want: Any, got: Any) -> bool:
    if got is None:
        return False
    if job in S.PICKS:
        return got == want
    if job == S.FIELDS:
        return all(same(got.get(k), v) for k, v in want.items())
    low = " " + str(got).lower() + " "
    return all(any(re.search(rf"(?<![\w.]){re.escape(w)}(?!\d)", low) for w in group) for group in want)


def test(mid: str, model: Path, server: str, out: Path) -> None:
    r = S.Runner(model, max_mb=S.HARD_MB, threads=4, cpu_percent=400, server=server)
    print(" ".join(r.command()), flush=True)
    t0 = time.time()
    r.start(wait=300)
    began = time.time() - t0
    rows: List[Dict[str, Any]] = []
    seen: Dict[str, int] = {}
    try:
        for job, more, want, text, tune in all_examples():
            n = seen[job] = seen.get(job, -1) + 1
            t1 = time.time()
            try:
                reply = r.ask(S.request(job, text, **more), timeout=300)
                j, sp = S.judge(job, reply, text, keep=0, **more), S.speed(reply)
                raw = str(((reply.get("choices") or [{}])[0].get("message") or {}).get("content"))
            except Exception as e:                   # a crash is a wrong answer, and it's written down
                j, sp, raw = {"value": None, "score": 0.0, "valid": False, "why": f"{type(e).__name__}: {e}"[:200]}, {}, ""
                if not r.running():
                    r.start(wait=300)
            rows.append({"job": job, "n": n, "tune": tune, "want": want, "got": j["value"], "right": right(job, want, j["value"]), "score": j["score"],
                         "valid": j["valid"], "why": j["why"], "seconds": round(time.time() - t1, 2), **sp, **({} if j["valid"] else {"raw": raw[:300]})})
            print(job, n, "ok " if rows[-1]["right"] else "BAD", f"{j['score']:.2f}", rows[-1]["seconds"], "" if rows[-1]["right"] else f"{j['value']!r:.120} {j['why']}", flush=True)
        used = r.usage()
        file_mb = model.stat().st_size >> 20            # the file's pages count too, also when the system had already read them for somebody else
        used["peak_mb"] = max(used["peak_mb"], used["own_mb"] + file_mb)
    finally:
        r.stop()
    h = hashlib.sha256()
    with model.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{mid}.json").write_text(json.dumps({"id": mid, **json.loads((HERE / "models.json").read_text())[mid], "sha256": h.hexdigest(), "real_bytes": model.stat().st_size,
                                                 "start_s": round(began, 1), "memory": used, "rows": rows}, indent=1))


def marks(rows: List[Dict[str, Any]], job: str) -> Dict[str, Any]:
    tune, real = ([x for x in rows if x["job"] == job and x["tune"] is t] for t in (True, False))
    keep = None
    for s in STEPS:
        k = [x for x in tune if x["score"] >= s]
        if k and sum(x["right"] for x in k) / len(k) >= TUNE:
            keep = s
            break
    k = [x for x in real if keep is not None and x["score"] >= keep]
    ok = sum(x["right"] for x in k)
    m = {"keep": keep, "of": len(real), "sure": len(k), "sure_right": ok, "all_right": sum(x["right"] for x in real),
         "valid": round(sum(x["valid"] for x in tune + real) / max(1, len(tune + real)), 3)}
    m["passed"] = bool(k) and ok / len(k) >= RIGHT[job] and len(k) / len(real) >= KEPT and m["valid"] >= VALID
    return m


def score(out: Path) -> int:
    res = []
    for f in sorted(out.rglob("*.json")):
        d = json.loads(f.read_text())
        if "rows" not in d:
            continue
        R = d.pop("rows")
        for x in R:
            x["right"] = right(x["job"], x["want"], x["got"])
        d["jobs"] = {j: marks(R, j) for j in S.JOBS}
        d["passed"] = sum(m["passed"] for m in d["jobs"].values())
        d["sure_right"] = sum(m["sure_right"] for m in d["jobs"].values() if m["passed"])
        d["of"] = sum(m["of"] for m in d["jobs"].values())
        d["seconds"] = round(sum(x["seconds"] for x in R))
        d["write_per_s"] = round(statistics.median([x["write_per_s"] for x in R if x.get("write_per_s")] or [0]), 1)
        d["read_per_s"] = round(statistics.median([x["read_per_s"] for x in R if x.get("read_per_s")] or [0]), 1)
        d["fits"] = 0 < d["memory"]["peak_mb"] <= MEMORY_MB
        res.append(d)
    if not res:
        print("no results")
        return 1
    fit = [d for d in res if d["fits"]] or res
    top = max(d["passed"] for d in fit)
    first = [d for d in fit if d["passed"] == top]
    best = max(d["sure_right"] / d["of"] for d in first)
    win = min((d for d in first if d["sure_right"] / d["of"] >= best - .03), key=lambda d: d["seconds"])
    L = ["SMALL AI TEST", "Made-up examples. Marks count only the new examples, which tuned nothing. Speed is GitHub's computer with AVX off, not the owner's PC.", ""]
    L.append(f"{'model':<16}{'file':>8}{'memory':>9}{'start':>7}{'read/s':>8}{'write/s':>8}{'test':>7}   " + "".join(f"{j:>17}" for j in S.JOBS) + "  passed")
    for d in sorted(res, key=lambda d: (-d["passed"], -d["sure_right"])):
        cells = "".join(f"{('ok ' if m['passed'] else '-- ') + str(m['sure_right']) + '/' + str(m['sure']) + ' of ' + str(m['of']):>17}" for m in d["jobs"].values())
        L.append(f"{d['id']:<16}{d['real_bytes'] / 1e9:>6.2f}GB{d['memory']['peak_mb']:>7}MB{d['start_s']:>6}s{d['read_per_s']:>8}{d['write_per_s']:>8}{d['seconds']:>6}s   {cells}  {d['passed']}/5" + ("" if d["fits"] else "  TOO MUCH MEMORY"))
    L += ["", "A cell reads: right / sure, of how many. 'ok' = that job is passed. How sure it must be, and valid JSON:"]
    L += [f"{d['id']:<16}" + "  ".join(f"{j} {m['keep']} ({m['valid']:.0%} valid, {m['all_right']}/{m['of']} right if every answer counted)" for j, m in d["jobs"].items()) for d in res]
    L += ["", f"WINNER: {win['id']}  sha256 {win['sha256']}  {win['real_bytes']} bytes", "Jobs it passed: " + (", ".join(j for j, m in win["jobs"].items() if m["passed"]) or "none"),
          "Jobs that stay with the bigger AIs: " + (", ".join(j for j, m in win["jobs"].items() if not m["passed"]) or "none")]
    (out / "RESULTS.txt").write_text("\n".join(L) + "\n")
    (out / "RESULTS.json").write_text(json.dumps({"winner": win["id"], "models": res}, indent=1))
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--score"]:
        sys.exit(score(Path(sys.argv[2])))
    test(sys.argv[1], Path(sys.argv[2]).resolve(), str(Path(sys.argv[3]).resolve()), Path(sys.argv[4]))
