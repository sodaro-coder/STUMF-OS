"""What STUMF may do as administrator without asking (Aaron, 2026-12-24: "everything except money and passwords", and his own spec:
"require approval for destructive operations").

The line is drawn by what the kernel lets a command touch, not by guessing from its words:

    free      a short list of everyday admin jobs with checked arguments: services, packages, time, name, network, power
    boxed     anything else runs as administrator inside a box: it can change files in /home, /etc, /var, /opt and /usr/local (each has an
              undo point), but it can't see a drive, a password, a browser's saved logins, the startup menu, the other systems on the PC,
              Tailscale's keys, or the rules in this file, and it can't load anything into the kernel or talk to the service manager
    ask       wiping or partitioning a drive, users and passwords, the firewall and other protections, the startup menu, undo points and
              other systems, shutting STUMF's own guards off. These need the owner's PC password, typed by him

The box is what holds: a command with a lying name still can't reach what isn't in it."""
from __future__ import annotations

import os
import re
from typing import Dict, List, Tuple

ASK: Dict[str, str] = {
    **dict.fromkeys(("mkfs", "wipefs", "fdisk", "sfdisk", "cfdisk", "parted", "partprobe", "gdisk", "sgdisk", "cgdisk", "blkdiscard", "shred", "badblocks", "hdparm",
                     "nvme", "mdadm", "lvm", "lvremove", "vgremove", "pvremove", "lvcreate", "lvresize", "resize2fs", "tune2fs", "fsck", "xfs_repair",
                     "swapon", "swapoff", "mkswap", "losetup"), "it changes a drive"),
    **dict.fromkeys(("mount", "umount", "btrfs", "snapper"), "it changes how drives and undo points are used"),
    **dict.fromkeys(("passwd", "chpasswd", "chage", "useradd", "userdel", "usermod", "groupadd", "groupdel", "groupmod", "gpasswd", "newusers", "vipw", "vigr", "visudo",
                     "faillock", "authselect", "pam-auth-update", "cryptsetup"), "it changes accounts or passwords"),
    **dict.fromkeys(("sudo", "su", "pkexec", "doas", "runuser", "setpriv", "machinectl", "systemd-run", "busctl", "gdbus", "dbus-send", "nsenter", "unshare", "chroot", "capsh"),
                    "it hands administrator rights on to another command"),
    **dict.fromkeys(("firewall-cmd", "firewall-offline-cmd", "nft", "iptables", "ip6tables", "iptables-restore", "setenforce", "semanage", "semodule", "setsebool", "auditctl"),
                    "it changes the PC's protections"),
    **dict.fromkeys(("grub2-install", "grub2-mkconfig", "grub2-editenv", "grub2-set-default", "grub2-reboot", "grubby", "efibootmgr", "bootctl", "dracut", "mokutil", "kexec",
                     "kernel-install", "fwupdmgr", "fwupdtool", "flashrom"), "it changes how the PC starts"),
    **dict.fromkeys(("insmod", "modprobe", "rmmod", "sysctl", "bpftool"), "it changes the kernel"),
}
# units STUMF may look at but not stop or switch off: they are what keeps the PC reachable, logged in and guarded
GUARDS = re.compile(r"^(stumf-os[\w@.-]*|stumf-osd[\w.-]*|greetd|firewalld|NetworkManager|tailscaled|dbus[\w-]*|polkit|systemd-[\w@-]+|user@\d*|"
                    r"chronyd|auditd|sshd|getty@?\w*|init|graphical|multi-user|default|sysinit|basic|local-fs|home|var|usr|-|boot[\w-]*)(\.\w+)?$")
SYSTEMCTL_LOOK = {"status", "show", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "list-unit-files", "list-dependencies", "cat", "get-default", "is-system-running"}
SYSTEMCTL_UP = {"start", "restart", "reload", "try-restart", "reload-or-restart", "reset-failed", "enable", "unmask"}
SYSTEMCTL_DOWN = {"stop", "disable", "mask", "kill"}
DNF_OK = {"install", "remove", "erase", "upgrade", "update", "reinstall", "autoremove", "check-update", "search", "info", "list", "makecache", "clean", "repoquery", "provides", "history"}
WORD = re.compile(r"^[A-Za-z0-9][\w.+:@-]*$")


def _words(a: List[str]) -> List[str]:
    return [x for x in a if not x.startswith("-")]


def _flags_ok(a: List[str], ok: set) -> bool:
    return all(x.split("=")[0] in ok for x in a if x.startswith("-"))


def judge(argv: List[str]) -> Tuple[str, str]:
    """-> ("free" | "boxed" | "ask", why). Only the first word names the program; its folder has to be a system one to be free."""
    if not argv or not argv[0] or any("\0" in x for x in argv):
        return "ask", "it's empty"
    prog = os.path.basename(argv[0])
    known = argv[0] == prog or os.path.dirname(argv[0]) in ("/usr/bin", "/usr/sbin", "/bin", "/sbin", "/usr/lib/stumf-os/shims")
    a = argv[1:]
    w = _words(a)
    if prog.startswith("mkfs"):
        return "ask", ASK["mkfs"]
    if prog in ASK:
        return "ask", ASK[prog]
    if prog == "dd" and any(x.startswith("of=/dev/") for x in a):
        return "ask", "it writes straight onto a drive"
    if not known:
        return "boxed", ""
    if prog == "systemctl":
        if a and "--user" in a:
            return "boxed", ""
        if not _flags_ok(a, {"--now", "--no-pager", "--no-block", "--quiet", "-q", "--all", "-a", "--plain", "--no-legend", "--state", "--type", "-t", "-n", "--lines", "-l", "--full", "-p", "--property", "--value"}):
            return "ask", "it uses an unusual option of the service manager"
        do, units = (w[0] if w else "status"), w[1:]
        if do in SYSTEMCTL_LOOK:
            return "free", ""
        if do == "daemon-reload":
            return "free", ""
        if do in ("reboot", "poweroff") and not units:
            return "free", ""
        if do in SYSTEMCTL_UP | SYSTEMCTL_DOWN and units and all(WORD.match(u) or re.match(r"^[\w@.\\:-]+$", u) for u in units):
            if do in SYSTEMCTL_DOWN and any(GUARDS.match(u) for u in units):
                return "ask", "it switches off something that keeps the PC safe or reachable"
            return "free", ""
        return "ask", "it changes the service manager itself"
    if prog in ("dnf", "dnf5", "yum"):
        if w and w[0] in DNF_OK and _flags_ok(a, {"-y", "--assumeyes", "-q", "--quiet", "--refresh", "--best", "--skip-unavailable", "--skip-broken", "--allowerasing", "-n", "--no-best"}) \
                and all(WORD.match(x) for x in w[1:]):
            return "free", ""
        return "ask", "it installs from outside Fedora's own places, or skips a check"
    if prog in ("journalctl", "dmesg", "lsblk", "blkid", "smartctl", "ss", "lsof", "lspci", "lsusb", "dmidecode", "sensors", "powertop", "iotop"):
        if prog == "smartctl" and not _flags_ok(a, {"-H", "-A", "-a", "-i", "-x", "-j", "-l", "--json", "-t", "--scan"}):
            return "ask", ASK["mkfs"]
        if prog == "journalctl" and any(x.startswith(("--rotate", "--flush", "--setup", "--update", "--force")) for x in a):
            return "ask", "it changes the log itself"
        if prog == "dmesg" and any(x in ("-C", "-c", "--clear", "--read-clear", "-n") for x in a):
            return "ask", "it clears the kernel's log"
        return "free", ""
    if prog in ("timedatectl", "hostnamectl", "localectl", "powerprofilesctl", "nmcli", "bluetoothctl", "loginctl", "udisksctl", "tailscale", "cupsenable", "lpadmin", "stumf-os", "stumf-root"):
        if prog == "tailscale" and w and w[0] in ("logout", "down", "switch", "login", "lock", "cert", "ssh", "file", "update"):
            return "ask", "it changes the PC's Tailscale sign-in, which the phone needs"
        if prog == "loginctl" and w and w[0].startswith(("terminate", "kill", "disable-linger")):
            return "ask", "it ends the session"
        if prog == "udisksctl" and w and w[0] in ("power-off", "loop-setup", "lock", "unlock"):
            return "ask", ASK["mkfs"]
        if prog == "stumf-os" and w[:1] == ["space"]:
            return ("free", "") if a[1:2] in (["look"], ["gate"], ["state"]) else ("ask", "it removes systems and files for good")
        if prog == "stumf-os" and w and w[0] not in ("status", "open", "apps", "update", "history", "health", "snapshot", "dnf", "service"):
            return "ask", "it changes STUMF OS itself"
        if prog == "stumf-os" and w[:1] == ["dnf"]:
            return judge(["dnf", *a[a.index("dnf") + 1:]])
        return "free", ""
    return "boxed", ""


HIDDEN = ("/etc/shadow", "/etc/shadow-", "/etc/gshadow", "/etc/gshadow-", "/etc/NetworkManager/system-connections", "/var/lib/tailscale", "/var/lib/bluetooth", "/boot", "/sysroot",
          "/var/lib/systemd/credential.secret")
FIXED = ("/usr", "/etc/passwd", "/etc/group", "/etc/subuid", "/etc/subgid", "/etc/sudoers", "/etc/sudoers.d", "/etc/pam.d", "/etc/security", "/etc/polkit-1", "/etc/selinux", "/etc/systemd",
         "/etc/stumf-os", "/etc/greetd", "/etc/firewalld", "/etc/ssh", "/etc/fstab", "/etc/ld.so.preload", "/etc/ld.so.conf", "/etc/ld.so.conf.d", "/etc/profile", "/etc/profile.d", "/etc/environment",
         "/etc/dracut.conf.d", "/etc/dnf", "/etc/yum.repos.d", "/etc/pki", "/etc/rpm", "/etc/xdg", "/etc/cron.d", "/etc/crontab", "/etc/udev", "/etc/modprobe.d", "/etc/modules-load.d", "/etc/sysctl.d",
         "/etc/tmpfiles.d", "/etc/dbus-1", "/etc/NetworkManager", "/etc/tailscale", "/var/lib/stumf-os", "/var/lib/rpm", "/var/lib/systemd", "/var/spool/cron", "/var/log")
SECRET_HOME = (".ssh", ".gnupg", ".local/share/keyrings", ".pki", ".password-store", ".config/google-chrome/Default/Login Data", ".config/google-chrome/Default/Cookies",
               ".config/chromium/Default/Login Data", ".config/chromium/Default/Cookies", ".mozilla")
CAPS = "CAP_CHOWN CAP_DAC_OVERRIDE CAP_DAC_READ_SEARCH CAP_FOWNER CAP_FSETID CAP_SETGID CAP_SETUID CAP_NET_BIND_SERVICE"


def box(home: str, cwd: str = "/") -> List[str]:
    """systemd-run's words for the box. A path that doesn't exist is skipped ("-" in front), never an error."""
    p = ["PrivateDevices=yes", "PrivateMounts=yes", "ProtectKernelModules=yes", "ProtectKernelTunables=yes", "ProtectKernelLogs=yes", "ProtectControlGroups=yes", "ProtectClock=yes",
         "ProtectHostname=yes", "NoNewPrivileges=yes", "RestrictNamespaces=yes", "RestrictSUIDSGID=yes", "LockPersonality=yes", "RestrictRealtime=yes", "PrivateTmp=no",
         "SystemCallArchitectures=native", "SystemCallFilter=~@mount @module @raw-io @reboot @swap @debug @obsolete bpf", "SystemCallErrorNumber=EPERM", f"CapabilityBoundingSet={CAPS}",
         "MemoryMax=4G", "TasksMax=512", "RuntimeMaxSec=3600", "CPUWeight=50"]
    out = [x for s in p for x in ("-p", s)]
    # /run is where every service, the service manager itself and the owner's session listen. In the box it's empty, except for name look-ups
    out += ["-p", "TemporaryFileSystem=/run:mode=755", "-p", "BindReadOnlyPaths=-/run/systemd/resolve"]
    for f in HIDDEN:
        out += ["-p", f"InaccessiblePaths=-{f}"]
    for f in FIXED:
        out += ["-p", f"ReadOnlyPaths=-{f}"]
    if home:
        for f in SECRET_HOME:
            out += ["-p", f'InaccessiblePaths="-{home}/{f}"']
    return out + ["-p", f"WorkingDirectory=-{cwd}"]
