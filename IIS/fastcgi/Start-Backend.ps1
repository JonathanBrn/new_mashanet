[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Database,
    [Parameter(Mandatory)][string]$Files,
    [Parameter(Mandatory)][string]$WindowsDomain,
    [Parameter(Mandatory)][string]$SecretFile
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$python = (Resolve-Path -LiteralPath (Join-Path $root 'venv_backend\Scripts\python.exe')).Path
$databaseItem = Get-Item -LiteralPath $Database
$filesItem = Get-Item -LiteralPath $Files
if ($databaseItem.PSIsContainer -or !$filesItem.PSIsContainer) {
    throw 'Supply an existing DuckDB file and a files directory.'
}

$key = (Get-Content -LiteralPath $SecretFile -Raw).Trim()
if ($key -cnotmatch '\A[0-9a-f]{64}\z') {
    throw 'The gateway key must contain 64 lowercase hexadecimal characters.'
}
$settings = @{
    MASHANET_IIS = '1'
    DB_PATH = $databaseItem.FullName
    FILES_PATH = $filesItem.FullName
    IIS_AUTH_DOMAIN = $WindowsDomain
    IIS_PROXY_SECRET = $key
    DEV_USERNAME = $null
}
$prior = @{}
Push-Location -LiteralPath $root
try {
    foreach ($name in $settings.Keys) {
        $prior[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
    & $python -m uvicorn main:app --app-dir (Join-Path $root 'backend') --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
    if ($LASTEXITCODE -ne 0) { throw "Uvicorn stopped with exit code $LASTEXITCODE." }
} finally {
    foreach ($name in $prior.Keys) {
        [Environment]::SetEnvironmentVariable($name, $prior[$name], 'Process')
    }
    Pop-Location
}
