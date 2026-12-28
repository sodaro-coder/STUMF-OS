# Checks the STUMF OS file on a Ventoy stick from Windows, and puts a good copy there when it's damaged.
# Nothing is erased: a damaged copy only gets another name, and Windows' own file and everything else stay.
# In Windows PowerShell:  irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/stick.ps1 | iex
& {
  # the file that passed every install test and can install itself (never `next` or `try`: those are only for looking); its size and fingerprint come from beside it
  $url = 'https://github.com/sodaro-coder/STUMF-OS/releases/download/v0.1.0-f7d58ebe/STUMF-OS.iso'
  $want = "$(curl.exe -sL --fail --retry 3 "$url.sha256")".Split(' ')[0].Trim()
  $size = [int64]"0$(((@(curl.exe -sIL --fail --retry 3 $url) -match '^content-length:\s*[1-9]') | Select-Object -Last 1) -replace '\D')"      # 0 when it isn't told
  if ($want.Length -ne 64) { Write-Host 'GitHub does not answer. Check the internet, then run this again.' -ForegroundColor Red; return }
  $name = "STUMF-OS-$($want.Substring(0, 4)).iso"
  function Say($t, $c = 'White') { Write-Host ''; Write-Host $t -ForegroundColor $c }
  function Whole($f) {
    if (-not (Test-Path -LiteralPath $f) -or ($size -and (Get-Item -LiteralPath $f).Length -ne $size)) { return $false }
    try { return (Get-FileHash -LiteralPath $f -Algorithm SHA256 -ErrorAction Stop).Hash -eq $want } catch { return $false }
  }

  $v = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.FileSystemLabel -eq 'Ventoy' })
  if (-not $v.Count) { $v = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Removable' -and (Test-Path "$($_.DriveLetter):\STUMF*.iso") }) }
  if ($v.Count -ne 1) { Say 'Plug in the Ventoy stick (only that one), wait until Windows shows it, then run this again.' Yellow; return }
  $stick = "$($v[0].DriveLetter):\"
  # an older STUMF beside the file would be put on the laptop too, as a second one: it stays on the stick under another name
  foreach ($f in @(Get-ChildItem -LiteralPath $stick -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'STUMF*.zip' })) {
    Rename-Item -LiteralPath $f.FullName -NewName "$($f.Name).old"
    Say "The older STUMF on the stick ($($f.Name)) got another name, so it isn't used." Yellow
  }

  Say "1 of 3: reading the STUMF OS file on the stick ($stick). This takes a few minutes."
  $old = @(Get-ChildItem -LiteralPath $stick -Recurse -File -Filter *.iso -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'STUMF*' })
  foreach ($f in $old) {
    if (Whole $f.FullName) { Say "GOOD. $($f.Name) on the stick is whole. Eject the stick, then start the laptop from it and pick $($f.Name)." Green; return }
  }
  if ($old.Count) { Say "$($old.Count) STUMF OS file(s) on the stick, and none is a whole copy of the newest one. It goes there now." Yellow } else { Say 'No STUMF OS file is on the stick yet.' }

  Say '2 of 3: getting a good file ready on this PC.'
  $dl = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
  $here = Join-Path $dl $name
  if (-not (Whole $here)) {
    $got = Get-ChildItem -LiteralPath $dl -File -Filter 'STUMF*.iso' | Where-Object { $_.FullName -ne $here -and (Whole $_.FullName) } | Select-Object -First 1
    if ($got) { if (Test-Path -LiteralPath $here) { Remove-Item -LiteralPath $here }; Rename-Item -LiteralPath $got.FullName -NewName $name; Say 'The file you downloaded earlier is good.' Green }
    else {
      foreach ($n in 1, 2) {
        Say 'Downloading it (about 1.7 GB).'
        if (Test-Path -LiteralPath $here) { Remove-Item -LiteralPath $here }        # only this script's own unfinished download
        curl.exe -L --fail --retry 5 --retry-delay 3 -o $here $url
        if (Whole $here) { break }
      }
    }
  }
  if (-not (Whole $here)) { Say 'The download keeps arriving damaged or stops early. Check the internet and the free space on this PC, then run this again.' Red; return }

  Say '3 of 3: copying it to the stick and reading it back.'
  foreach ($n in 1, 2, 3) {
    # a damaged copy keeps its place under another name, so the next one lands on another part of the stick
    foreach ($f in @(Get-ChildItem -LiteralPath $stick -Recurse -File -Filter *.iso -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'STUMF*' })) {
      Rename-Item -LiteralPath $f.FullName -NewName ("{0}.{1:HHmmssfff}.old" -f $f.Name, (Get-Date))
    }
    if ((Get-Volume -DriveLetter $stick[0]).SizeRemaining -lt (Get-Item -LiteralPath $here).Length + 50MB) { Say "The stick is full. Delete the files on $stick that end in .old, then run this again." Yellow; return }
    robocopy $dl $stick $name /J /R:1 /W:1 /NJH /NJS /NDL | Out-Host
    $global:LASTEXITCODE = 0                  # robocopy says 1 for "copied"
    Say 'Reading it back from the stick.'
    if (Whole (Join-Path $stick $name)) {
      Say "READY. The copy on the stick is whole. Now eject the stick (right-click it, Eject), start the laptop from it, and pick $name." Green
      return
    }
    Say "Try $n of 3: the stick gave back something other than what was written." Yellow
  }
  Say 'THE STICK IS THE PROBLEM. A good file went onto it three times, in three places, and came back damaged each time. Use another USB stick.' Red
}
