# scripts/windows/02_validate.ps1
# Validacion operativa del repo (Windows)
# - Activa .venv (si existe)
# - Setea PYTHONPATH=src (para no depender de pip install -e)
# - settings validate + fingerprint
# - ruff check . --no-fix
# - pytest -q
# - Falla (exit 1) si cualquier paso falla

[CmdletBinding()]
param(
  [string]$RepoRoot = "",
  [switch]$Ruff = $true,
  [switch]$Pytest = $true,
  [switch]$Settings = $true,
  [switch]$DumpSettings,
  [string]$DumpOut = "",
  [string]$PytestArgs = "",
  [string]$RuffArgs = "",
  [switch]$SkipVenv
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Write-Info($msg) { Write-Host "[INFO]  $msg" }
function Write-Ok($msg)   { Write-Host "[OK]    $msg" }
function Write-Warn($msg) { Write-Host "[WARN]  $msg" }
function Write-Fail($msg) { Write-Host "[FAIL]  $msg" }

function Resolve-RepoRoot($maybeRoot) {
  if ($maybeRoot -and (Test-Path -LiteralPath $maybeRoot)) {
    return (Resolve-Path -LiteralPath $maybeRoot).Path
  }
  $scriptDir = Split-Path -Parent $PSCommandPath
  $candidate = Resolve-Path -LiteralPath (Join-Path $scriptDir "..\..") -ErrorAction SilentlyContinue
  if ($candidate) { return $candidate.Path }
  throw "No se pudo resolver RepoRoot. Usa -RepoRoot explicitamente."
}

function Try-ActivateVenv($root) {
  if ($SkipVenv) {
    Write-Warn "SkipVenv activo. No se activara .venv."
    return
  }
  $venvActivate = Join-Path $root ".venv\Scripts\Activate.ps1"
  if (Test-Path -LiteralPath $venvActivate) {
    if (-not $env:VIRTUAL_ENV) {
      Write-Info "Activando venv..."
      . $venvActivate
      Write-Ok "Venv activado."
    } else {
      Write-Info "Venv ya activo: $env:VIRTUAL_ENV"
    }
  } else {
    Write-Warn ".venv no encontrado. Continuando sin activar."
  }
}

function Get-RepoPythonExe($root) {
  $repoPy = Join-Path $root ".venv\Scripts\python.exe"
  if (Test-Path -LiteralPath $repoPy) { return $repoPy }
  throw "No se encontro .venv\Scripts\python.exe. Ejecuta 01_bootstrap.ps1 o crea el venv."
}

function Ensure-PythonPathSrc($root) {
  $srcPath = Join-Path $root "src"
  if (-not (Test-Path -LiteralPath $srcPath)) {
    throw "No existe carpeta src/. No puedo setear PYTHONPATH."
  }

  if ($env:PYTHONPATH) {
    if ($env:PYTHONPATH -notlike "*$srcPath*") {
      $env:PYTHONPATH = "$srcPath;$($env:PYTHONPATH)"
    }
  } else {
    $env:PYTHONPATH = $srcPath
  }
  Write-Info "PYTHONPATH=$env:PYTHONPATH"
}

function Invoke-Step($name, $scriptBlock) {
  Write-Info $name

  $oldEAP = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try {
    $out = & $scriptBlock 2>&1
    $exitCode = $LASTEXITCODE
  }
  finally {
    $ErrorActionPreference = $oldEAP
  }

  # Imprimir output de forma robusta (a veces viene como array, a veces como string)
  if ($null -ne $out) {
    if ($out -is [System.Array]) {
      $out | ForEach-Object { $_ }
    } else {
      Write-Host $out
    }
  }

  if ($exitCode -ne 0) {
    Write-Fail "$name (exit=$exitCode)"
    return $false
  }

  Write-Ok $name
  return $true
}

# ---------------- MAIN ----------------

$failed = @()

$root = Resolve-RepoRoot $RepoRoot
Set-Location -LiteralPath $root

Write-Info "RepoRoot: $root"
Write-Info ("PowerShell: " + $PSVersionTable.PSVersion)

Try-ActivateVenv $root
$pythonExe = Get-RepoPythonExe $root
Write-Info "PythonExe (repo): $pythonExe"

Ensure-PythonPathSrc $root

Invoke-Step "Python check" { & $pythonExe --version } | Out-Null

$logsDir = Join-Path $root "logs"
if (-not (Test-Path -LiteralPath $logsDir)) {
  New-Item -ItemType Directory -Path $logsDir | Out-Null
  Write-Ok "Creado logs/"
}

# SETTINGS
if ($Settings) {
  if (-not (Invoke-Step "settings validate" { & $pythonExe -m mercadopublico_etl.cli settings validate })) {
    $failed += "settings validate"
  }
  if (-not (Invoke-Step "settings fingerprint" { & $pythonExe -m mercadopublico_etl.cli settings fingerprint })) {
    $failed += "settings fingerprint"
  }
} else {
  Write-Warn "Settings desactivado."
}

# RUFF
if ($Ruff) {
  if (-not (Invoke-Step "ruff --version" { & $pythonExe -m ruff --version })) {
    $failed += "ruff"
  } else {
    $ruffArgsList = @("check", ".", "--no-fix")
    if ($RuffArgs) { $ruffArgsList += ($RuffArgs -split "\s+") }

    if (-not (Invoke-Step ("ruff " + ($ruffArgsList -join " ")) { & $pythonExe -m ruff @ruffArgsList })) {
      $failed += "ruff"
    }
  }
} else {
  Write-Warn "Ruff desactivado."
}

# PYTEST
if ($Pytest) {
  $pytestArgsList = @("-q")
  if ($PytestArgs) { $pytestArgsList += ($PytestArgs -split "\s+") }

  if (-not (Invoke-Step ("pytest " + ($pytestArgsList -join " ")) { & $pythonExe -m pytest @pytestArgsList })) {
    $failed += "pytest"
  }
} else {
  Write-Warn "Pytest desactivado."
}

# RESULTADO
if ($failed.Count -gt 0) {
  Write-Host ""
  Write-Fail ("Validacion fallida: " + ($failed -join ", "))
  exit 1
}

Write-Host ""
Write-Ok "Validacion completa: settings + ruff + pytest OK."
exit 0
