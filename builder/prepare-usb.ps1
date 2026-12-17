# Turn one USB disk into a bootable rescue stick.
# -List prints USB disks and writes nothing.
# Install erases the named disk. The person must pass -Confirm ERASE-PHYDRIVE-N.
# PowerShell 5.1. The install must run in an elevated window because Ventoy writes the disk.

param(
  [switch]$List,
  [int]$PhyDrive = -1,
  [string]$Confirm = ""
)

$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Manifest = Get-Content (Join-Path $PSScriptRoot "manifest.json") -Raw | ConvertFrom-Json

function Get-UsbRows {
  $rows = @()
  $disks = @(Get-Disk | Where-Object { $_.BusType -eq "USB" -and -not $_.IsSystem -and -not $_.IsBoot })
  foreach ($disk in $disks) {
    $letters = @()
    $parts = @(Get-Partition -DiskNumber $disk.Number -ErrorAction SilentlyContinue)
    foreach ($part in $parts) {
      if ($part.DriveLetter) { $letters += [string]$part.DriveLetter }
    }
    $rows += [pscustomobject]@{
      number = [int]$disk.Number
      model = [string]$disk.FriendlyName
      serial = ([string]$disk.SerialNumber).Trim()
      sizeBytes = [int64]$disk.Size
      letters = $letters
      bus = "USB"
    }
  }
  return $rows
}

if ($List) {
  $rows = @(Get-UsbRows)
  if ($rows.Count -eq 0) {
    Write-Output "[]"
  } else {
    Write-Output ($rows | ConvertTo-Json -Depth 4)
  }
  exit 0
}

if ($PhyDrive -lt 0 -or -not $Confirm) {
  throw "Name the USB with -PhyDrive and -Confirm. Run -List first. This script writes nothing until both are present."
}

$token = "ERASE-PHYDRIVE-$PhyDrive"
if ($Confirm -ne $token) {
  throw "Refusing to erase physical disk $PhyDrive. The person has to type $token."
}

$chosen = @(Get-UsbRows) | Where-Object { $_.number -eq $PhyDrive } | Select-Object -First 1
if (-not $chosen) {
  throw "Physical disk $PhyDrive is not a USB data disk. Internal disks are refused."
}
if ($chosen.sizeBytes -lt 15GB) {
  throw "This USB is smaller than 16 GB. Use a 32 GB stick."
}

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw "Ventoy writes the USB. Open PowerShell as Administrator and run this command again."
}

function Get-PinnedFile([string]$Url, [string]$Dest, [string]$Expected) {
  if (-not $Expected) { throw "No SHA-256 pin for $Dest" }
  $ready = $false
  if (Test-Path $Dest) {
    $have = (Get-FileHash -Algorithm SHA256 -Path $Dest).Hash.ToLower()
    if ($have -eq $Expected.ToLower()) { $ready = $true }
    else { Remove-Item $Dest -Force }
  }
  if (-not $ready) {
    Write-Host "Downloading $Url"
    & curl.exe --ssl-no-revoke -L --fail --retry 3 --output $Dest $Url
    if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
    $have = (Get-FileHash -Algorithm SHA256 -Path $Dest).Hash.ToLower()
    if ($have -ne $Expected.ToLower()) {
      Remove-Item $Dest -Force
      throw "SHA-256 mismatch for $Dest"
    }
  }
}

Write-Host ("Erasing USB disk {0} ({1}, {2:N1} GB) and installing Ventoy." -f $chosen.number, $chosen.model, ($chosen.sizeBytes / 1GB))

$ventoyZip = Join-Path $env:TEMP $Manifest.ventoy.windows.file
Get-PinnedFile $Manifest.ventoy.windows.url $ventoyZip $Manifest.ventoy.windows.sha256
$ventoyDir = Join-Path $env:TEMP "rescue-ventoy-1.1.19"
if (Test-Path $ventoyDir) { Remove-Item $ventoyDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $ventoyDir | Out-Null
Expand-Archive -Path $ventoyZip -DestinationPath $ventoyDir -Force
$exe = Get-ChildItem $ventoyDir -Recurse -Filter "Ventoy2Disk.exe" | Select-Object -First 1
if (-not $exe) { throw "Ventoy2Disk.exe was not in the pinned zip." }
$work = $exe.DirectoryName
Remove-Item (Join-Path $work "cli_done.txt"), (Join-Path $work "cli_percent.txt"), (Join-Path $work "cli_log.txt") -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $exe.FullName -WorkingDirectory $work -ArgumentList @("VTOYCLI", "/I", "/PhyDrive:$PhyDrive", "/GPT", "/FS:NTFS") -Wait -PassThru -NoNewWindow
$donePath = Join-Path $work "cli_done.txt"
if (-not (Test-Path $donePath)) {
  throw "Ventoy did not finish. Exit $($proc.ExitCode). See $(Join-Path $work 'cli_log.txt')"
}
$done = (Get-Content $donePath -Raw).Trim()
if ($done -ne "0") {
  throw "Ventoy failed with status $done. See $(Join-Path $work 'cli_log.txt')"
}

$letter = $null
for ($try = 0; $try -lt 20; $try++) {
  Start-Sleep -Seconds 1
  $parts = @(Get-Partition -DiskNumber $PhyDrive -ErrorAction SilentlyContinue | Where-Object { $_.DriveLetter })
  $best = $null
  foreach ($part in $parts) {
    $vol = Get-Volume -DriveLetter $part.DriveLetter
    if (-not $best -or $vol.Size -gt $best.Size) { $best = $vol }
  }
  if ($best -and $best.DriveLetter) {
    $letter = "$($best.DriveLetter):"
    break
  }
}
if (-not $letter) { throw "Ventoy finished, and the data partition has no drive letter yet." }

$iso = Join-Path $env:TEMP $Manifest.systemrescue.file
Get-PinnedFile $Manifest.systemrescue.url $iso $Manifest.systemrescue.sha256

& (Join-Path $PSScriptRoot "build-usb.ps1") -Target "$letter\" -IsoPath $iso -DownloadRuntime -DownloadModel

$checks = @(
  (Join-Path $letter "ISOs\$($Manifest.systemrescue.file)"),
  (Join-Path $letter "rescue-stick\launch\windows\RescueStick.bat"),
  (Join-Path $letter "rescue-stick\runtime\python\python.exe"),
  (Join-Path $letter "rescue-stick\models\$($Manifest.model.file)"),
  (Join-Path $letter "autorun\autorun0")
)
foreach ($path in $checks) {
  if (-not (Test-Path $path)) { throw "Missing after install: $path" }
}
$llama = Get-ChildItem (Join-Path $letter "rescue-stick\runtime") -Recurse -Filter "llama-server.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $llama) { throw "llama-server.exe was not found under rescue-stick\runtime." }

Write-Host "READY $letter"
Write-Host "Portable test: $letter\rescue-stick\launch\windows\RescueStick.bat"
Write-Host "Boot test: firmware menu, then SystemRescue."
