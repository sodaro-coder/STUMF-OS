# STUMF Power: this PC shares its spare power with one person's STUMF. Guide: docs/WINDOWS_POWER.md
# In Windows PowerShell, opened the normal way (not as administrator):
#   irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/power.ps1 | iex
# With the link line from STUMF, so nothing has to be typed:
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/sodaro-coder/STUMF-OS/main/tools/power.ps1))) 'STUMF link XXXX-XXXX-XXXX ...'
# Again: it gets the newest version or mends what's broken. With -Remove at the end instead: everything is taken away.
param([string]$Link = '', [switch]$Remove)
& {
  param([string]$Link, [bool]$Remove)
  $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'      # with its bar a download takes many times as long
  $name = 'STUMF Power'
  $dir = Join-Path $env:LOCALAPPDATA $name
  $run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
  $list = if ($env:STUMF_POWER_LIST) { $env:STUMF_POWER_LIST } else { 'https://github.com/sodaro-coder/STUMF-OS/releases/download/power/power.json' }
  function Say($t, $c = 'White') { Write-Host ''; Write-Host $t -ForegroundColor $c }
  function End-It {
    # asks the helper to end, then ends what's left of it: only programs that run from its own folder
    $x = Get-ChildItem -Path "$dir\app-*\$name.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($x) { try { Start-Process -FilePath $x.FullName -ArgumentList 'quit' -Wait } catch { } }
    foreach ($n in 1..20) {
      $p = @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$dir\", [StringComparison]::OrdinalIgnoreCase) })
      if (-not $p.Count) { break }
      if ($n -gt 4) { $p | Stop-Process -Force -ErrorAction SilentlyContinue }
      Start-Sleep -Milliseconds 500
    }
  }

  if ($Remove) {
    End-It
    Set-Location $env:SystemRoot
    Remove-ItemProperty -Path $run -Name $name -ErrorAction SilentlyContinue
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run' -Name $name -ErrorAction SilentlyContinue
    Remove-Item -Path "HKCU:\Software\$name" -Recurse -Force -ErrorAction SilentlyContinue
    foreach ($n in 1..20) {
      if (-not (Test-Path -LiteralPath $dir)) { break }
      Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
      if (Test-Path -LiteralPath $dir) { Start-Sleep -Milliseconds 500 }
    }
    if (Test-Path -LiteralPath $dir) { Say "Something still uses the folder $dir. Restart the PC, then remove $name once more." Yellow; return }
    Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$name" -Recurse -Force -ErrorAction SilentlyContinue
    Say "$name is off this PC, with all of its files. Nothing is shared any more." Green
    return
  }

  # what has to be true before anything is put here
  if (-not [Environment]::Is64BitProcess -or [Environment]::OSVersion.Version.Build -lt 19045) { Say 'This needs Windows 10 22H2 or Windows 11, with 64 bits. Update Windows first, then run this again.' Yellow; return }
  $me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $env:STUMF_POWER_LIST) { Say 'Open PowerShell the normal way, not as administrator, then run this again. It needs no administrator.' Yellow; return }
  try { $sac = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name VerifiedAndReputablePolicyState).VerifiedAndReputablePolicyState } catch { $sac = 0 }
  if ($sac -eq 1) { Say "Smart App Control is on in this Windows. It only lets well-known programs run, and $name isn't one of them, so it can't be put on this PC. Nothing was changed." Yellow; return }

  Say "$name shares this PC's spare processor and graphics power with one person's STUMF: all of it while nobody is at the PC, 30% while somebody is, nothing on battery." Cyan
  Write-Host 'It runs in the background and shows only a small green icon behind the arrow (^) beside the clock, where it can be paused or removed at any time.' -ForegroundColor Cyan

  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  $down = Join-Path $dir 'data\down'
  try {
    Say 'Getting it ready. This takes about a minute.'
    New-Item -ItemType Directory -Force -Path $down | Out-Null
    $text = (Invoke-WebRequest -UseBasicParsing -Uri $list -TimeoutSec 60).Content
    if ($text -is [byte[]]) { $text = [Text.Encoding]::UTF8.GetString($text) }
    $new = $text | ConvertFrom-Json
    foreach ($p in @($new.parts | Where-Object { $_.name -in 'python', 'app' })) {
      if ($p.folder -notmatch '^(app|python)-[0-9A-Za-z.]{1,40}$' -or $p.sha256 -notmatch '^[0-9a-f]{64}$') { throw 'the list of the newest version is not one' }
      $zip = Join-Path $down "$($p.folder).zip"
      foreach ($n in 1, 2, 3) {
        try { Invoke-WebRequest -UseBasicParsing -Uri $p.url -OutFile $zip -TimeoutSec 600 } catch { if ($n -eq 3) { throw }; Start-Sleep 3; continue }
        if ((Get-Item -LiteralPath $zip).Length -eq $p.bytes -and (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -eq $p.sha256) { break }
        if ($n -eq 3) { throw 'the download keeps arriving damaged' }
      }
      $box = Join-Path $down $p.folder
      if (Test-Path -LiteralPath $box) { Remove-Item -LiteralPath $box -Recurse -Force }
      Expand-Archive -LiteralPath $zip -DestinationPath $box -Force
      Remove-Item -LiteralPath $zip
    }
    End-It
    foreach ($p in @($new.parts | Where-Object { $_.name -in 'python', 'app' })) {
      $to = Join-Path $dir $p.folder
      foreach ($n in 1..20) {
        try {
          if (Test-Path -LiteralPath $to) { Remove-Item -LiteralPath $to -Recurse -Force }
          Move-Item -LiteralPath (Join-Path $down $p.folder) -Destination $to; break
        } catch { if ($n -eq 20) { throw }; Start-Sleep -Milliseconds 500 }      # the antivirus program looks at new files for a moment
      }
    }
    [IO.File]::WriteAllText((Join-Path $dir 'power.json'), $text)
  } catch { Say "It didn't work: $($_.Exception.Message) Check the internet, then run this again." Red; return }

  $exe = Join-Path $dir "$(($new.parts | Where-Object { $_.name -eq 'app' }).folder)\$name.exe"
  while ($true) {
    try { $said = "$($Link | & $exe put | Out-String)".Trim(); $code = $LASTEXITCODE } catch { $said = "Windows doesn't let it run on this PC: $($_.Exception.Message)"; $code = 1 }
    if ($code -ne 5) { break }
    if ($said) { Write-Host $said -ForegroundColor Yellow }
    $Link = Read-Host 'Type the link word from STUMF (Devices, Add a PC), or press Enter to stop'
    if (-not $Link.Trim()) { Say 'Stopped. Nothing is shared.' Yellow; & ([scriptblock]::Create((Get-Content -Raw -LiteralPath (Join-Path (Split-Path $exe) 'power.ps1')))) -Remove; return }
  }
  if ($code -eq 0) { Say "READY. $said" Green } else { Say $(if ($said) { $said } else { "It didn't start (code $code). Run this again." }) Red }
} $Link $Remove.IsPresent
