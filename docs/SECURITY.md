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
* The USB stick sets every drive of the PC to read-only in the kernel, has its own empty data, and is not signed in to Tailscale.
* This public repository holds no keys, nothing personal and no STUMF V3 code. V3's updates come from his private repository with his own sign-in.

**What this doesn't do:** the drive isn't encrypted unless the old Fedora's already is. A program the owner installs runs with his account's rights, as on any Fedora.
