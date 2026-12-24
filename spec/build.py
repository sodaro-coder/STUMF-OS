#!/usr/bin/env python3
"""spec/items.txt (the owner's lines, never reworded) + spec/status.json (state and proof) -> docs/SPEC_CHECKLIST.md.

    python3 spec/build.py                       write the checklist
    python3 spec/build.py set A2.8 done "proof"  record a state, then write it
States: open, partial, done, blocked, hardware (built, but only the real Beelink can prove it). "done", "partial", "blocked" and
"hardware" need a proof or a reason, and the build fails without one: nothing here is closed on somebody's word.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATES = {"open": "Open", "partial": "Partly", "done": "Done", "blocked": "Blocked", "hardware": "Needs the Beelink"}
NAMES = {"A": "Automatic STUMF V3 synchronization and updates", "P": "The photo", "B": "Master Prompt 2", "Q": "His answers", "X": "Around the prompts"}


def items():
    out = []
    for ln in (HERE / "items.txt").read_text(encoding="utf-8").splitlines():
        if ln.strip() and not ln.startswith("#"):
            i, _, t = ln.partition("|")
            out.append((i.strip(), t.strip()))
    if len({i for i, _ in out}) != len(out):
        raise SystemExit("the same ID is used twice in items.txt")
    return out


def load():
    f = HERE / "status.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def summary():
    st, n = load(), dict.fromkeys(STATES, 0)
    for i, _ in items():
        n[(st.get(i) or {}).get("state", "open")] += 1
    return n


def main(a):
    st, known = load(), dict(items())
    if a[:1] == ["set"]:
        ids, state, proof = a[1].split(","), a[2], " ".join(a[3:])
        for i in ids:
            if i not in known or state not in STATES:
                raise SystemExit(f"unknown item or state: {i} {state}")
            st[i] = {"state": state, "proof": proof}
        (HERE / "status.json").write_text(json.dumps(st, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    bad = [i for i, x in st.items() if i not in known or x.get("state") not in STATES or (x["state"] != "open" and not x.get("proof"))]
    if bad:
        raise SystemExit("no proof or an unknown item: " + ", ".join(bad))
    n = summary()
    out = ["# STUMF OS: every line of the spec", "", "Written by `spec/build.py` from `spec/items.txt` and `spec/status.json`. Don't edit this file.", "",
           f"{len(known)} lines: " + ", ".join(f"{STATES[k].lower()} {v}" for k, v in n.items()) + ".", ""]
    sec = ""
    for i, t in items():
        if i[0] != sec:
            sec = i[0]
            out += [f"## {NAMES[sec]}", "", "| | Line | State | Proof or reason |", "|---|---|---|---|"]
        x = st.get(i) or {}
        out.append(f"| {i} | {t} | {STATES[x.get('state', 'open')]} | {x.get('proof', '')} |".replace("->", "→"))
        nxt = [j for j, _ in items()]
        k = nxt.index(i)
        if k + 1 < len(nxt) and nxt[k + 1][0] != sec:
            out.append("")
    (HERE.parent / "docs").mkdir(exist_ok=True)
    (HERE.parent / "docs" / "SPEC_CHECKLIST.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(n)


if __name__ == "__main__":
    main(sys.argv[1:])
