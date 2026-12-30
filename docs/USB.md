# Try STUMF OS from a USB stick (made on a Windows laptop)

Nothing on the laptop or the PC is changed by trying it.

## 1. Make the stick
**You have a Ventoy stick already (nothing is erased):**
1. Download [`STUMF-OS.iso`](https://github.com/sodaro-coder/STUMF-OS/releases/download/v0.1.0-1af9a483/STUMF-OS.iso) (1.7 GB, SHA256 `59f33b585b61b0470f0354258b16997751716dd79c4d11d1d588a0bd5d07e62a`). It passed every install test, so it can try STUMF OS and install it. The files called "for trying" on the releases page can't install.
2. Copy it onto the stick, beside the files that are there.
3. To have STUMF himself on it: on his own repository's page press **Code**, **Download ZIP**, and copy that zip onto the stick as it is.
4. Right-click the stick, **Eject**, and wait for Windows to say that it can come out. Pulled out earlier, the end of the file may never have reached the stick.

STUMF OS looks at its own copy when it starts, and says so on the screen when it's damaged. Ventoy can check the whole file too: pick it, then **File checksum**, SHA256. The right one is under the download.

"You need to load the kernel first": the line above it says why. "Can't allocate kernel" was a fault in files before December 24, 5:30 PM on PCs with a security chip and little memory: take a newer file, or pick **Boot in grub2 mode** in Ventoy. "Bad shim signature", "DOS magic is invalid" or "Can't read kernel" mean that the copy on the stick is damaged. On Windows, with the stick plugged in, this line checks the copy and puts a good one there when it has to. It erases nothing (a damaged copy only gets another name):

```
irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/stick.ps1 | iex
```

**An ordinary stick of 8 to 32 GB (everything on it is erased):**
1. Download [`stumf-os-usb.zip`](https://github.com/sodaro-coder/STUMF-OS/releases/download/v0.1.0-1af9a483/stumf-os-usb.zip), right-click it, **Extract All**, **Extract**.
2. Plug the stick in. In **This PC**, check which letter it has and how big it is. Pick the stick, never drive C.
3. Right-click the stick, **Format**. File system **FAT32**, volume label **STUMF-USB**, then **Start**.
4. Open the extracted folder, press **Ctrl+A**, **Ctrl+C**, open the stick, press **Ctrl+V**. It has to show `EFI`, `boot` and `LiveOS` right away, not one folder with those inside.
5. STUMF's own zip goes on it the same way, then **Eject**.

## 2. Before you restart a Windows laptop
Windows may ask for its **BitLocker recovery key** after a start from a stick. Open <https://aka.ms/myrecoverykey> first and check that your laptop's key is there.
Leave Secure Boot and every other firmware setting as it is.

## 3. Start from the stick
* **Windows laptop:** hold **Shift** while you press **Restart**. Pick **Use a device**, then the USB stick. (Or press **Esc** right after switching on, on an ASUS.)
* **Beelink:** press **F7** again and again right after switching it on, then pick the USB stick.

On a Ventoy stick pick **STUMF-OS.iso**, then **Boot in normal mode**.
If a laptop with Secure Boot shows a blue screen the first time ("Verification failed"), that is Ventoy asking once for its own key: **OK**, any key, **Enroll key from disk**, **VTOYEFI**, **ENROLL_THIS_KEY_IN_MOKMANAGER.cer**, **Continue**, **Yes**, **Reboot**. It isn't needed again on that PC.

Pick **Try STUMF OS**. The first start from a stick takes a minute or two. If the screen stays black, start again and pick **simple graphics**.

The other two lines of that menu say at once whose PC it is: **This PC is mine** shows your own STUMF on it, and **This PC is somebody else's** makes it a plain Linux that shares its power.
With **Try STUMF OS** the PC asks, the first time.

## Somebody else's PC
It gets a plain Linux desktop: a browser, files, settings, and apps from Flathub. Nothing of yours is put on it, not even STUMF's zip when that is on the stick. The first time it asks for the link word: your own STUMF shows it under **Devices**, **Add a PC**. Within 5 minutes the PC is linked, and from then on it helps with all of its power while nobody uses it, and with 30% while somebody does.
Leave **Remember on this stick** on, and every other PC you start from the stick as somebody else's links itself with nothing typed, at every start. It's one line in `STUMF-OS-link.txt` on the stick; delete that file to end it.
One small icon says so, behind the arrow (**^**) in the bar at the top. Press it to see how much is shared and with whom, to pause it, or for **Stop and remove**: then it never begins again on that PC until somebody types the word there.
Tell the PC's owner about it: while it helps, the fan can be louder and it uses more electricity.
A stick holds this PC's AI in memory, so it comes anew at each start. Put STUMF OS on the PC (**Apps**, **Install STUMF OS**) to keep it.

## Save a copy of STUMF from a PC that has him
On that PC, started from the stick: **Apps**, **Save a copy of STUMF**. Pick a passphrase and write it down. Everything of STUMF is copied from the PC's own drive onto the stick, locked, and read back; the PC isn't changed.
Files the drive can't read are named. The copy opens on any computer with the free program restic; how is in the folder's READ ME.

## Show your own STUMF from your PC at home
With Wi-Fi on: **Apps**, **Connect to my STUMF**. Point your phone's camera at the code and sign in to Tailscale with your own account. The laptop finds the PC that runs STUMF. Type his passcode, then let the laptop in on your phone.
From then on the desktop, the chat and the voice are your real STUMF, and he can open things on the laptop when you ask him to. The STUMF on the stick is stopped meanwhile.
Your PC at home must be on. Nothing of this is kept: switch the laptop off and it's signed out. The same window signs it out by hand.
If the STUMF at home is older than the desktop on the stick, pages he doesn't have yet say so.

## 4. What to try
1. Connect to Wi-Fi (the sign at the top right).
2. Open **Apps**, **Check this PC**. It plays two notes, listens to your microphone and warms the processor up for a minute.
3. With STUMF on the stick: ask him a few things, by voice too, then open **Check this PC** again. The report then says how fast he answered.
4. The report is on the screen and on the stick as `STUMF-OS-REPORT.txt`.

Take the stick out and restart: the PC is as it was.

## Install it on a laptop that has Windows
Alone or beside Windows: the steps are in [LAPTOP.md](LAPTOP.md).

## The same stick repairs
Pick **Repair a PC** on its menu. It can put STUMF OS back on a lost startup menu or go back to an earlier version, after you type YES.
