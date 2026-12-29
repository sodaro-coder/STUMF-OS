# STUMF Power for Windows

A small helper that lets a PC with Windows share the power it isn't using with one person's STUMF, the way Folding@home shares it with science. The PC's owner has to
agree to it first: it's their PC, their electricity and their internet.

## What it does
* **Nobody at the PC for 5 minutes:** it works with all of the processor and the graphics card.
* **Somebody at the PC**, or a film, music, a call or a full screen on: it uses at most 30%. The rest stays free.
* **Nothing at all** while it's paused, on battery, too hot, or when the PC needs its memory.
* What it works on is public text from web pages, answered by an AI that runs on this PC. It doesn't look at your files, your screen or what you type; it only asks Windows how
  long nobody has touched the PC. It saves no question and no answer, and writes only its own folder.
* It needs the internet for that, and once 1 to 35 GB for the AI's file, depending on the PC. It doesn't download that over a connection that Windows calls metered.

## Put it on
In Windows 10 (22H2) or 11, open **PowerShell** the normal way, not as administrator, and paste:

    irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/power.ps1 | iex

It asks for the **link word** from STUMF (Devices, Add a PC). STUMF also shows a longer line with the word already in it. That's all, once for each PC: from then on it starts
with the sign-in and links itself again after every restart. Running the line again brings the newest version or mends it.

## Where the icon is
Beside the clock is an arrow (**^**). Press it: the small green circle with the flash is STUMF Power. Rest the mouse on it to see what it's doing, for example "Sharing 30% with Sam".
There's no window and no message, ever.

In Task Manager, in **Settings > Apps > Startup** and in **Settings > Apps > Installed apps** it's called **STUMF Power** too. Beside it Task Manager shows its two helpers:
"stumf-pipe" (the encrypted connection) and, while it works, "llama-server" (the AI).

## Pause it
Press the icon: **Pause for an hour** or **Pause until the next start**. **Go on** ends a pause early. It lets go of the memory at once.
To keep it from starting at all, switch it off under Settings > Apps > Startup.

## Remove it
Press the icon, **Stop and remove**, then **Yes**. Or Settings > Apps > Installed apps > STUMF Power > Uninstall. Everything goes: the program, the AI, the keys, the start with
Windows. It never puts itself back.

## When it doesn't work
* **"Smart App Control is on":** this Windows only lets well-known programs run. STUMF Power isn't one, so it can't be used on that PC.
* **Windows or the antivirus program stops it:** then leave it off, and tell whoever asked you to put it on.
* **"Waiting for your STUMF" for a long time:** the word was mistyped or has changed. Run the line again and type the new one.
* What it did stands in `%LOCALAPPDATA%\STUMF Power\data\log.txt`: starts, ends and the share, nothing else.

## For whoever builds it
* `windows/power` is the helper, `windows/start` the small program that gives it its name and icon, `windows/stumfos` stands in for the parts of STUMF OS that only Linux has.
  The protocol (`stumfos/lend_core.py`), the choice of the AI (`stumfos/brain.py`) and `pipe/` are the same as on STUMF OS. Python is python.org's embeddable package and the AI's
  program is llama.cpp's own Windows release, both unchanged and pinned by size and SHA-256 in `windows/pins.json`.
* "Windows power" (`.github/workflows/windows.yml`) builds it, puts it on a real Windows, links it, measures both shares, and takes it off again. Started by hand on `main` with
  the version as its name (`power-1.0.0`), it publishes: that version's files for good, and `power.json` under the release `power`, where every PC looks once a day.
* A new version: raise `VERSION` in `windows/power/main.py` and `version` in `windows/start/Cargo.toml`.
* It isn't signed. A PC with Smart App Control on, or with a company's own rules, will not run it, and that's right so.
