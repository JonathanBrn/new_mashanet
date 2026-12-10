[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$IisPython,
    [Parameter(Mandatory)][string]$BackendPython,
    [Parameter(Mandatory)][string]$Wheelhouse
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$wheels = (Resolve-Path -LiteralPath $Wheelhouse).Path

function Install-Venv {
    param([string]$Interpreter, [string]$Version, [string]$Venv, [string]$Requirements)
    $python = (Resolve-Path -LiteralPath $Interpreter).Path
    if ((& $python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")') -ne $Version) {
        throw "Expected Python $Version for $Venv."
    }
    if (Test-Path -LiteralPath $Venv) {
        throw "The environment already exists: $Venv. Use a clean deployment directory."
    }
    & $python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create $Venv." }

    $venvPython = Join-Path $Venv 'Scripts\python.exe'
    & $venvPython -m pip --isolated install --no-index --only-binary=:all: --find-links $wheels -r $Requirements
    if ($LASTEXITCODE -ne 0) { throw "Offline installation failed for $Venv." }
    & $venvPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Dependency check failed for $Venv." }
}

if ((Test-Path -LiteralPath (Join-Path $root 'venv_iis')) -or
    (Test-Path -LiteralPath (Join-Path $root 'venv_backend'))) {
    throw 'Use a clean deployment directory for environment installation.'
}
Install-Venv $IisPython '3.11' (Join-Path $root 'venv_iis') (Join-Path $PSScriptRoot 'requirements.txt')
Install-Venv $BackendPython '3.13' (Join-Path $root 'venv_backend') (Join-Path $root 'backend\requirements.txt')
