[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^tunnel_[A-Za-z0-9_-]+$')][string]$TunnelId,
    [ValidatePattern('^[A-Za-z0-9_-]+$')][string]$ProfileName = 'search-chamba',
    [switch]$Initialize
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Falta .venv en Search Chamba.' }
if (-not $env:CONTROL_PLANE_API_KEY) { throw 'Falta CONTROL_PLANE_API_KEY en el entorno del proceso.' }
$binary = (Get-Command tunnel-client -CommandType Application -ErrorAction Stop).Source
$originalPath = $env:PATH
Push-Location $root
try {
    $env:PATH = (Split-Path -Parent $python) + [IO.Path]::PathSeparator + $originalPath
    & $python -m scripts.mcp_client check
    if ($LASTEXITCODE) { throw 'MCP local no disponible.' }
    if ($Initialize) {
        & $binary init --sample sample_mcp_stdio_local --profile $ProfileName --tunnel-id $TunnelId --mcp-command 'python -m backend.mcp_server'
        if ($LASTEXITCODE) { throw 'No se pudo inicializar el perfil de tunnel-client.' }
    }
    & $binary doctor --profile $ProfileName --explain
    if ($LASTEXITCODE) { throw 'El diagnostico de tunnel-client fallo.' }
    & $binary run --profile $ProfileName
    if ($LASTEXITCODE) { throw 'Se interrumpio tunnel-client.' }
} finally {
    $env:PATH = $originalPath
    Pop-Location
}
