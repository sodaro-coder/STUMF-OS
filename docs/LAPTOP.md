# STUMF OS as the only system on a laptop that has Windows

**This erases Windows and everything else on the laptop.** Files you want to keep have to be somewhere else first. It takes about 30 minutes.
The way back to Windows is a stick with the Windows installer.

You need the charger, the Wi-Fi password, and the stick. The PC your STUMF lives on stays switched on.

## 1. Put the file on the stick (still in Windows)
1. Download the newest file that passed every test: `STUMF-OS.iso` on the [releases page](https://github.com/sodaro-coder/STUMF-OS/releases).
2. Delete older `STUMF-OS` files from the Ventoy stick, then copy the new one onto it. Everything else on the stick can stay, also a Windows installer.
3. Don't put STUMF's own zip on this stick when the laptop should show the STUMF from your PC at home: without it, the laptop has no second STUMF at all. An older one there is best deleted too.
4. Right-click the stick, **Eject**, and wait until Windows says it can come out.

## 2. Start from the stick
1. Plug in the charger and the stick.
2. Hold **Shift** and press **Restart**. Pick **Use a device**, then the USB stick. (Or on an ASUS: press **Esc** again and again right after switching on.)
3. In Ventoy: **STUMF-OS.iso**, **Boot in normal mode**, then **Try STUMF OS**.
4. Join your Wi-Fi with the sign at the top right. Check the touchpad, the keyboard and the sound now: nothing has been changed yet.

## 3. Install it
1. Open **Apps**, **Install STUMF OS**.
2. Press **Choose this** at **Only STUMF OS**. The size has to be the laptop's own drive.
3. Type your name and a password for this laptop, then **Go on**.
4. Read what goes. Type **ERASE** and press the button. This is the step that can't be undone.
5. Leave the stick in and the charger on for about ten minutes, until it says it's done. Press **Restart now** and take the stick out.

If the power goes out in the middle, start from the stick and do step 3 again.

## 4. The first start
1. Log in with the password you chose. The laptop has your Wi-Fi already.
2. Open **Apps**, **Connect to my STUMF**. Point your phone's camera at the code and sign in to Tailscale with your own account.
3. Type STUMF's passcode, then let the laptop in on your phone.

From then on the laptop shows the same STUMF as your PC at home, also after a restart. There is only one STUMF, so nothing is ever sent twice. Your PC at home has to be on.

## Updates
The laptop gets every new STUMF OS by itself while it's on Wi-Fi with the charger in, and starts the new one at the next restart. The one before stays on the startup menu. STUMF himself is always the version your PC at home runs.

## Beside Windows instead
Make at least 26 GB of free room in Windows first (right-click Start, **Disk Management**, right-click C, **Shrink Volume**). Then pick **Beside Windows** in step 3. You choose the system each time the laptop starts.
