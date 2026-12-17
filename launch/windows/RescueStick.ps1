# Starts the local model, if a GGUF is present, then the rescue agent.
# Nothing is installed on the host. Processes run from this USB tree.
# PowerShell 5.1.

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root
$env:RESCUE_ROOT = $Root
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = $Root

New-Item -ItemType Directory -Force -Path (Join-Path $Root "logs") | Out-Null

function Find-Python {
  $embed = Join-Path $Root "runtime\python\python.exe"
  if (Test-Path $embed) { return @{ Exe = $embed; Prefix = @() } }
  if (Get-Command py -ErrorAction SilentlyContinue) { return @{ Exe = "py"; Prefix = @("-3") } }
  if (Get-Command python -ErrorAction SilentlyContinue) { return @{ Exe = "python"; Prefix = @() } }
  throw "Python was not found. From the project, run: powershell -File builder\build-usb.ps1 -DownloadRuntime"
}

function Find-LlamaExe {
  $runtime = Join-Path $Root "runtime"
  if (-not (Test-Path $runtime)) { return $null }
  $hit = Get-ChildItem -Path $runtime -Recurse -Filter "llama-server.exe" -File -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($hit) { return $hit.FullName }
  return $null
}

function Find-Model {
  $preferred = Join-Path $Root "models\Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
  if (Test-Path $preferred) { return $preferred }
  $any = Get-ChildItem -Path (Join-Path $Root "models") -Filter "*.gguf" -File -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($any) { return $any.FullName }
  return $null
}

$cfgPath = Join-Path $Root "rescue.json"
$context = 4096
$layers = 0
$port = 8765
if (Test-Path $cfgPath) {
  $cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
  if ($cfg.context) { $context = [int]$cfg.context }
  if ($null -ne $cfg.gpu_layers) { $layers = [int]$cfg.gpu_layers }
  if ($cfg.port) { $port = [int]$cfg.port }
}
if ($env:RESCUE_CONTEXT) { $context = [int]$env:RESCUE_CONTEXT }
if ($env:RESCUE_GPU_LAYERS) { $layers = [int]$env:RESCUE_GPU_LAYERS }

$llamaProc = $null
$binary = Find-LlamaExe
$model = Find-Model
if ($binary -and $model) {
  $already = $false
  try {
    $probe = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8080/v1/models" -TimeoutSec 2
    if ($probe.StatusCode -eq 200) { $already = $true }
  } catch { $already = $false }
  if (-not $already) {
    $llamaLog = Join-Path $Root "logs\llama-server.log"
    $llamaErr = Join-Path $Root "logs\llama-server.err.log"
    $llamaProc = Start-Process -FilePath $binary -ArgumentList @("-m", $model, "--host", "127.0.0.1", "--port", "8080", "-c", "$context", "-ngl", "$layers") -PassThru -WindowStyle Minimized -RedirectStandardOutput $llamaLog -RedirectStandardError $llamaErr
    Write-Host "Loading the local model. The first start can take a minute."
  } else {
    Write-Host "A model server is already listening on port 8080."
  }
} else {
  Write-Host "No llama-server binary or GGUF model yet. The read-only checklist still runs."
  Write-Host "See models\README.md and runtime\README.md."
}

$py = Find-Python
Write-Host "Opening http://127.0.0.1:$port/ when the agent is up."
try {
  & $py.Exe @($py.Prefix + @("-s", "-B", "-m", "rescue_agent", "serve"))
} finally {
  if ($llamaProc -and -not $llamaProc.HasExited) {
    Stop-Process -Id $llamaProc.Id -Force -ErrorAction SilentlyContinue
  }
}
