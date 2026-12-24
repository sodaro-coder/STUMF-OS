# How STUMF OS is built, and why

## The parts
| Layer | What it is |
|---|---|
| STUMF's brain | his own server from the private V3 repository, unchanged: the same code, data and address on both systems |
| STUMF's desktop | his own native app started with `--desktop` (Qt Quick). There is no second shell |
| Window manager | labwc (Wayland, wlroots): small, no desktop of its own. It places windows and draws nothing else |
| STUMF OS's own code | `stumfos/`, Python's standard library only: startup menu, updates, undo, admin helper, checks, rescue, hardware report |
| System | Fedora 44's own signed packages, listed in `image/packages.txt`, each with its reason |

## Which kind of Fedora: what was compared
The PC already has a Fedora on btrfs that has to stay, one drive, no spare partition, and 4 slow processor threads.

| | bootc / Atomic Desktop (ostree) | Image Builder ISO | Fedora packages in btrfs folders (chosen) |
|---|---|---|---|
| Installs beside a Fedora with no new partition | no: its installer wants its own partitions, and its startup entries mix with the old Fedora's `/boot` | no: a normal installer that partitions | yes: one folder at the top of the existing file system |
| Whole-system update, all or nothing | yes | no, ordinary packages | yes: a new folder is built, checked, and tried twice |
| Goes back by itself after a bad start | with extra setup | no | yes, by a counter in the startup menu |
| Adding a program | a rebuild and a restart, or a container | at once | at once, with an undo point |
| Size of an update on this PC | layers pulled again when a base changes | packages | packages, and only changed files take room (copy-on-write) |
| Drivers and Secure Boot | Fedora's | Fedora's | Fedora's own signed kernel and startup files |
| What we have to look after | little | little | about 2,000 lines, which is why every path is tested in a virtual machine |

The choice has a cost: the update and startup code is ours. It would be right to move to bootc once it can install into an existing btrfs
file system next to another Fedora.

## On the drive
`stumfos/` at the top of the existing btrfs file system: `sys/<version>` (one system each, its `/usr` locked while it runs), `var`, `boot/<version>.cfg`,
`state.json`, `home-undo/`. `/home` is the PC's own and shared, so there is one STUMF, one memory and one Tailscale name, and only the
started system runs him. In `/boot/grub2` there are `stumf-os.cfg`, `stumf-os.env` and one marked line in `custom.cfg`; Fedora's files aren't touched.

## Updates: two lines that meet in one place
* **STUMF V3, often:** only code. Look, check the pair, back up, test beside the running one, switch, health check, undo if it isn't healthy. The system isn't rebuilt.
* **The system, controlled:** Fedora's signed packages and this repository's files go into a *new* system folder, which is checked by its own programs and
  started in a container first. It's used from the next start, on trial. Two bad starts and the menu goes back by itself.
* **Together:** one nightly run installs a pair that was tested as a pair (V3's `release/pair.json`). A failure in one part never takes the other down.

## One STUMF
Everything about the PC reaches STUMF through one door on his side (`core/osbridge.py`) and one here (`stumf-osd`). STUMF OS adds no memory, no agents, no
model choice and no scheduler for them. If his AI or his server is down, the desktop, files, settings, updates and the emergency stop still work.
