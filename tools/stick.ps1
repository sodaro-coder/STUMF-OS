# Checks the STUMF OS file on a Ventoy stick from Windows, and puts a good copy there when it's damaged.
# Nothing is erased: a damaged copy only gets another name, and Windows' own file and everything else stay.
# In Windows PowerShell:  irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/stick.ps1 | iex
& {
  $name = 'STUMF-OS-3.iso'
  $want = '7b2a3b127428c0587f0e640a36d2cd9dd0e07ce1aa86fccb1eed0d947b8d4a88'
  $size = 1704318976
  $url = 'https://github.com/sodaro-coder/STUMF-OS/releases/download/try-3/STUMF-OS.iso'
  function Say($t, $c = 'White') { Write-Host ''; Write-Host $t -ForegroundColor $c }
  function Whole($f) {
    if (-not (Test-Path -LiteralPath $f) -or (Get-Item -LiteralPath $f).Length -ne $size) { return $false }
    try { return (Get-FileHash -LiteralPath $f -Algorithm SHA256 -ErrorAction Stop).Hash -eq $want } catch { return $false }
  }

  $v = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.FileSystemLabel -eq 'Ventoy' })
  if (-not $v.Count) { $v = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Removable' -and (Test-Path "$($_.DriveLetter):\STUMF*.iso") }) }
  if ($v.Count -ne 1) { Say 'Plug in the Ventoy stick (only that one), wait until Windows shows it, then run this again.' Yellow; return }
  $stick = "$($v[0].DriveLetter):\"

  Say "1 of 3: reading the STUMF OS file on the stick ($stick). This takes a few minutes."
  $old = @(Get-ChildItem -LiteralPath $stick -Recurse -File -Filter *.iso -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'STUMF*' })
  foreach ($f in $old) {
    if (Whole $f.FullName) { Say "GOOD. $($f.Name) on the stick is whole. Eject the stick, then start the laptop from it and pick $($f.Name)." Green; return }
  }
  if ($old.Count) { Say "$($old.Count) STUMF OS file(s) on the stick, and none is a whole copy of file 3. A good one goes there now." Yellow } else { Say 'No STUMF OS file is on the stick yet.' }

  Say '2 of 3: getting a good file ready on this PC.'
  $dl = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
  $here = Join-Path $dl $name
  if (-not (Whole $here)) {
    $got = Get-ChildItem -LiteralPath $dl -File -Filter 'STUMF*.iso' | Where-Object { $_.FullName -ne $here -and (Whole $_.FullName) } | Select-Object -First 1
    if ($got) { if (Test-Path -LiteralPath $here) { Remove-Item -LiteralPath $here }; Rename-Item -LiteralPath $got.FullName -NewName $name; Say 'The file you downloaded earlier is good.' Green }
    else {
      foreach ($n in 1, 2) {
        Say 'Downloading it (1.7 GB).'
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
      Rename-Item -LiteralPath $f.FullName -NewName ("{0}.{1:HHmmss}.old" -f $f.Name, (Get-Date))
    }
    if ((Get-Volume -DriveLetter $stick[0]).SizeRemaining -lt $size + 50MB) { Say "The stick is full. Delete the files on $stick that end in .old, then run this again." Yellow; return }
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
