# The screen for a copy that can't be trusted. It waits for Enter and restarts.
damaged() {
    echo "STUMF OS" >/dev/tty1; sleep 1      # the screen is only taken over at the first letter on it, and has no size of letters to change before that
    [ -e /lib/stumf-os-big.psfu ] && setfont -C /dev/tty1 /lib/stumf-os-big.psfu 2>/dev/null
    printf '\033[2J\033[H\n\n   \033[1mThis copy of STUMF OS is damaged\033[0m\n
   It can'"'"'t start from this copy. Nothing on this PC was changed.\n
   1. Download STUMF-OS.iso again.
   2. Copy it to the stick, over the old one.
   3. When the copy is done, eject the stick before you pull it out.\n
   Press Enter to restart.\n' >/dev/tty1
    read -r _ </dev/tty1
    sync
    echo b >/proc/sysrq-trigger
    sleep 60
}
