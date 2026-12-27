#!/usr/bin/env python3
"""The virtual test machine. Starts a disk or a stick in QEMU the way a real PC would (UEFI firmware, a USB stick, a screen), runs a test
script inside the guest without changing the image under test, takes pictures of the screen, and returns what happened.

The script gets in through a small extra drive and a one-time unit handed over by the firmware (systemd credentials): the image itself has no
test hook, no open port and no extra account."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

UNIT = """[Unit]
Description=Lab test
After=multi-user.target graphical.target
[Service]
Type=oneshot
TimeoutStartSec=infinity
ExecStart=/usr/bin/env bash -c 'mkdir -p /run/lab && mount -o ro /dev/disk/by-label/LABTEST /run/lab && exec bash /run/lab/run.sh'
StandardOutput=file:/dev/ttyS1
StandardError=inherit
[Install]
WantedBy=multi-user.target
"""


class VM:
    def __init__(self, drives, out: Path, mem=4096, cpus=4, script="", files=(), secure=False, net=True, size="1920x1080", cmdline_serial=True, stick=None, vars_file=None, stick_first=True, bios=False, rtc="", laptop=False, card=None):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="stumf-vm-"))
        kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
        self.kvm = kvm
        fw = Path("/usr/share/OVMF")
        code = None if bios else next(p for p in ([fw / "OVMF_CODE_4M.secboot.fd", fw / "OVMF_CODE_4M.ms.fd"] if secure else [fw / "OVMF_CODE_4M.fd", fw / "OVMF_CODE.fd"]) if p.exists())
        vf = Path(vars_file) if vars_file else self.tmp / "vars.fd"
        if not bios and not vf.exists():
            shutil.copy(next(p for p in ([fw / "OVMF_VARS_4M.ms.fd"] if secure else [fw / "OVMF_VARS_4M.fd", fw / "OVMF_VARS.fd"]) if p.exists()), vf)
        w, h = size.split("x")
        # the Beelink's N5095 has no AVX, so the test machine has none either: programs take the same paths here as there
        # (a whole older model, not the host's with AVX struck out: what builds on AVX would still be promised, and the kernel dies of it)
        a = ["qemu-system-x86_64", "-machine", "q35,smm=on" if secure else "q35", *(["-rtc", f"base={rtc}"] if rtc else []), "-m", str(mem), "-smp", str(cpus), *(["-enable-kvm", "-cpu", "Westmere,+movbe,+rdrand"] if kvm else ["-accel", "tcg,thread=multi", "-cpu", "max,avx=off,avx2=off,fma=off"]),
             *([] if bios else ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={code}", "-drive", f"if=pflash,format=raw,unit=1,file={vf}"]),
             "-device", f"virtio-vga,xres={w},yres={h}", "-display", "none", "-device", "qemu-xhci,id=x", "-device", "usb-kbd", "-device", "usb-tablet", "-device", "virtio-rng-pci",
             "-audiodev", "none,id=a0", "-device", "intel-hda", "-device", "hda-duplex,audiodev=a0",
             "-serial", f"file:{self.out}/console.log", "-serial", f"file:{self.out}/test.log", "-qmp", f"unix:{self.tmp}/qmp,server,wait=off", "-name", "stumf-lab"]
        if secure:
            a += ["-global", "driver=cfi.pflash01,property=secure,value=on"]
        for n, d in enumerate(drives):
            fmt = "qcow2" if str(d).endswith("qcow2") else "raw"
            a += ["-drive", f"if=none,id=d{n},format={fmt},file={d},cache=unsafe,discard=unmap", "-device", f"ide-hd,drive=d{n},bus=ide.{n},rotation_rate=1,bootindex={2 + n}"]
        if card:        # storage soldered in, as in a small laptop (/dev/mmcblk0). This firmware can't start from it: later starts give the same file as a drive
            a += ["-device", "sdhci-pci", "-drive", f"if=none,id=card,format=raw,file={card},cache=unsafe,discard=unmap", "-device", "sd-card,drive=card"]
        if stick:
            a += ["-drive", f"if=none,id=stick,format=raw,file={stick},cache=unsafe", "-device", f"usb-storage,drive=stick,removable=on,bootindex={1 if stick_first else 9}"]
        if script:
            t = self.tmp / "t"
            t.mkdir()
            (t / "run.sh").write_text(script)
            for f in files:
                shutil.copy(f, t)
            img = self.tmp / "lab.img"
            size_mb = sum(f.stat().st_size for f in t.iterdir()) // 1048576 * 11 // 10 + 40
            subprocess.run(["truncate", "-s", f"{size_mb}M", img], check=True)
            subprocess.run(["mkfs.ext4", "-q", "-L", "LABTEST", "-d", t, img], check=True)
            a += ["-drive", f"if=virtio,format=raw,file={img},readonly=on",
                  "-smbios", "type=11,value=io.systemd.credential.binary:systemd.extra-unit.lab-test.service=" + base64.b64encode(UNIT.encode()).decode(),
                  "-smbios", "type=11,value=io.systemd.credential.binary:systemd.unit-dropin.multi-user.target=" + base64.b64encode(b"[Unit]\nWants=lab-test.service\n").decode()]
        if laptop:      # like a small laptop with 4 GB: a security chip (GRUB then reads every file it opens into memory whole), and only 2 GB of the memory below 4 GB
            a[a.index("-machine") + 1] += ",max-ram-below-4g=2G"
            self.chip = subprocess.Popen(["swtpm", "socket", "--tpm2", "--tpmstate", f"dir={self.tmp}", "--ctrl", f"type=unixio,path={self.tmp}/chip", "--terminate"])
            for _ in range(50):
                if (self.tmp / "chip").exists():
                    break
                time.sleep(.1)
            a += ["-chardev", f"socket,id=chip,path={self.tmp}/chip", "-tpmdev", "emulator,id=tpm0,chardev=chip", "-device", "tpm-crb,tpmdev=tpm0"]
        a += ["-nic", "user,model=virtio-net-pci" if net else "none"]
        self.p = subprocess.Popen(a, stdout=open(self.out / "qemu.log", "w"), stderr=subprocess.STDOUT)
        for _ in range(100):
            if (self.tmp / "qmp").exists():
                break
            time.sleep(.1)
        self.q = socket.socket(socket.AF_UNIX)
        self.q.connect(str(self.tmp / "qmp"))
        self.f = self.q.makefile("rw")
        self.f.readline()
        self.cmd("qmp_capabilities")

    def cmd(self, name, **args):
        self.f.write(json.dumps({"execute": name, "arguments": args}) + "\n")
        self.f.flush()
        while True:
            ln = self.f.readline()
            if not ln:
                raise ConnectionError("the machine is off")
            d = json.loads(ln)
            if "return" in d or "error" in d:
                return d

    def picture(self, name):
        f = self.out / f"{name}.png"
        self.cmd("screendump", filename=str(f.absolute()), format="png")
        for _ in range(50):
            if f.exists() and f.stat().st_size > 500:
                break
            time.sleep(.1)
        return f

    def keys(self, *ks, hold=60):
        self.cmd("send-key", keys=[{"type": "qcode", "data": k} for k in ks], **{"hold-time": hold})
        time.sleep(.12)

    def type(self, text):
        m = {" ": "spc", "-": "minus", ".": "dot", "/": "slash", "\n": "ret", ",": "comma", "=": "equal", ";": "semicolon", "'": "apostrophe"}
        for c in text:
            self.keys(*(["shift", c.lower()] if c.isupper() else [m.get(c, c)]))

    def click(self, x, y, w=1920, h=1080, button="left"):
        pos = [{"type": "abs", "data": {"axis": "x", "value": int(x * 32767 / w)}}, {"type": "abs", "data": {"axis": "y", "value": int(y * 32767 / h)}}]
        self.cmd("input-send-event", events=pos)
        time.sleep(.15)
        for d in (True, False):
            self.cmd("input-send-event", events=[{"type": "btn", "data": {"down": d, "button": button}}])
            time.sleep(.08)

    def log(self):
        f = self.out / "test.log"
        return f.read_text(errors="replace") if f.exists() else ""

    def wait_for(self, pattern, seconds, step=1.0):
        end = time.time() + seconds
        while time.time() < end:
            m = re.search(pattern, self.log(), re.M)
            if m:
                return m
            if self.p.poll() is not None:
                return re.search(pattern, self.log(), re.M)
            time.sleep(step)
        return None

    def run(self, seconds):
        """Follow the guest script. It can ask for a picture (@@shot name), keys (@@keys meta_l), typing (@@type text), a click (@@click x y) and says @@done."""
        end, seen, ok = time.time() + seconds, 0, None
        while time.time() < end:
            t = self.log()
            L = t[:t.rfind("\n") + 1].splitlines()              # a line still being written waits for its end
            for ln in L[seen:]:
                m = re.match(r"@@(\w+) ?(.*)", ln.strip())
                if not m:
                    continue
                k, v = m.groups()
                try:
                    if k == "shot":
                        self.picture(v)
                    elif k == "keys":
                        self.keys(*v.split())
                    elif k == "type":
                        self.type(v)
                    elif k == "click":
                        self.click(*[int(x) for x in v.split()[:2]])
                    elif k == "cut":              # the power goes out, right now
                        self.kill()
                        return "cut"
                    elif k == "done":
                        ok = v.strip() or "ok"
                except (ConnectionError, BrokenPipeError):
                    pass
            seen = len(L)
            if ok or self.p.poll() is not None:
                break
            time.sleep(.5)
        return ok or ("off" if self.p.poll() is not None else "timeout")

    def off(self, seconds=90):
        try:
            self.cmd("system_powerdown")
            self.p.wait(seconds)
        except (subprocess.TimeoutExpired, ConnectionError, BrokenPipeError):
            self.kill()

    def kill(self):
        self.p.kill()
        self.p.wait()

    def clean(self):
        if self.p.poll() is None:
            self.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)


def stick_image(folder: Path, img: Path, size_mb: int = 0) -> Path:
    """An "empty FAT32 stick with the files copied onto it", made exactly like Windows would: one FAT32 part, labelled STUMF-USB."""
    need = sum(f.stat().st_size for f in Path(folder).rglob("*") if f.is_file()) // 1048576 + 200
    subprocess.run(["rm", "-f", img], check=True)
    subprocess.run(["truncate", "-s", f"{max(need, size_mb) + 1}M", img], check=True)
    subprocess.run(["sfdisk", "-q", img], input="label: dos\nstart=2048, type=c, bootable\n", text=True, check=True)
    subprocess.run(["mformat", "-i", f"{img}@@1M", "-F", "-v", "STUMF-USB", "::"], check=True)
    subprocess.run(["mcopy", "-i", f"{img}@@1M", "-s", "-Q", *[str(x) for x in sorted(Path(folder).iterdir())], "::"], check=True)
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stick")
    ap.add_argument("--drive", action="append", default=[])
    ap.add_argument("--script")
    ap.add_argument("--file", action="append", default=[])
    ap.add_argument("--out", default="lab-out")
    ap.add_argument("--mem", type=int, default=4096)
    ap.add_argument("--seconds", type=int, default=600)
    ap.add_argument("--secure", action="store_true")
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--cpus", type=int, default=4)
    ap.add_argument("--bios", action="store_true", help="a PC from before UEFI")
    ap.add_argument("--laptop", action="store_true", help="a small laptop: a security chip, and half of the memory out of the startup menu's reach")
    ap.add_argument("--clock-behind", type=float, default=0, help="hours the PC's own clock is behind UTC, as Windows leaves it")
    ap.add_argument("--start-keys", default="", help="keys for a startup menu, before the system runs: \"20 ret, 5 ret\" waits 20 s, takes a picture, presses Enter, and so on")
    x = ap.parse_args()
    vm = VM(x.drive, Path(x.out), mem=x.mem, script=Path(x.script).read_text() if x.script else "", files=x.file, secure=x.secure, stick=x.stick, size=x.size, cpus=x.cpus, bios=x.bios, laptop=x.laptop, rtc=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - x.clock_behind * 3600)) if x.clock_behind else "")
    try:
        for i, k in enumerate(k for k in x.start_keys.split(",") if k.strip()):
            wait, *ks = k.split()
            time.sleep(float(wait))
            vm.picture(f"menu-{i + 1}")
            if ks:
                vm.keys(*ks)
        r = vm.run(x.seconds)
        print("result:", r, "| hardware speed" if vm.kvm else "| emulated")
        if r != "ok":
            try:
                vm.picture("last")
            except (ConnectionError, BrokenPipeError):
                pass
        if vm.p.poll() is None:
            vm.off(60)
    finally:
        vm.clean()
    sys.exit(0 if r == "ok" else 1)
