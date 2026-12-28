. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120
timedatectl set-timezone America/New_York
nmcli connection add type wifi con-name HomeWifi ssid HomeWifi connection.permissions user:stumf wifi-sec.key-mgmt wpa-psk wifi-sec.psk "wifi word" 2>&1 | tee -a $L
lsblk -o NAME,SIZE,FSTYPE,LABEL,RO | tee -a $L
# through the window, page by page, the way the owner does it: only the way in a terminal was tried before, and the window stopped after the account
cat >/run/hand.py <<'P'
import sys, time
sys.path.insert(0, "/usr/lib/stumf-os")
from stumfos import setup_ui as S
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton
app = QApplication([])
w = S.Setup(["/usr/bin/stumf-os", "install-pc", "--window"])
w.show()
here = lambda: w.pages.currentWidget()
title = lambda: here().findChildren(QLabel)[0].text()
press = lambda t: [b for b in here().findChildren(QPushButton) if b.text() == t and b.isEnabled()][0]
seen, t0, line = "", time.time(), ""
def page(want, s=600):
    global seen, line
    end = time.time() + s
    while title() != want and time.time() < end and not w.ended:
        app.processEvents(); app.sendPostedEvents(None, 52); time.sleep(.02)
        if title() != seen: seen = title(); print("page:", seen, flush=True)
        if w.said and w.said[-1] != line: line = w.said[-1]; print(line, flush=True)
    if title() != want: print("STOPPED at", title(), "|", *[x.text() for x in here().findChildren(QLabel)][1:4], *w.said[-3:]); sys.exit(1)
page("Where should STUMF OS go?")
b = press("Choose this"); b.click(); b.click()                  # pressed twice, as people do
page("Who uses this PC?", 60)
for f, x in zip(here().findChildren(QLineEdit), ("Aj Test", "good word", "good word")): f.setText(x)
press("Go on").click(); page("Last look", 60)
b = [b for b in here().findChildren(QPushButton) if b.text() == "Erase and install"][0]
here().findChildren(QLineEdit)[0].setText("erase"); assert not b.isEnabled(), "small letters are taken for a yes"
here().findChildren(QLineEdit)[0].setText("ERASE"); b.click()
page("STUMF OS is on this PC", 2700)
print("DONE.", here().findChildren(QLabel)[1].text(), flush=True)
P
s=$SECONDS; QT_QPA_PLATFORM=offscreen python3 /run/hand.py 2>&1 | grep -v propagateSizeHints | tee /run/o | tee -a $L; say "it took $((SECONDS - s)) seconds"
t "it goes on after the power cut, and finishes" 'grep -q "^DONE" /run/o'
t "the password is nowhere" '! grep -q "good word" /run/o && ! journalctl -b | grep -q "good word"'
lsblk -o NAME,SIZE,FSTYPE,LABEL /dev/mmcblk0 | tee -a $L; efibootmgr -v 2>&1 | tee -a $L
t "three parts, and nothing of Windows is left" '[ $(lsblk -nro TYPE /dev/mmcblk0 | grep -c part) = 3 ] && ! lsblk -nro FSTYPE /dev/mmcblk0 | grep -q ntfs'
t "the PC's own start list names STUMF OS and no Windows" 'efibootmgr | grep -q "STUMF OS" && ! efibootmgr | grep -qi windows'
t "the stick itself is whole" 'cd /run/initramfs/live && sha256sum --quiet -c SHA256SUMS'
free -m | tee -a $L
finish
