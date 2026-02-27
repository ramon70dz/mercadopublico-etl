# scripts/windows/01_bootstrap.ps1
# Bootstrap Windows para Mercado Público ETL

[CmdletBinding()]
param(
  [string]$RepoRoot = "",
  [string]$Python = "",
  [switch]$RecreateVenv,
  [switch]$Dev = $true,
  [switch]$Prod = $true,
  [switch]$EnsureEnv = $true,
  [switch]$RunValidate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Write-Info($msg) { Write-Host "[INFO]  $msg" }
function Write-Ok($msg)   { Write-Host "[OK]    $msg" }
function Write-Warn($msg) { Write-Host "[WARN]  $msg" }
function Write-Fail($msg) { Write-Host "[FAIL]  $msg" }

function Resolve-RepoRoot($maybeRoot) {
  if ($maybeRoot -and (Test-Path $maybeRoot)) {
    return (Resolve-Path $maybeRoot).Path
  }
  $scriptDir = Split-Path -Parent $PSCommandPath
  $candidate = Resolve-Path (Join-Path $scriptDir "..\..")
  return $candidate.Path
}

function Get-PythonExe($override) {
  if ($override) { return $override }

  $py = Get-Command py -ErrorAction SilentlyContinue
  if ($py) { return "py" }

  $python = Get-Command python -ErrorAction SilentlyContinue
  if ($python) { return "python" }

  throw "Python no encontrado en PATH."
}

function Invoke-Cmd($title, $cmd) {
  Write-Info $title
  & $cmd
  if ($LASTEXITCODE -ne 0) {
    throw "$title (exit=$LASTEXITCODE)"
  }
  Write-Ok $title
}

# ---------------- MAIN ----------------

$root = Resolve-RepoRoot $RepoRoot
Set-Location $root
Write-Info "RepoRoot: $root"

$pythonExe = Get-PythonExe $Python
Invoke-Cmd "Python check" { & $pythonExe --version }

$venvDir = Join-Path $root ".venv"
$activate = Join-Path $venvDir "Scripts\Activate.ps1"

if ($RecreateVenv -and (Test-Path $venvDir)) {
  Write-Warn "Eliminando .venv..."
  Remove-Item -Recurse -Force $venvDir
}

if (-not (Test-Path $activate)) {
  Write-Info "Creando .venv..."
  Invoke-Cmd "python -m venv .venv" { & $pythonExe -m venv $venvDir }
}

Write-Info "Activando venv..."
. $activate
Write-Ok "Venv activo"

Invoke-Cmd "Upgrade pip" { python -m pip install --upgrade pip }

# .env
if ($EnsureEnv) {
  $envFile = Join-Path $root ".env"
  $envExample = Join-Path $root ".env.example"

  if (-not (Test-Path $envFile) -and (Test-Path $envExample)) {
    Copy-Item $envExample $envFile
    Write-Ok ".env creado desde .env.example"
  } else {
    Write-Info ".env ya existe o no hay .env.example"
  }
}

# Dependencias PROD
$reqProd1 = Join-Path $root "requirements.txt"
$reqProd2 = Join-Path $root "requirements\prod.txt"
$pyproject = Join-Path $root "pyproject.toml"

if ($Prod) {
  if (Test-Path $reqProd2) {
    Invoke-Cmd "Instalando prod (requirements\prod.txt)" { python -m pip install -r $reqProd2 }
  }
  elseif (Test-Path $reqProd1) {
    Invoke-Cmd "Instalando prod (requirements.txt)" { python -m pip install -r $reqProd1 }
  }
  elseif (Test-Path $pyproject) {
    Invoke-Cmd "Instalando proyecto editable" { python -m pip install -e . }
  }
  else {
    Write-Warn "No se encontró manifiesto prod."
  }
}

# Dependencias DEV
$reqDev1 = Join-Path $root "requirements-dev.txt"
$reqDev2 = Join-Path $root "requirements\dev.txt"

if ($Dev) {
  if (Test-Path $reqDev2) {
    Invoke-Cmd "Instalando dev (requirements\dev.txt)" { python -m pip install -r $reqDev2 }
  }
  elseif (Test-Path $reqDev1) {
    Invoke-Cmd "Instalando dev (requirements-dev.txt)" { python -m pip install -r $reqDev1 }
  }
  elseif (Test-Path $pyproject) {
    try {
      Invoke-Cmd "Instalando extras dev" { python -m pip install -e ".[dev]" }
    } catch {
      Write-Warn "Extras [dev] no definidos."
    }
  }
}

# Validación final
if ($RunValidate) {
  $validateScript = Join-Path $root "scripts\windows\02_validate.ps1"
  if (Test-Path $validateScript) {
    Invoke-Cmd "Ejecutando validate" { powershell -ExecutionPolicy Bypass -File $validateScript }
  }
}

Write-Ok "Bootstrap OK."
exit 0
