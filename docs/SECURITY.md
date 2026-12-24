# What protects the PC

**The line (the owner's decision):** STUMF does everything on the PC without asking, except money and passwords, and destructive steps need approval.

| | Who may | How it's held |
|---|---|---|
| Everyday admin work: Fedora programs, services, network, time, power | STUMF, without asking | a short list with checked words (`stumfos/policy.py`), written in the history |
| Any other admin command | STUMF, without asking | runs in a box: no drives, passwords, saved logins, startup menu, other systems, Tailscale keys, kernel or service manager |
| Reading the screen, pressing and typing in programs | STUMF, when the owner asks for it | passwords, password managers, bank and payment pages, buying and erasing are refused in his own code (STUMF V3, `core/pcguard.py`); Super + W stops all of it |
| Wiping drives, accounts, passwords, firewall, startup, undo points, switching guards off | only the owner | his PC password, typed by him on the PC |

Also:
* The helper (`stumf-osd`) answers only the owner's account and root (the kernel says who is calling), on a socket on this PC. Nothing listens on the network.
* The system's programs are locked while it runs. They change only through an update that can be undone.
* Fedora's SELinux stays on. The firewall lets in Tailscale only. Fedora's package signatures are always checked, and a package without one stops the update.
* Files a new system has but the old one doesn't know get their SELinux label on its first start by its own rules. Protection isn't switched off for the install.
* Secure Boot works with Fedora's own signed startup files, no keys to add.
* The emergency stop is a command, a key and a button that don't need AI, the internet or STUMF's server (`stumf-os stop-stumf`).
* The locked copy on the stick (`stumfos/safecopy.py`) is made with restic (AES-256, every piece signed, scrypt for the passphrase). The passphrase goes to it through its own environment, never an argument, a file or a log; the
  PC's drive stays read-only while it's made. STUMF can't start it, open it, or see the window that asks for the passphrase.
* The USB stick sets every drive of the PC to read-only in the kernel, has its own empty data, and is not signed in to Tailscale.
* This public repository holds no keys, nothing personal and no STUMF V3 code. V3's updates come from his private repository with his own sign-in.

* The box is checked by what works in it and what doesn't (`lab/box.sh`, 17 checks at every build, SELinux on). SELinux keeps every rule it had and gains two: systemd may lay a cover over the password files and over SELinux's own settings (`image/overlay/usr/share/stumf-os/box.cil`). In the box `/run` is empty, so there is no service, no session and no service manager to talk to. The security look (`stumf-os security`) tries the box on the PC itself.
* Installing and erasing: STUMF can't start the installer from his service, can't read or press its window, and the word ERASE is typed by the owner.

**What this doesn't do:** the drive isn't encrypted unless the old Fedora's already is. A program the owner installs runs with his account's rights, as on any Fedora.

## The way to the owner's STUMF at home (`stumfos/home.py`)
* Only from the stick, only on the owner's own steps: Tailscale's sign-in on its own page, STUMF's passcode, and the yes on a device STUMF already knows.
* The passcode is handed over once and never kept. STUMF's sign-in is in a file only this account can read, in memory. Tailscale's keys are in memory too. All of it is gone when the laptop is off, and STUMF is told to forget the laptop.
* The door on the laptop listens on 127.0.0.1 only, refuses other websites (Origin, Host), never passes the sign-in to the browser, and checks the certificate of the PC at home against its full name.
* STUMF at home can't be updated or repaired through it.
* His helper on the laptop runs without any way to become root, and the laptop's drives stay locked.

## DrabScan
Built from one pinned commit (`image/drabscan.sh`) with its author's own lock file. Its source was read first: no network, no file changed, moved or deleted, nothing started but the file manager. The build stops if network code ever appears in it.
