#!/usr/bin/env python3
"""Installing beside an existing Fedora, as one story on one disk that is kept from start to start: install, the first start as a test,
picking either system, updates that work, updates that break in every way we could think of, power cuts, going back, and taking it off.

    lab/story.py --disk old.img --stick stick.img --out DIR [--only NAME,NAME]"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vm  # noqa: E402

HERE = Path(__file__).resolve().parent
# name, guest script, extra: stick = plugged in, cut = the power goes out during it, expect = how the start ends
STORY = [
    ("01-fedora-before", "s_before.sh", {}),
    ("02-install-power-cut", "s_install_cut.sh", {"stick": True, "expect": "cut"}),
    ("03-fedora-unharmed", "s_unharmed.sh", {}),
    ("04-install", "s_install.sh", {"stick": True}),
    ("05-first-start", "s_first.sh", {"env": "WANT=stumfos", "size": "1920x1080"}),
    ("06-fedora-is-default", "s_fedora_again.sh", {}),
    ("07-back-in-stumfos", "s_v3.sh", {"env": "WANT=stumfos", "seconds": 1800}),
    ("08-system-update", "s_osupdate.sh", {"env": "WANT=stumfos", "mem": 6144, "seconds": 2400}),
    ("09-updated", "s_updated.sh", {"env": "WANT=stumfos"}),
    ("10-update-power-cut", "s_update_cut.sh", {"env": "WANT=stumfos", "expect": "cut"}),
    ("11-after-the-cut", "s_after_cut.sh", {"env": "WANT=stumfos"}),
    ("12-broken-system-goes-back", "s_wentback.sh", {"env": "WANT=stumfos", "seconds": 1200}),
    ("13-sick-system-goes-back", "s_wentback2.sh", {"env": "WANT=stumfos", "seconds": 1500}),
    ("14-go-back-by-hand", "s_goback.sh", {"env": "WANT=stumfos"}),
    ("15-menu-lost", "s_menu_lost.sh", {}),
    ("16-stick-repairs", "s_stick.sh", {"stick": True, "stick_first": True}),
    ("17-back-after-the-stick", "s_after_stick.sh", {"env": "WANT=stumfos"}),
    ("18-remove", "s_remove.sh", {}),
    ("19-fedora-as-before", "s_as_before.sh", {}),
]
# the same PC again, from the USB stick and instead of everything
REPLACE = [
    ("r1-a-full-pc", "r_full.sh", {}),
    ("r2-stick-replaces", "r_stick.sh", {"stick": True, "stick_first": True, "seconds": 2400}),
    ("r3-first-start-power-cut", "r_first.sh", {"expect": "cut", "seconds": 2400}),
    ("r4-goes-on-after-the-cut", "r_after.sh", {"seconds": 1500}),
    ("r5-only-stumfos", "r_only.sh", {"seconds": 1200}),
    ("r6-stick-says-no", "r_again.sh", {"stick": True, "stick_first": True}),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", required=True)
    ap.add_argument("--stick", required=True)
    ap.add_argument("--out", default="story")
    ap.add_argument("--only", default="")
    ap.add_argument("--replace", action="store_true", help="the other story: from the stick, instead of everything")
    ap.add_argument("--secure", action="store_true")
    ap.add_argument("--stop-at-failure", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    vf, rows, bad = out / "vars.fd", [], 0
    for name, script, x in (REPLACE if a.replace else STORY):
        if a.only and not any(name.startswith(o) for o in a.only.split(",")):
            continue
        t = time.time()
        m = vm.VM([a.disk], out / name, mem=x.get("mem", 4096), script=(x.get("env", "") + "\n" + (HERE / ("replace" if a.replace else "story") / script).read_text()), files=[HERE / "box.sh", HERE / "lib.sh", HERE / "story" / "slib.sh", HERE / "fullstumf.py"], secure=a.secure,
                  stick=a.stick if x.get("stick") else None, stick_first=x.get("stick_first", False), vars_file=vf, size=x.get("size", "1280x800"))
        try:
            r = m.run(x.get("seconds", 900))
            if r not in ("cut", "off"):
                try:
                    m.picture("end")
                except (ConnectionError, BrokenPipeError):
                    pass
                m.off(120)
        finally:
            m.clean()
        log = (out / name / "test.log").read_text(errors="replace")
        fails = [ln[5:] for ln in log.splitlines() if ln.startswith("FAIL ")]
        ok = r == x.get("expect", "ok") and not fails
        bad += not ok
        rows.append({"start": name, "ok": ok, "ended": r, "seconds": round(time.time() - t), "passed": sum(1 for ln in log.splitlines() if ln.startswith("PASS ")), "failed": fails})
        print(("ok   " if ok else "FAIL ") + f"{name}: {rows[-1]['passed']} checks passed, {rows[-1]['seconds']} s, ended {r}", flush=True)
        for f in fails:
            print("       ", f[:300], flush=True)
        if not ok:
            print("\n".join("       > " + ln[:300] for ln in log.splitlines()[-60:]), flush=True)
            if a.stop_at_failure or r == "timeout" or any(f.startswith(("the installer finished", "it finished")) for f in fails) or (len(rows) > 1 and not rows[-2]["ok"]):
                print("Stopped here: what follows stands on this.", flush=True)
                break
    (out / "story.json").write_text(json.dumps(rows, indent=1))
    print(f"{len(rows) - bad} of {len(rows)} starts went as they should")
    return 1 if bad else 0


if __name__ == "__main__":
    _ = (shutil, subprocess)
    sys.exit(main())
