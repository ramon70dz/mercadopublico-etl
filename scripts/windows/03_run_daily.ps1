# scripts/windows/03_run_daily.ps1

[CmdletBinding()]
param(
    [string]$RepoRoot = "",
    [string]$Fecha = "",
    [switch]$PreValidate = $true,
    [switch]$SkipVenv,
    [switch]$DryRun,
    [string]$LogOut = ""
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
    throw "No se pudo resolver RepoRoot."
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

$root = Resolve-RepoRoot $RepoRoot
Set-Location -LiteralPath $root
Write-Info "RepoRoot: $root"

Try-ActivateVenv $root
$pythonExe = Get-RepoPythonExe $root
Write-Info "PythonExe (repo): $pythonExe"

Ensure-PythonPathSrc $root

if (-not $Fecha) {
    $Fecha = (Get-Date).ToString("yyyy-MM-dd")
    Write-Info "Fecha no especificada. Usando fecha actual: $Fecha"
}

$logsDir = Join-Path $root "logs"
if (-not (Test-Path -LiteralPath $logsDir)) {
    New-Item -ItemType Directory -Path $logsDir | Out-Null
    Write-Ok "Creado logs/"
}

if (-not $LogOut) {
    $ts = Get-Date -Format "yyyyMMdd_HHmmss"
    $LogOut = Join-Path $logsDir ("run_daily_" + $Fecha + "_" + $ts + ".log")
}

if ($PreValidate) {
    $validateScript = Join-Path $root "scripts\windows\02_validate.ps1"
    if (-not (Test-Path -LiteralPath $validateScript)) {
        throw "02_validate.ps1 no encontrado."
    }
    Write-Info "Ejecutando validacion previa (02_validate.ps1)..."
    powershell -ExecutionPolicy Bypass -File $validateScript
    if ($LASTEXITCODE -ne 0) {
        throw "Validacion previa fallo."
    }
    Write-Ok "Validacion previa OK."
} else {
    Write-Warn "PreValidate desactivado."
}

$cmd = @(
    $pythonExe,
    "-m", "mercadopublico_etl.cli",
    "run",
    "--fecha", $Fecha
)
if ($DryRun) { $cmd += "--dry-run" }

Write-Info ("Ejecutando: " + ($cmd -join " "))
Write-Info ("Log: " + $LogOut)

$exe = $cmd[0]
$exeArgs = $cmd[1..($cmd.Count - 1)]

$oldEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $exe @exeArgs 2>&1 | Tee-Object -FilePath $LogOut
    $exitCode = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $oldEAP
}

if ($exitCode -ne 0) {
    Write-Fail "run daily fallo (exit=$exitCode). Revisa log: $LogOut"
    exit $exitCode
}

Write-Ok "run daily OK. Log: $LogOut"
exit 0
