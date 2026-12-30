# STUMF OS handoff: START HERE

Read this first, every time, whichever AI you are. Update it in the same push as your work, so the next one can go on at once.

## Handover to Opus (2026-12-27, about 14:45 ET)

Nothing was published to `stable` in this round. The GitHub tests below were left running.

**Running tests, and what they decide** (states at the time of writing)
- Story run 52160225940 (build 5edeefae, image run 52156869275): the four install stories. All four pass = the file is published as a release and is the laptop file. So far: A laptop with Windows: STUMF OS alone: in_progress; Beside Windows: success; Install, update, break, go back, remove: in_progress; From the stick, instead of everything: success
- "Other kinds of PC" run 52160225942, same build. So far: 12 GB, 4 processors, 3440x1440: success; 8 GB, 4 processors, 2560x1440: success; 2 GB, 2 processors, 1024x768: success; 1.5 GB, 1 processor, 1280x800: success; Before UEFI, 2 GB, 2 processors, 1366x768: success; Keep the pictures and logs: success
- Story run 52155145542 (build 2fd07c0) is superseded: it lacks the guard repair.
- Image run 52156869275 failed once on "and is right now" (test PC's clock 40 to 50 s from the servers' dates) and passed when the failed job was run again.

**What is on which branch**
- STUMF-OS `main`: 5edeefa (the guard repair) and this note.
- STUMF-OS `untested-stumf-colours`: STUMF's colors for the system's own programs (GTK, Qt through `qt6ct`). Unit tests pass; never built or looked at.
- V3 `MAIN-BRANCH`: cb563f07 (one test line, four old notes marked out of date, handoff). V3 `stable`: 51a2896, unchanged by me.

**What is left**
1. Laptop file: when 52160225940 passes, check the exact published file holds `LiveOS/released.json`, then give the owner the link, the full SHA256 and the steps of `docs/LAPTOP.md`. Also check, not done yet: V3's `release/pair.json` still names v0.1.0-23b8c562, which is older than the laptop install. A laptop follows the pair its STUMF names, so make sure it isn't moved back.
2. PC Doctor: MAX and Normal passed on the built stick. Nothing else known.
3. Directory: the V3 test set passes for everything that runs without Qt. The screen tests and `python3 -m native --check` need PySide6, which needs the owner's yes before it is installed on a cloud computer. Then `tools/release.py check` and `publish`; the Directory page is not on `stable` yet.
4. Look, labels, old info: build and look at the colors branch (screenshot "editor" in the stick test); no screen-by-screen label pass yet; only the four old notes were handled, nothing else swept.

**What Opus should review**
- 5edeefa: `stumfos/onto.py` `by_stumf` (guards the erase), `tests/test_setup.py`, `lab/laptop/l_ask.sh`. Least sure: the cause (`sudo` moving into its own session) is inferred; the running laptop story tests it. The guard still can't see a program that has systemd start a unit under another name.
- `untested-stumf-colours`: the whole commit. Least sure: the GTK 4 stylesheet's import path, whether `qt6ct` reads `/etc/xdg` and takes 22 color roles, and the new check in `lab/t_live.sh` (if it is wrong, it stops publishing).
- V3: `tests/test_v3_desktop_nav.py`, the lines taken out of `handoff.md`, the notices on the four old files under `docs/`.

## Two rules that decide everything else
1. **One STUMF, one desktop, one brain.** STUMF OS is the PC under STUMF. The desktop is STUMF V3's own native app started with `--desktop`; the brain is his own server. Never build a second shell, assistant, memory or orchestrator here.
2. **The owner's PC is the last step.** Everything is proven in a virtual machine, then from a USB stick, before anything touches the PC he uses. Nothing in this repository may change a real PC by itself, erase or resize an existing system, or overwrite his data.

## What goes where
| | |
|---|---|
| `image/` | what the system is made of: `packages.txt`, `overlay/` (files put on top of Fedora), `build.sh` (Fedora container -> tree), `pack.sh` (tree -> USB stick files, also what the installer uses) |
| `stumfos/` | STUMF OS's own code, standard library only: startup menu and versions (`boot.py`), updates (`osupdate.py`, `v3.py`, `contract.py`, `manager.py`), undo points, admin helper (`daemon.py`, `policy.py`), checks, live stick, rescue |
| `installer/` | puts it beside an existing Fedora on btrfs, and takes it off again |
| `windows/` | STUMF Power, the lent power for PCs with Windows (`docs/WINDOWS_POWER.md`) |
| `lab/` | the test machine: starts sticks and disks in QEMU with UEFI, runs a script inside, takes pictures |
| `tests/` | quick tests with no virtual machine: `python3 -m unittest discover -s tests` |

This repository stays public for now (his answer, 2026-12-27 20:08 ET): no keys, nothing personal, no STUMF V3 code. The full spec, its checklist and the compatibility map are in the private V3 repository under `docs/os/`.

## How it works, in short
* Fedora 44's packages, their signatures checked. Everything lives in one folder, `stumfos/`, at the top of the existing btrfs file system: `sys/<version>` (one read-only system each), `var`, `boot/`, `state.json`. No partition is made or changed.
* The PC's own startup menu gets one extra line. A new version is on trial for two starts; if it isn't healthy, the menu goes back to the good one by itself.
* `/home` is the PC's own, so STUMF, his memory and Tailscale's name are the same in both systems. Only one system runs at a time, so there's never a second STUMF.
* STUMF works without asking except for money and passwords. Admin work goes through `stumf-osd`: everyday jobs are free, anything else runs in a box that can't reach a drive, a password or the startup menu, and the rest asks for the PC password.

## Where it stands

- **2026-12-30, any device (`docs/DEVICES.md` is the design as built), branch `devices`, everything together.**
  - What it is: the first words by hardware, admin or guest, lent power with one link word, the same in Windows, an AI of its own on every PC. STUMF V3's half is its branch `devices` (page Devices, `core/guests.py`, `core/devices.py`).
  - Measured on GitHub: the five smaller AIs (`stumfos/brain_marks.py`; 27B and 35B are estimates, they don't fit a free computer). Linking over the internet with only the word, between two computers. On a real Windows: 97% with nobody there,
    30% with somebody, pause, update, start again, remove. A review found nine faults, all repaired (the commit "After the review").
  - ORDER OF RELEASE: 1. `devices` into `main`, image and all stories pass. 2. "Lent power" by hand with `pipe-1.0.0`, "Windows power" by hand with `power-1.0.0`. 3. In V3 `core/guests.py` PIPE = address, size and SHA-256 of `stumf-pipe`, then
    `tools/release.py pair`, check, publish. 4. `tools/stick.ps1`, `KEEP` and the guides name the new file for new installs after `final.yml`.
  - Not proven anywhere: a real guest PC, a real graphics card under the 30%, sleep, battery, Windows 10.
- **STUMF Power for Windows; "Windows power" (`.github/workflows/windows.yml`) tries it on a real Windows.**
  - `windows/power` (the helper: `main.py`, `win.py` every call to Windows, `tray.py` the icon, `place.py` its parts, updates and registry), `windows/start` (the small program with its name), `windows/stumfos` (stands in for what only Linux
    has), `tools/power.ps1` (on, again, `-Remove`), `lab/windows_power.py` (the whole way on a real Windows). `windows/build.py` puts it together from `stumfos/` as it is: a new import in `lend_core.py`, `brain.py` or `device.py` has to exist there too, and `tests/test_windows_power.py` says so.
- **The first start, the modes and the guest desktop.**
  - `stumfos/device.py`: the hardware in numbers, its tier and line, and what the PC is for (home, admin, guest) in `/var/lib/stumf-os/device.json` (a stick: `/run/stumf-os/`). The admin helper's job `device` writes it. `stumf-os device`.
  - `stumfos/first.py`, `stumf-first.service`: the first start, once per installation, and once on every PC that already has STUMF OS. The desktop only comes after it in time (`After=`), never depends on it.
  - `stumfos/plain.py` (`plain_pages.py`, `store.py`, `kit.py`, `windows.py`, `power.py`): the desktop of somebody else's PC. `session/desktop` picks it. It answers on the same socket as V3's desktop, so every key works.
  - `home.py`: every device has a name of its own; the laptop that was paired before keeps "STUMF OS laptop". The words "isn't on this laptop" in the door's answer are looked for by V3 (`core/laptopcare.py`): leave them.
  - The lab: `lab/lib.sh` marks the first start as seen, `t_live.sh` looks at it and at the end gives the same PC to somebody else. To see the menu's own entry: `lab/vm.py --start-keys` with `down down ret` and the same script.
  - Pictures of every page: `python3 tests/device_pics.py FOLDER` (needs PySide6).
- **2026-12-28 03:00 ET, `copy`** (a line for STUMF's Terminal, also from the phone): a fresh locked copy of STUMF's records to the owner's private GitHub release, made when his PC's drive had
  locked itself for writing and the nightly copy (which writes a file first) couldn't run. Only reads; refuses a repository that isn't private; checks what arrived. Tried with a drive forced read-only,
  an unreadable file, a refusal, a public repository and no network.
- **2026-12-27 23:40 ET, v0.1.0-326dac1f is the pair 2026-12-28.2** (a laptop's door starts again with his program; the clock finds its zone). Image test 52211957163, all four install stories 52213954033, other kinds of PC 52213954189. New installs stay on v0.1.0-f7d58ebe, whose exact download was tried; the PC and the laptop move up to the pair by themselves.
- **2026-12-27 22:00 ET, v0.1.0-f7d58ebe is the pair 2026-12-28.1 and the file for new installs**, SHA256 b79dc31a88a0cf8a5e5c75b6ca0583052d5d3722080756da73ae4ce1195b1e9d (STUMF-OS-B79D.iso). Image test, all four install stories (run 52205738961, the laptop through the real window) and the other kinds of PC (52205739064) passed; its exact download, from a Ventoy stick over Windows, in `final.yml` run 52210133999. `tools/stick.ps1`, `docs/LAPTOP.md`, `docs/USB.md` and `KEEP` name it. The laptop that has the A0BC file installed moves up by itself.
- **2026-12-27 21:40 ET, his laptop (2d7d0f97) on its first evening** (branch `laptop-by-itself`). Two faults, both made again on a practice laptop with exactly that system.
  - *"STUMF's program isn't on this laptop to show it", on every page about the PC.* `home.on()` starts the door before `code()` has brought his program, and `this_pc()` is read once, at the door's start. The door now starts again when the program arrives, and after each new one (when nobody waits for an answer). His installed laptop gets the same without this version: V3's `core/laptopcare.py`, sent by the Beelink's STUMF through the laptop's helper, starts an old door again.
  - *The clock on world time.* `live-zone` looked once, offline, and said "done". It says "no answer" now and is asked again every minute, on an installed laptop too, until there is one; a zone that was picked stays. `lab/laptop/l_install.sh` sets the zone by hand (the practice network has no internet), which hid it.
  - A laptop built its updates by itself and then waited for a restart by hand. V3's `core/laptopcare.py` does that restart (osd job `next`): charger in, nobody there for 20 minutes, no sound, no open program with work in it, once per version. A start that fails goes back as before. Never on the PC he lives on.
  - NEXT: image and stories on this commit; it needs no hurry, the laptop is repaired by V3 alone.
- **2026-12-27 21:00 ET, THE INSTALL WINDOW STOPPED AFTER THE ACCOUNT (his laptop, file A0BC).** After "Who uses this PC?" the installer says two lines and then asks for ERASE. The window wrote the first line on a label that had gone with its page, so the question behind it was never shown; typing the account once more was taken for the answer, a no. Only the way in a terminal had been tried to its end. Repaired in `setup_ui.py` (a line that can't be shown never hides the next question; a second press is no answer), tried in `tests/test_look.py`, and `lab/laptop/l_install.sh` now installs through the real window. The way around it with A0BC is in `docs/LAPTOP.md`. Next: image and story on this commit, then a new release, `tools/stick.ps1` and `docs/LAPTOP.md` on it, `final.yml`, and the pair.
- **2026-12-27 20:50 ET.** The owner (and STUMF, who runs as him) may read the firewall's rules without a password, so his Security page can say whether they're right; changing one still asks. The old Windows way of finding PCs by name (LLMNR) is off: nothing here uses it. Both are checked on every started stick (`lab/t_live.sh`). When the stick tests and the four stories pass, it becomes the next pair in V3 (`tools/release.py pair`).
- **2026-12-27 17:45 ET, THE LAPTOP FILE: `v0.1.0-2d7d0f97`, SHA256 a0bce242099ccede4a1c3c40b9cb2665879dd38e0810c461960be001033ec7a7.** All four install stories passed (run 52164169652), and the exact download, from a Ventoy stick, was installed over Windows on a laptop with 4 GB and started without the stick (`final.yml` run 52170874441, "Only the file on the stick": 6 and 15 checks). Beside it that run showed a real fault: a STUMF on the stick that can't start made the install stop AFTER the erase. `tools/stick.ps1` gives such a zip another name now, and from cebe08f9 on the installer leaves that STUMF out and goes on (`whole.try_v3`). Next: cebe08f9's stories and its own `final.yml` run, then name it in V3's pair, in `KEEP`, `docs/USB.md` and `tools/stick.ps1`.
- **2026-12-27 16:45 ET, one look for every program of the system, and the laptop file.** Theme `Stumf` for GTK 3 and 4; Qt programs read it through Qt's own gtk3 part (no qt6ct). `session/ready` uses `systemctl --user import-environment`: `dbus-update-activation-environment` was never in the system, so settings (icons too) never reached the programs. STUMF's own windows are unchanged (`image/slim_qt.sh` takes `libqgtk3.so` out of his Qt), Flathub programs start without the setting, Chromium's look is for new profiles only. The installer fits 1366x768, its steps and typed words are the same. `lab/t_live.sh` fails when the editor, pictures or files open white. Films: plain Wayland first, `wlshm` last, because mpv crashed on a test PC without a graphics chip (look at the "mpv" lines of the next start test).
  2d7d0f97 passed all four install stories (run 52164169652) and is `v0.1.0-2d7d0f97`; `final.yml` run 52168626364 installs exactly that download. The one failure of 5edeefae's laptop story was the test itself: it looked for the passcode "2468" in all of /home and /var/log, and four digits turn up by chance; the test uses eight now. A build of a side branch is still tested by the stories but no longer handed out (`story.yml`).
- **2026-12-27 18:25 ET, v0.1.0-cebe08f9 is the pair 2026-12-27.1.** Its four stories (run 52173651002) and other kinds of PC passed; the test of its exact download is `final.yml`. The line for Windows (`tools/stick.ps1`) and `docs/LAPTOP.md` stay on v0.1.0-2d7d0f97 on purpose: the owner has the steps for that file (STUMF-OS-A0BC.iso), and a laptop moves up to the pair by itself.
- **2026-12-27 18:00 ET.** `go` and `again` are out: they were for the first install from the stick on the owner's PC, which is done, and a stopped install clears up after itself now. `fix` (a way in when the login fails) and `now` (STUMF's newest version at once) stay until his PC has run the newest system for a while. The film player starts on a PC without a graphics chip too (image runs 70 and 71: it ran until it was stopped, in all five machines).
- **2026-12-27 17:00 ET, a fresh laptop stays on its version.** The file v0.1.0-2d7d0f97 was opened: its system says commit 2d7d0f97. With the repo's real history the pair's 23b8c562 isn't built on it, and a later one (cebe08f9) is. `tests/test_pair_order.py` keeps it so.
- **2026-12-27 14:50 ET, review of the last parts.** The guards before the erase hold: a drive is offered only when nothing of STUMF's is on any drive of the PC, it's compared with what he saw right before it's opened for writing, and only the typed word starts it. Repaired: a btrfs drive is looked into from its top (`subvolid=5`), a `.stumf` that is a link counts too, drives that count in 4096s aren't offered for "beside", and an install beside Windows that stops takes its own new parts away again (`whole.uncut`, only parts that weren't there before and lie inside the free room), so "beside" is offered at the next try instead of only "erase". PC Doctor: when the admin helper was started again in the middle of a hot moment the processor stayed slow until a restart, also after Normal; the held speed is noted now (`/run/stumf-os/tune-held`), the speed from before comes back (not always 100), and a setting that didn't go back stays written down for the next Normal. A laptop isn't moved back by an older pair: `manager.newer`. Known and left: `by_stumf` can't see a program systemd starts under another name; on the stick STUMF has no keys and no reason to. `final.yml` (by hand, with a release's name) installs the exact download from a Ventoy stick on a laptop with Windows, without the drive that opens the installer in the other tests, and starts it without the stick.
- **2026-12-27 14:20 ET.** Both laptop practice runs stopped at one check, "nobody could start it as STUMF himself" (every other step passed). Likely cause, not yet proven: `sudo` moves itself into its own session, so the service name was no longer on the installing program. `onto.by_stumf` now asks every program above it too, and `lab/laptop/l_ask.sh` starts it the way STUMF would and prints the answer. PC Doctor's MAX and Normal passed on the built stick (image run 52153003893). **For the reviewer: check `stumfos/onto.py` `by_stumf` (the one that guards the erase), its test in `tests/test_setup.py`, `lab/laptop/l_ask.sh`. Least sure: the cause above.**
- **2026-12-27 13:55 ET, order of work until Monday 4:30 AM ET: the laptop install only, with few calls.** The owner's steps are in `docs/LAPTOP.md`. The second practice run is story run 52153036836 on branch beelink-checks (the repaired `whole.py` laid over build 865e4489); the build of main 2fd07c0 is image run 52153003893, and its own story publishes `v0.1.0-2fd07c0x` when all four pass. After 4:30: programs that came with the system get STUMF's look (Qt and GTK have no colours of ours yet), labels, stale info.
- **2026-12-27 13:40 ET, the laptop install, first practice runs (story 65).** Beside Windows: passed (install, both systems start, Windows' parts byte for byte the same). Alone on the laptop: the old way, `mkfs` told a 64 GB card to forget everything first and took over 5 minutes at step 2, so parts are now made without that (`-K`, `nodiscard`; the weekly trim does it later). PC Doctor: drives that differ are remembered one by one, so Normal gives each its own value back. Owner's answers (13:18): nothing on the laptop is kept, and it shows the STUMF of the Beelink.
- **2026-12-27 13:00 ET, PC Doctor's half in STUMF OS.** `stumfos/tune.py` (job `tune` of the admin helper, `stumf-os tune NAME`): presets work, gaming, ai, max, own; what a setting was is written down before it changes; `normal` puts all back; heat is watched at 82 degrees; the preset is on again after a restart. `lab/t_live.sh` sets MAX on the stick and checks that Normal puts everything back. `story.yml` can be started by hand for one build (`run`, `sha`).
- **2026-12-27 13:30 ET, STUMF OS alone on a laptop with Windows (`stumfos/whole.py`), and beside Windows.** "Install STUMF OS" on the stick, on a PC without the owner's STUMF, now offers its own drives: emptied (typed ERASE) or free room beside Windows (typed INSTALL; the owner makes the room in Windows' Disk Management). It refuses the whole PC when a `.stumf` folder, a STUMF OS that wasn't made this way, or a Linux part it can't open is on any drive. `install.json` then has `whole: true`. On such a laptop "Connect to my STUMF" (`home.py`) stays signed in (`~/.local/state/stumf-home`), opens at every start, asks for Wi-Fi first, and brings STUMF's program from the PC at home (`/api/os/code` in V3, kept in `~/.local/share/stumf-home`), so no zip and no GitHub account are needed. Updates: the pair his program names, any time the charger is in and the PC is quiet. Tests: `tests/test_whole.py`, `lab/story.py --laptop` and `--beside` (in `story.yml`).
- **2026-12-26 00:25 ET, `now` tried again after its last change:** 13 of 13 checks on a test PC with exactly the owner's versions (STUMF's part goes in, the reason a version went back is printed, the repaired version is asked for). The test PC has no internet, so the building of the system version by this line itself is not proven there; the same build passed on GitHub and by Update Center's own way. Next system build: `libatomic` is already in `image/packages.txt` (local commit until something else needs a build).
- **2026-12-26 00:45 ET, v0.1.0-23b8c562 is the pair 2026-12-26.1 (see `release/pair.json` of V3).** All checks on GitHub passed; a test PC on f44-20261225-0101 with a damaged STUMF database updated straight to it, stayed on it, and a restart came back into it with the old Fedora as the menu's default. A layer that went back on a PC isn't built again there by itself (`manager.went_back`). `now` builds the waiting version again (it skipped any version after one that went back). For the next build: add `libatomic` to `image/packages.txt` (Playwright 1.65 and later need it; V3 is pinned below that).
- **2026-12-25 21:40 ET, a new version that was taken back, and updates that came when he looked.** The owner's PC built v0.1.0-c0f96882, restarted into it and went back. Why is written on his PC (Update Center, History); not known here yet. Found in the code: the check at a trial (`health.check_start`) also failed a new version for what was already wrong on the version in use (a damaged database of STUMF's, say); now `not_its_fault` compares with the last start of the good one. After a failed trial the PC restarted into the old Fedora; now into the good STUMF OS. Any restart out of STUMF OS comes back into STUMF OS (`osupdate.comes_back`). Reproduced on a test PC with a damaged database of STUMF's (`nx/n4`): c0f96882 restarted itself out of its trial and stood in the old Fedora; this version stays, and a restart comes back into it. A trial that fails never restarts the PC while somebody is logged in (`somebody_works_here`), and a STUMF that is still starting gets 15 minutes instead of 7. `v3.install` waited an hour and a half when STUMF had taken an update back himself; now it says so at once with his reason. `now` (one line, for a version that still has the 6-hour wait) is tested in `lab` style against f44-20261225-0101.
- **2026-12-25 16:00 New York, v0.1.0-c0f96882 is sealed and released as the pair 2026-12-25.2.** All of GitHub's checks passed; on a test PC the update from the installed version to it and a fresh install of its exact file from a Ventoy stick (also after a stopped first try) passed. Not proven on a real Beelink yet. Next, once the PC runs it: take `go`, `again` and `fix` out of main and let `KEEP` name this tag.
- **2026-12-25 11:40 New York, files, sticks and films.** `udisks2` (no USB stick could be opened without it) and `mpv` (no player was there); `etc/xdg/mimeapps.list` sends folders to STUMF's own explorer (`stumf-files.desktop` -> `stumf-os desk files FOLDER`), pictures, films, text and PDF to programs that are in the system; bigger window buttons in the `Stumf` theme. v0.1.0-b2638e58 passed everything and is the fallback for the next pair.
- **2026-12-25 10:45 New York, why the Beelink went back to the password.** Its text login said "failed to create cairo scaled font ... Noto Serif 12, file not found" and "no fonts are available" (labwc ends then). The home folder is shared with the old
  Fedora, and so was `~/.cache/fontconfig`; STUMF OS's font folders say 1970 (the image's files all do), and for such a folder fontconfig takes any list as current. Fedora's list names fonts that aren't here. Same words on a test PC with a list like
  that. Repair: a list of its own (`etc/fonts/fonts.conf` in the overlay, `osupdate.own_fonts()` for every new system and the install). `fix` does the same on an installed f44-20261225-0101. The practice Fedora
  (`lab/oldfedora.sh`) now leaves such a list and a broken `.profile` behind, so every install test would catch both. The same day his phone couldn't reach STUMF: a Fedora nobody named answers to "fedora", also in Tailscale, and here the PC was "stumf", so its address changed. `install.old_name()` carries the
  name over, and V3 puts it back on PCs that have the wrong one. Think of this whenever something in the shared home folder is keyed by a file's time.
- **2026-12-25 10:10 New York.** The owner has installed, so `beelink-checks` is merged and builds the next version. Before it goes out as an update: the stories, an install of the exact sealed file on a test PC with gigabytes of records, the update from
  f44-20261225-0101 to it, and a login after it. Then `tools/release.py pair`, `check`, `publish`. Waiting on his word whether `fix` brought him in.
- **2026-12-25 09:00 New York, branch `beelink-checks`.** The first real install went through overnight, but the password screen comes straight back after the password. Cause not known yet; waiting for the words on his screen (Ctrl+Alt+F3, text login,
  `/usr/lib/stumf-os/session/start`). Found on the way: greetd runs `~/.profile` before the desktop, and one line in it that names a missing file ends the login without a word; switched off here. `session/start` now keeps what the window manager says
  (`journalctl -t stumf-session`), tries a plainer way once when it ends within 15 seconds, and the login screen shows the reason. Second fault: greetd ends the login screen's script, but its labwc stayed behind after
  every login, still holding the displays; `session/greeter` now takes it along. For the installed first version there is `fix` on `main` (both faults, only /etc/greetd and one file in /etc/profile.d; `fix undo`).
- **2026-12-25 02:10 New York, branch `beelink-checks`.** Stopping the stick's install in step 3 is clean (3 s, drive closed, startup menu unchanged), but with 173b065f the next try was refused: "STUMF OS is on this PC already". `onto.find()` took any folder in
  `stumfos/sys` for an installed system. Now only one that reached the startup menu and didn't fail counts (`onto.finished`), and the installer clears the rest as it always did when started from Fedora. For sticks with 173b065f there is `again` on `main`.
- **2026-12-25 01:35 New York, branch `beelink-checks`.** The first install on the real PC sat on "3/5" for a long time: `Keep.away()` went through all of STUMF's records, backups too, on one core and without a word. Test PCs hold little data, so it never
  showed. Now places that are plainly STUMF's own aren't looked up on the drive one by one (records full of paths: 1.3 to 23 MB/s), the backups are left out of that step, it says a percentage, and a copy that was cut off is never taken for a whole one
  (`.half`). 750 made-up home folders give the same lists as before. 433 MB of such records take 22 s. **Before the next release, install on a test PC with gigabytes of records.**
- **2026-12-24 22:50 New York, branch `beelink-checks`.** The first start on the real PC worked (UEFI, Secure Boot off, through Ventoy, graphics, Wi-Fi, cable, Bluetooth). It showed: no sound and no microphone, a heat test that failed
  (`ConnectionResetError`: Python 3.14 starts helpers in a new way, now `fork`), and two false alarms (a skipped systemd unit whose name matched, the maker's ACPI tables). "Check this PC" now plays two notes on every way out until one is heard
  and keeps that one (`stumfos/pcsound.py`, the same file as in V3), and names only what matters; a new speaker starts at 60%. Tried in a virtual PC with two sound cards. **Not on `main` yet:** a push there replaces the release `next`, the file
  that's on the owner's stick; merge when he has installed.
- **2026-12-25 09:30 New York.** Installed on the real PC, but after the password the password screen came straight back. `fix` at the top of this repository is for that first installed version: the password screen closes completely before the desktop starts, the
  old Fedora's `~/.profile` isn't run at login, and what the desktop says is kept (`journalctl -t stumf-session`). Tried on an installed test PC broken by such a `~/.profile`: two logins, nothing left behind, `fix undo`. Whether that is the cause on the real PC
  isn't known yet. The real repair is on branch `beelink-checks`.
- **2026-12-25 02:10 New York.** `again` at the top of this repository clears away a half-made system after an install from the stick was stopped or failed: the file 173b065f refuses the next try otherwise. It stops when STUMF OS ever reached the startup menu. Tested on that
  exact file: stopped in step 3, refused, cleared, installed to DONE, every other file the same. The real repair is on branch `beelink-checks`. Remove `again` and `go` once he has installed.
- **2026-12-24 22:50 New York.** `go` at the top of this repository is a way out for the one stick that holds 97c40557 (see below): it compares the system on the stick with the tested one and only then puts the mark in place until the restart. Run on that
  exact file in a virtual machine: the installer refused before, and showed its choices after. The sealed file 173b065f was started from a Ventoy stick without a LABTEST drive and installs beside an old Fedora. Remove `go` once he has installed.

- **2026-12-24 22:45 New York. Which file installs.** The owner was given `next` (97c40557) and its installer refused: only a file sealed after the stories carries `LiveOS/released.json`. **Hand out `v0.1.0-<commit>`, never `next` or `try`, when somebody
  wants to install.** The one he gets now: `v0.1.0-7413839c`, STUMF-OS.iso SHA256 173b065f...665214, the same system as `next` (rootfs 858568c6...). Tests missed it because every test drive is labelled LABTEST, which opens the installer: before
  a hand-out, start the exact download from a Ventoy stick in a machine without such a drive and open the installer. `tools/stick.ps1`, `docs/USB.md` and `stick.yml` point to the sealed file; releases named in `KEEP` are never cleaned away.

- **2026-12-24 21:10 New York.** READY FOR THE BEELINK. 7413839 passed five starts, both stories, the other kinds of PC, the stick check on Windows and the full rehearsal; it's `next` (1,704,327,168 bytes, SHA256 97c40557...0db091) and `v0.1.0-7413839c`, paired with V3 as 2026-12-25.1 (`stable` there). Don't push anything under image/, stumfos/, installer/ or lab/ before the owner has his file: that makes a new `next`. The owner does the rest himself; nothing on a real PC is proven except starting from the stick on his laptop.
  Waiting for the next build: `lab/keep.sh` needs time limits (GitHub's package servers hung there for 15 minutes) and must end well when a run's results are there already.

- **2026-12-24 20:15 New York.** The rehearsal beside Fedora passes too, with the way back. 086e011 passed its starts and the replace story, but the beside story failed one check: `status` showed no systems. A real fault in `boot.disk()`: all programs shared one mount, and whoever finished first took it away from the others (old code: 3 of 4 programs at once fail; now none). Every process has its own mounts now, counted, and notes in `state.json` and the menu's settings are changed under a lock (`tests/test_drive.py`). This push's build is the one for the Beelink once both stories pass; then `tools/release.py pair` in V3.

- **2026-12-24 19:25 New York.** The rehearsal is through: old STUMF on the old PC, stick, instead of everything, first start, sudden power cut, second start. STUMF OS starts by itself, the old STUMF becomes the paired version with his own changes merged, all keys and data match, the other systems and unused files go only after that, he signs in and STUMF's desktop is there. 968c10e passed its five starts and the replace story (the beside story was still running). This push only takes away a note that failed at every sign-in and wrong closing words; its build is the one to pair for the Beelink.

- **2026-12-24 18:50 New York.** 7e58926 passed its five starts and both stories; `v0.1.0-7e589263` was paired with V3 (`stable` exists there now). A rehearsal with the REAL old STUMF on the stories' old PC (branch `oldpc` holds that disk in pieces; delete it afterwards) then found what the
  stand-in can't show, all in `keep.py`: the look through his records ran at 1 MB a second (now 40 times faster, same finds, `tests/test_keep.py RealData`), "~//" in a packed file meant the whole drive, his code saying "~/Downloads" kept all of Downloads, git packs were read for places. This build
  has the fixes. Install and first start of the rehearsal are still running. Next: this build's starts and stories, a new pair, then the Beelink.

- **2026-12-24 17:30 New York.** His photo had the line above: "can't allocate kernel". Not a damaged copy. Cause: with a TPM, Fedora's GRUB reads every file it opens into memory whole (kern/verifiers.c), and `search --file /LiveOS/rootfs.img` opened 1.6 GB; when that doesn't fit below 2 GB,
  GRUB takes what it can get and never gives it back, and the kernel (79 MB in one piece, below 2 GB) finds no room. No test PC had a TPM. Now the menu looks for `/LiveOS/parts` (3 KB), and `lab/vm.py --laptop` (TPM, 2 GB below 4 GB) is one of the starts from a Ventoy stick. Ventoy's grub2 mode gets round it on older files.

- **2026-12-24 17:15 New York.** The laptop said "you need to load the kernel first". Tried on a Ventoy stick here: a whole `try-3` starts (normal mode, grub2 mode, 1 GB of memory); a copy cut short goes back to Ventoy's menu; the message comes only when the
  kernel's part of the copy is wrong. The line above it tells which: "bad shim signature" = damaged, Secure Boot on; "kernel DOS magic is invalid" = damaged, Secure Boot off; "Can't read kernel" = the stick can't read that place. Kernel and GRUB are the same bytes as in the file that
  started there in the morning. `tools/stick.ps1` checks and mends the copy from Windows (tested on a real Windows by `stick.yml`; name, size and SHA256 at its top follow the file handed out). Build c5b6fe9 passes its four starts; its stories are next.
2026-12-24, 16:20 New York: `lab/t_home.sh` passes 18 of 18 on a started Ventoy stick (branch ask, message "athome"), and all four starts have DrabScan and the connect window. Both stories pass again with the copy button and a damaged file nobody can mend. New: `home.py` + `home_ui.py` ("Connect to my STUMF" on the stick: Tailscale by QR code, his passcode, the yes on his phone, then a door on
127.0.0.1 hands everything on to his STUMF at home; `stumf-home*.service`), tested here on a real tailnet (headscale + the image's own tailscaled) against a STUMF from before V3. Pages that one lacks say so. `lab/t_home.sh` does the same inside a started stick.
DrabScan (`image/drabscan.sh`) is built in; V3 has it as the tool `drabscan` (core/drabscan.py). The `try` release must not change until the owner has downloaded it.

2026-12-24, 14:50 New York: beside (19 of 19) and replace (6 of 6) passed on main's own build and `v0.1.0-2e47ad93` was published by itself. New since: `safecopy.py` (a locked copy of STUMF from the PC onto the stick, read
back; `stumf-os safe-copy`, window `stumf-os setup copy`) and files the drive can't read (`onto.comes_along`, `keep.put_copy`): named, a whole version looked for past btrfs's own check and in his backups, put in place
only on his button. Tested on a real btrfs with spoiled bytes (`tests/disk_copy.py`, 5 tests) and in the replace story. git dies with "Bus error" on such a spot, which is what the owner's PC showed.

2026-12-24, 14:20 New York: **both ways of installing pass whole** on `ask`: beside Fedora 19 of 19 starts, instead of everything 6 of 6. The same tests run on main's own build now; when they pass there the release appears.
The laptop's black screen ("Switch root target contains no usable init") was a damaged copy on the stick, repeated here to the letter with a file whose end was never written (`laptop.yml` on `ask`). New: the stick looks at
48 pieces of its own copy before anything of it is used and says in plain, big words when it's damaged (`95stumf-os/stick.sh`, tested in CI by `lab/damaged.sh`). `try` no longer changes by itself: builds go to `next`, and
"Use the next file for trying" (`try.yml`) moves it, only when the owner isn't downloading.

2026-12-24, 13:55 New York: **beside Fedora every part of the story works for the first time**: installed, updated, power cut, a system that can't start, a sick one, going back, a lost startup menu repaired from the
stick, and "Fedora is exactly as it was" after taking it off. 15 of 19 starts were clean; the four others: two faults of the tests (they followed STUMF's update source, which comes along now; `back` without a name)
and one real one, taking it off stopped at a folder systemd had made in /var (`common.drop` takes inner ones too). Replace passed twice. Next: both on the build of main, then the release appears.

2026-12-24, 13:30 New York: **the replace story passes, 6 of 6 starts** (branch `ask`, run 51640731400): installed from the stick over a full PC, power cut while the old systems were being removed, went on by itself, every
kept file, key and count compared, nothing else left on the drive. What it had held back over: STUMF's files outside the home folder (a voice in /opt); they come along at the install now (`keep.bring_away`).
Beside: 01 to 10 pass. 11 cut the power too late (the test), 12 found that a system without its first program stops at a bare prompt: `95stumf-os/whole.sh` in the startup files restarts the PC instead. Running again.

2026-12-24, 13:00 New York: **the box for admin jobs works with SELinux on, 17 of 17 checks (`lab/box.sh`).** Until now nothing could start in it on a real STUMF OS, and the tests took that for a refusal.
Two causes: `systemd-run --pipe` sends pipes over the system bus, which SELinux refuses for a service (now `stumfos/unit.py`: named pipes in /run/systemd), and systemd may not mount over
`shadow_t` files (now `box.cil`, two lines, only the hiding is allowed). In the box /run is empty now. A test here has to say what works, not only what fails.
The installer has a window (`stumfos/setup_ui.py`, talks to `onto.py --window`). A system he doesn't tick stays on the startup menu (`space.stand/staying`).
OPEN: the replace story installs and updates STUMF, but the clean-up didn't begin after the first good start (r3): `r_first.sh` now prints why.

2026-12-24, 12:45 New York: beside Fedora 01 to 07 work apart from admin jobs and "try the new system", which failed only in the lab: its scripts ran in SELinux's corner for boot scripts (`initrc_t`), from
which systemd accepts no pipe. The lab now runs as an ordinary service does (`lab/vm.py`, `/usr/bin/env`), and admin jobs use pipes of their own (`daemon.through`). Plain `sudo` with nobody at a
keyboard goes to the helper too. Replace got past reading the resolver's file (`osupdate.opened`). Both stories run again on branch `ask` and after the next build. Comparison numbers: `docs/COMPARE.md`.

2026-12-24, 11:55 New York: the build of 09:30 passed every start and all five sizes of PC. **The install beside Fedora passes, with every key and all data ticked off after the first start** (stories
01 to 06). Story 07 found a real fault: a STUMF update that crashes was waited for up to 90 minutes; now it is taken back within minutes (`v3.well()`, tests/test_v3_update.py). The replace story lists
everything rightly and then stopped at a file that was always empty: fixed (`space.Work.check`). `lab/patch.sh` puts the newest code into a finished build, to try a fix without building again.

2026-12-24, 09:30 New York: the build of 09:10 passed all four starts. The replace story stopped for the same reason as the install one (no Python that opens locked keys), so both run again on the new build.
The real STUMF passed 9 of 9 checks inside this system on an emulated PC with 2 GB (`tools/together/` in his private repository; GitHub gives that repository no more free minutes this month, so it can't run
there). Laptops: closed on the battery it sleeps, on the charger it works on. Measured beside Fedora Workstation, Ubuntu and Mint: `docs/COMPARE.md`.

2026-12-24, 09:10 New York: all four starts from a stick pass. The first full install story with 30 kinds of keys stopped, rightly, because no Python in reach could open locked keys
on a Fedora without python3-cryptography: the system carries it now. The five other sizes of PC all started (down to 1.5 GB); Flathub and recording had too little room there, because only a fifth
of the memory may hold new files on a stick: now 60%. STUMF himself inside this system on 1.5, 2 and 4 GB is tested from his private repository (`together.yml`). A failed story prints the guest's last 60 lines.

2026-12-24, 08:40 New York: **`stumfos/carry.py` proves that every key and all of STUMF's data comes along.** Listed before the install (which stops when something can't be read), ticked off after the
first good start, and nothing is erased before all of it matches (`space.all_there()`). The stories check it with `lab/fullstumf.py`. Also new: `inputs.py` (touchpad direction, three-finger tap, the two
shortcuts; `stumf-os input`), the stick's clock beside Windows (`live.clock()`: read, never set) and `live-zone`.

2026-12-24, 07:50 New York, first start on a real PC: the owner's laptop (4 GB, eMMC, Windows 11 inside, Ventoy stick with exFAT) started the try file, locked the PC's own drive and wrote its report.
STUMF's desktop wasn't there because the stick held this repository's zip instead of STUMF.v2's. From the next file on, `live.bring()` finds his zip however it was put there, `/run/stumf-os/live-v3.json`
holds the reason, and the plain desktop shows it with a Load STUMF button. The install story got through the power cut and the whole install for the first time; its second run was wrongly let through for the account "nobody".

2026-12-24, 08:25 New York: **the file for trying is out**: release `try` (<https://github.com/sodaro-coder/STUMF-OS/releases/tag/try>), replaced by every
build that starts well. The owner's order: laptop first, everything else as updates. Running or next:
* both stories on the corrected build (install and replace); then `story.yml` publishes a `v...` release, then V3's `tools/release.py pair|check|publish`.
* `sizes.yml` (five kinds of PC, one from before UEFI) and `compare.yml` (Fedora, Ubuntu, Mint) after the next good build. Then `docs/COMPARE.md`.
* The typed login works (seen in the test machine); the lab lost a line it read too early, fixed in `lab/vm.py`.
* Firmware for AMD, NVIDIA, Broadcom and new Intel radios is in since build 8f98498: before that such a laptop needs "simple graphics".
* A question to Fedora's packages, or a job only GitHub's computers can do: push a script to branch `ask` (its workflow runs `ask.sh`).

2026-12-24, 07:00 New York: **a build starts from an ordinary and from a Ventoy stick, Secure Boot off and on** (image run 12, all four). Every such build
is handed out as the prerelease `try`: for looking only. The stick installs only when it carries `LiveOS/released.json`, put on after both stories
passed (`image/seal.sh ... released`, story.yml publish). `compare.yml` (by hand) measures STUMF OS beside Fedora, Ubuntu and Mint.
OPEN: in the story the password typed on the login screen didn't arrive (`05-first-start`).

2026-12-24, 06:55 New York: STUMF can read the screen when asked (accessibility on for Chromium, `stumf-os eyes`, Super+W stops it); his answers get
the processor first (`CPUWeight=300`); the login and lock screens show STUMF's sphere (one still picture, `/usr/share/stumf-os/login`).
* The story's first full run (`lab/story-4`): 8 of 16 starts went as they should. Causes found: files in the image belonged to the builder's account
  (sudo and the clock refused them); SELinux keeps rsync away from /etc/shadow, so updates couldn't carry settings over (`common.put()` now); the
  power was cut too late in one test. The Ventoy report and the Secure Boot key steps are fixed too. Being tested again.
2026-12-24, 04:55 New York: **making room and installing from the stick** are written; `tests/disk_space.py` proves the removing part on a real small btrfs
drive (right things kept, the power gone at every phase, a damaged file, no room, a bent list). NOT PROVEN YET on a whole PC: `lab/story.py --replace`.
* `stumfos/keep.py` finds what STUMF uses (his records name a place: kept; only a name: kept as unsure). `stumfos/space.py` looks, writes the owner's choice
  down, checks and copies everything STUMF needs, removes, compares again. No partition moves: old Fedoras are folders of the same file system, another
  system's partition is joined. It needs the owner's password typed on the PC (`sudo stumf-os space confirm`), three good starts and 24 hours on a real PC.
* `stumfos/onto.py` (`stumf-os install-pc`, app "Install STUMF OS" on the stick): beside Fedora, or instead of everything. Offered only on a PC whose Fedora
  holds the owner's STUMF, never on another one. Erasing begins after STUMF OS's first good start with the released STUMF answering (`onto.first`).
* `STUMF-OS.iso` for a Ventoy stick (`lab/ventoy.sh`). Ventoy only finds the startup file when `EFI/BOOT/grub.cfg` names it plainly: `initrd /boot/...`.
  Reports go to the stick's data part through `live.stick_files()`. Ventoy sticks are never offered for installing or wiping (`live.is_stick`).
2026-12-24, 03:10 New York: **the image starts** in the test machine from a stick, ordinary and with Secure Boot on: login, network, firewall, admin
helper, browser, windows, the PC's own drive locked (13 of 14 checks; the 14th asked the sound service too early). STUMF's own desktop isn't in
that picture: V3 is private, so public tests show the plain fallback desktop. Pictures and logs of every run: branch `lab`.
* `lab/story.py` + `lab/story/*.sh`: 16 starts of one disk laid out like the owner's Fedora (`lab/oldfedora.sh`): install, power cuts, updates, broken
  systems, going back, remove. Workflow "Install beside Fedora", after every good image. NOT PASSED YET: that is the next job.
  First run (2026-12-24): the power cut and "Fedora is unharmed" passed; the installer stopped itself because the old Fedora's kernel refuses labels of
  programs it never had. Now those files are listed and labelled on the new system's first start by its own rules (`stumfos/labels.py`).
* The stick checks the PC's hardware two minutes after it starts and saves `STUMF-OS-REPORT.txt` on itself (`stumfos/hardware.py`; the app "Check this PC"
  adds sound, microphone and screen). It can also put a lost startup menu back (`stumf-os repair-pc`, in its repair menu). Both NOT PROVEN YET on a real PC.
* `checks.yml`: unit tests, scripts, scanner and a key search on every push and daily. `image.yml` also runs every Sunday with Fedora's newest packages.
* Docs: `docs/ARCHITECTURE.md` (and why not bootc), `docs/SECURITY.md`, `docs/RECOVERY.md`.
* A stick with STUMF himself on it: copy the zip of GitHub's Download button for V3 beside the system's files (`live.unpack`). Never publish that zip.
* A build that passes the story is published as a GitHub release (`story.yml`, job publish). V3's `tools/release.py pair` names that build in
  `release/pair.json`, `check` tests both, `publish` moves V3's `stable` branch. The PC installs only that: `deploy/stumf_os.py` in V3.
* `parts.yml` (by hand) puts the image on branch `img` in pieces, to run the real V3 on it where only git is reachable. Delete that branch afterwards.
