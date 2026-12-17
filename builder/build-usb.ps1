# Copy this project onto a Ventoy data partition. This script does not partition or format any disk.
# Install Ventoy yourself from the link in builder\manifest.json, then point -Target at the USB drive.
# PowerShell 5.1.

param(
  [string]$Target = "",
  [switch]$DownloadRuntime,
  [switch]$DownloadModel,
  [switch]$SkipHash,
  [string]$IsoPath = ""
)

$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $Target) {
  $Target = Join-Path $Repo "staging\usb-root"
}
$Target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Target)
$Manifest = Get-Content (Join-Path $PSScriptRoot "manifest.json") -Raw | ConvertFrom-Json
$Stick = Join-Path $Target "rescue-stick"

Write-Host "Staging to $Stick"
Write-Host "This builder will not partition or format a drive."

function Copy-Tree([string]$Source, [string]$Dest) {
  if (-not (Test-Path $Source)) { return }
  Get-ChildItem -Path $Source -Recurse -File | Where-Object {
    $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne ".pyc" -and $_.Extension -ne ".gguf"
  } | ForEach-Object {
    $rel = $_.FullName.Substring($Source.Length).TrimStart("\")
    $out = Join-Path $Dest $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
    Copy-Item $_.FullName $out -Force
  }
}

New-Item -ItemType Directory -Force -Path $Stick, (Join-Path $Stick "models"), (Join-Path $Stick "logs"), (Join-Path $Stick "runtime"), (Join-Path $Target "ISOs"), (Join-Path $Target "autorun") | Out-Null

foreach ($dir in @("rescue_agent", "ui", "launch", "live", "docs", "builder", "tests", "examples", "models", "runtime")) {
  Copy-Tree (Join-Path $Repo $dir) (Join-Path $Stick $dir)
}
foreach ($file in @("README.md", "SAFETY.md", "LICENSE", "requirements.txt", "requirements-obd.txt", "rescue.json", ".gitignore")) {
  $src = Join-Path $Repo $file
  if (Test-Path $src) { Copy-Item $src (Join-Path $Stick $file) -Force }
}
Copy-Item (Join-Path $Repo "live\autorun\autorun0") (Join-Path $Target "autorun\autorun0") -Force
$oldAutorun = Join-Path $Target "autorun\autorun-rescue"
if (Test-Path $oldAutorun) { Remove-Item $oldAutorun -Force }

if ($IsoPath) {
  if (-not (Test-Path $IsoPath)) { throw "ISO not found: $IsoPath" }
  Copy-Item $IsoPath (Join-Path $Target "ISOs") -Force
}

function Get-File([string]$Url, [string]$Dest) {
  Write-Host "Downloading $Url"
  & curl.exe --ssl-no-revoke -L --fail --retry 3 --output $Dest $Url
  if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
}

function Assert-Hash([string]$Path, [string]$Expected) {
  if ($SkipHash -or -not $Expected) { return }
  $actual = (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLower()
  if ($actual -ne $Expected.ToLower()) {
    Remove-Item $Path -Force
    throw "SHA256 mismatch for $Path"
  }
}

if ($DownloadRuntime) {
  $pyZip = Join-Path $env:TEMP $Manifest.python_embed.file
  Get-File $Manifest.python_embed.url $pyZip
  $pyHash = [string]$Manifest.python_embed.sha256
  if (-not $pyHash) { throw "python_embed.sha256 is missing from the manifest." }
  $pyActual = (Get-FileHash -Algorithm SHA256 -Path $pyZip).Hash.ToLower()
  if ($pyActual -ne $pyHash.ToLower()) {
    Remove-Item $pyZip -Force
    throw "SHA256 mismatch for the embeddable Python zip."
  }
  $pyDest = Join-Path $Stick "runtime\python"
  New-Item -ItemType Directory -Force -Path $pyDest | Out-Null
  Expand-Archive -Path $pyZip -DestinationPath $pyDest -Force
  $pth = Get-ChildItem $pyDest -Filter "python*._pth" | Select-Object -First 1
  $zipName = (Get-ChildItem $pyDest -Filter "python*.zip" | Select-Object -First 1).Name
  @(
    $zipName,
    ".",
    "..\.."
  ) | Set-Content -Path $pth.FullName -Encoding ASCII

  $llamaZip = Join-Path $env:TEMP "llama-win-cpu.zip"
  Get-File $Manifest.llama.windows.url $llamaZip
  Assert-Hash $llamaZip $Manifest.llama.windows.sha256
  $llamaDest = Join-Path $Stick "runtime\llama"
  New-Item -ItemType Directory -Force -Path $llamaDest | Out-Null
  Expand-Archive -Path $llamaZip -DestinationPath $llamaDest -Force
}

if ($DownloadModel) {
  $bytes = [int64]$Manifest.model.bytes
  Write-Host ("The model is {0:N1} GB." -f ($bytes / 1GB))
  $modelOut = Join-Path $Stick ("models\" + $Manifest.model.file)
  $expectedModel = [string]$Manifest.model.sha256
  $ready = $false
  if (Test-Path $modelOut) {
    if ($SkipHash) {
      $ready = $true
      Write-Host "Model already present. Hash check skipped."
    } else {
      $actualModel = (Get-FileHash -Algorithm SHA256 -Path $modelOut).Hash.ToLower()
      if ($actualModel -eq $expectedModel.ToLower()) {
        $ready = $true
        Write-Host "Model hash matches."
      } else {
        Remove-Item $modelOut -Force
        Write-Host "Model hash did not match. Downloading again."
      }
    }
  }
  if (-not $ready) {
    $partial = "$modelOut.partial"
    Get-File $Manifest.model.url $partial
    if (-not $SkipHash) { Assert-Hash $partial $expectedModel }
    Move-Item -Force $partial $modelOut
  }
}

@(
  "AI Diagnostic Rescue Stick",
  "",
  "If Windows still boots:",
  "  Open rescue-stick\launch\windows\RescueStick.bat",
  "",
  "If the PC will not boot:",
  "  Boot this USB from the firmware menu and choose SystemRescue.",
  "  Then read rescue-stick\docs\BOOT.md",
  "",
  "The stick starts in read-only mode.",
  "It does not program vehicles.",
  "Install Ventoy yourself. This project does not format the drive.",
  "Ventoy: $($Manifest.ventoy.page)",
  "SystemRescue $($Manifest.systemrescue.version): $($Manifest.systemrescue.page)"
) | Set-Content -Path (Join-Path $Target "START-HERE.txt") -Encoding ASCII

Write-Host "Done. USB root: $Target"
Write-Host "Install Ventoy from $($Manifest.ventoy.page) before you rely on boot."
