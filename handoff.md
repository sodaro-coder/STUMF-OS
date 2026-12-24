# STUMF OS handoff: START HERE

Read this first, every time, whichever AI you are. Update it in the same push as your work, so the next one can go on at once.

## Two rules that decide everything else
1. **One STUMF, one desktop, one brain.** STUMF OS is the PC under STUMF. The desktop is STUMF V3's own native app started with `--desktop`; the brain is his own server. Never build a second shell, assistant, memory or orchestrator here.
2. **The owner's PC is the last step.** Everything is proven in a virtual machine, then from a USB stick, before anything touches the PC he uses. Nothing in this repository may change a real PC by itself, erase or resize an existing system, or overwrite his data.

## What goes where
| | |
|---|---|
| `image/` | what the system is made of: `packages.txt`, `overlay/` (files put on top of Fedora), `build.sh` (Fedora container -> tree), `pack.sh` (tree -> USB stick files, also what the installer uses) |
| `stumfos/` | STUMF OS's own code, standard library only: startup menu and versions (`boot.py`), updates (`osupdate.py`, `v3.py`, `contract.py`, `manager.py`), undo points, admin helper (`daemon.py`, `policy.py`), checks, live stick, rescue |
| `installer/` | puts it beside an existing Fedora on btrfs, and takes it off again |
| `lab/` | the test machine: starts sticks and disks in QEMU with UEFI, runs a script inside, takes pictures |
| `tests/` | quick tests with no virtual machine: `python3 -m unittest discover -s tests` |

This repository is public while it's being tested: no keys, nothing personal, no STUMF V3 code. The full spec, its checklist and the compatibility map are in the private V3 repository under `docs/os/`.

## How it works, in short
* Fedora 44's packages, their signatures checked. Everything lives in one folder, `stumfos/`, at the top of the existing btrfs file system: `sys/<version>` (one read-only system each), `var`, `boot/`, `state.json`. No partition is made or changed.
* The PC's own startup menu gets one extra line. A new version is on trial for two starts; if it isn't healthy, the menu goes back to the good one by itself.
* `/home` is the PC's own, so STUMF, his memory and Tailscale's name are the same in both systems. Only one system runs at a time, so there's never a second STUMF.
* STUMF works without asking except for money and passwords. Admin work goes through `stumf-osd`: everyday jobs are free, anything else runs in a box that can't reach a drive, a password or the startup menu, and the rest asks for the PC password.

## Where it stands
2026-12-24: the system's own code and the image build are written. Next: get the image to start in the test machine (`.github/workflows/image.yml`), then the installer, then the desktop in V3.
