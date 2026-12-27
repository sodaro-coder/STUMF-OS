#!/usr/bin/env python3
"""The exact file people download, from a Ventoy stick, on a laptop with Windows: installed for real, then started without the stick. Nothing helps it
along: the drive that opens the installer in the other tests is hidden first, so this passes only with a file that is allowed to install.
    python3 lab/story_final.py VENTOY.img LAPTOP.img OUT"""
import sys
from pathlib import Path

import vm

HERE = Path(__file__).resolve().parent
FILES = [HERE / "lib.sh", HERE / "box.sh", HERE / "laptop/llib.sh"]
HIDE = """export D=$(lsblk -dnpo NAME,TRAN | awk '$2=="sata"{print $1}'); rm -f /dev/disk/by-label/LABTEST
. /run/lab/lib.sh
t "this file is one that may install" 'cd /usr/lib/stumf-os && python3 -I -c "import sys;sys.path.insert(0,\\"/usr/lib/stumf-os\\");from stumfos import live;assert live.released()" && [ ! -e /dev/disk/by-label/LABTEST ]'
"""


def main() -> int:
    stick, disk, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    install = HIDE + (HERE / "laptop/l_install.sh").read_text().replace(". /run/lab/lib.sh\n", "").replace("/dev/mmcblk0", "$D").replace("it goes on after the power cut, and finishes", "it finishes")
    bad = 0
    for name, script, st, seconds in (("f1-install", install, stick, 3000), ("f2-without-the-stick", (HERE / "laptop/l_first.sh").read_text(), None, 1200)):
        m = vm.VM([disk], out / name, mem=4096, script=script, files=FILES, laptop=True, stick=st, stick_first=True, vars_file=out / "vars.fd", size="1366x768")
        try:
            if st:
                import time
                for wait in (25, 6, 4):                    # Ventoy's own menu, its way of starting, STUMF OS's menu
                    time.sleep(wait)
                    m.picture(f"menu-{wait}")
                    if wait != 4:
                        m.keys("ret")
            r = m.run(seconds)
            if r != "ok":
                m.picture("last")
            if m.p.poll() is None:
                m.off(90)
        finally:
            m.clean()
        log = m.log()
        print(f"{'ok  ' if r == 'ok' else 'FAIL'} {name} ({r})", *[x for x in log.splitlines() if x.startswith(("PASS", "FAIL"))], sep="\n  ", flush=True)
        if r != "ok":
            bad += 1
            print("\n".join(log.splitlines()[-60:]))
            break
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
