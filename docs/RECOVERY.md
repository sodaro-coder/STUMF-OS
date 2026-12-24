# When something goes wrong

| What you see | What to do |
|---|---|
| An update was bad | Nothing. After two bad starts the PC starts the version that worked |
| It starts, but you want the old version | Update Center, **Go back**. Or on the startup menu: **STUMF OS: go back or repair**, **last version that worked** |
| STUMF himself is wrong after his update | Update Center, **Take back the last STUMF update**. Or in a terminal: `sudo stumf-os v3 undo` |
| STUMF's desktop doesn't come up | A plain desktop comes instead, with your apps, **Try STUMF's desktop again** and **Take back the last STUMF update** |
| STUMF must stop now | Super + Esc, or **Stop** at the top, or `stumf-os stop-stumf` |
| STUMF mustn't see the screen now | Super + W, or `stumf-os eyes off`. The same key lets him again |
| A file is gone or wrong | Files, **Older versions**. Or `stumf-os find NAME` |
| Nothing works | Startup menu, **STUMF OS: go back or repair**, **Repair**. It needs no STUMF, no internet and no desktop |
| The startup menu itself is gone | Start from the USB stick: it can put it back |
| You want your old Fedora | It's the first line on the startup menu, as before. STUMF runs there with the same memory |
| You want STUMF OS gone | In the old Fedora run the same install command with `--remove`. Your files and STUMF stay |
