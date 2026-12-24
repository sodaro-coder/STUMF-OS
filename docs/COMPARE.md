# STUMF OS beside Fedora Workstation, Ubuntu and Linux Mint

## Size and weight
Measured the same way in the same virtual machine (4 GB, 4 processors), three minutes after the desktop was up: `lab/compare.py`, workflow "Beside other systems", results on branch `lab`, folders `beside-*`.

<!-- numbers -->
Measured 2026-12-24, all started from their own stick image. STUMF himself is not in STUMF OS's row: he is loaded from his own file and brings it to about 760 MB on a PC with 2 GB.

| | STUMF OS | Fedora Workstation 44 | Ubuntu 26.04.1 | Linux Mint 27 |
|---|---|---|---|---|
| Seconds until the desktop is there (two runs) | 7 and 12 | 30 and 38 | 73 and 63 | 33 |
| Memory at rest | 625 MB | 1,957 MB | 1,440 MB | 940 MB |
| Processor at rest | 0% | 0.1% | 0% | 0% |
| Programs running | 179 | 265 | 259 | 213 |
| Services running | 22 | 40 | 30 | 27 |
| Download | 1.7 GB, a local AI's program included | 2.9 GB | 6.5 GB | 3.3 GB |

The room each takes once installed isn't in the table: from a stick every system counts its own files differently, so those numbers couldn't be compared fairly.

## What they can do
**In**: there after the install. **One step**: one press in Apps, or tell STUMF. **Out**: left out, with the reason.

| | STUMF OS | The other three |
|---|---|---|
| Wi-Fi, cable, Bluetooth, sound, several screens, scaling, turning | In | In |
| Night light, screen pictures and films, lock screen, brightness, power settings | In | In |
| VPN: WireGuard and OpenVPN files | In | In |
| Tailscale | In | One step |
| Files, archives, text, pictures, PDF, terminal | In | In |
| Browser with hardware video | In (Chromium) | In (Firefox) |
| Printers | In | In |
| Task manager, drive health, heat | In | In, spread over several apps |
| Firmware news, updates of apps and system in one place | In | In |
| An update that goes wrong goes back by itself; earlier versions picked at the start | In | Mint has snapshots by hand; the others don't |
| Firewall, SELinux or AppArmor, Secure Boot | In | In |
| Apps from Flathub and Fedora | One step | In (Fedora, Mint), snaps on Ubuntu |
| Windows programs, Steam and games | One step | One step |
| Containers | In (podman) | One step |
| Office (LibreOffice) | One step | In |
| Scanner app | One step | In |
| Screen reader, large text | Large text in, reader one step | In |
| Chinese, Japanese and other input methods, other languages | One step | In |
| Disk encryption set up at the install | Out: STUMF OS shares the owner's existing drive, and encrypting it would mean erasing it | In |
| Sleep | In: a closed laptop on its battery sleeps. On mains power the PC stays awake, because STUMF works around the clock | In |
| An installer for any drive layout | Out: it goes beside a Fedora on btrfs, or instead of everything on that PC | In |
| An assistant that sees the screen when asked, runs the PC, talks and works by himself | In | No |

## Which PCs
One file starts PCs with a 64-bit Intel or AMD processor, with UEFI (Secure Boot on or off) or from before UEFI. The smallest that passes every check has 1.5 GB of memory and one processor; STUMF himself ran as its desktop there too, with two processors. The runs are in `lab`, folders `sizes-*`.
It can't start 32-bit PCs, Apple's own chips, Raspberry Pi and other ARM boards, or phones: they need programs built for another processor. A phone uses STUMF through its browser. An ARM version is written down as a later step: the same `image/build.sh` with Fedora's ARM packages, plus each board's own startup files.
