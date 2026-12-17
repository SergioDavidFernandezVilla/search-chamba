param([switch]$Stored)
$ErrorActionPreference = 'Stop'
if (!$Stored) { $Host.UI.RawUI.WindowTitle = 'Search Chamba - ChatGPT' }
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$client = Join-Path $root '.venv\chamba-tunnel\tunnel-client.exe'
if (-not (Test-Path -LiteralPath $client)) {
    $client = (Get-Command tunnel-client -CommandType Application -ErrorAction Stop).Source
}
$state = Join-Path $root '.venv\chamba-tunnel-state.txt'
$health = Join-Path $root '.venv\chamba-tunnel-health.url'
$originalPath = $env:PATH
$previousKey = $env:CONTROL_PLANE_API_KEY
$guard = [Threading.Mutex]::new($false, 'Local\SearchChambaTunnel')
try { $locked = $guard.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
if (!$locked) { $guard.Dispose(); return }
Push-Location $root
try {
    $env:PATH = (Split-Path -Parent $python) + [IO.Path]::PathSeparator + $originalPath
    & $python -m scripts.mcp_client check
    if ($LASTEXITCODE) { throw 'MCP local no disponible.' }
    if ($Stored) {
        $cred = Import-Clixml -LiteralPath "$env:LOCALAPPDATA\SearchChamba\tunnel.xml"
        $tunnel = $cred.UserName
        if ($tunnel -cnotmatch '^tunnel_[A-Za-z0-9_-]+$') { throw 'ID invalido' }
        $env:CONTROL_PLANE_API_KEY = $cred.GetNetworkCredential().Password.Trim()
    } else {
        Set-Content -LiteralPath $state -Value 'id'
        do {
            $tunnel = (Read-Host '1. Identificador de tu tunel de Search Chamba (tunnel_...)').Trim()
        } until ($tunnel -cmatch '^tunnel_[A-Za-z0-9_-]+$')
        Set-Content -LiteralPath $state -Value 'credential'
        if (-not $previousKey) {
            $secure = Read-Host '2. Pega la clave API de ejecucion de OpenAI, no la de administrador' -AsSecureString
            try {
                $env:CONTROL_PLANE_API_KEY = [Net.NetworkCredential]::new('', $secure).Password.Trim()
            } finally {
                $secure.Dispose()
            }
        }
    }
    if ($env:CONTROL_PLANE_API_KEY -cnotmatch '^sk-[A-Za-z0-9_-]+$' -or $env:CONTROL_PLANE_API_KEY.StartsWith('sk-admin-')) {
        throw 'Se necesita una clave API de ejecucion completa (sk-...). No uses el ID, nombre o vista enmascarada.'
    }
    $options = @('--control-plane.base-url','https://api.openai.com','--control-plane.tunnel-id',$tunnel,
        '--mcp.command','python -m backend.mcp_server --writes','--mcp.stdio-send-initialized-notification')
    Set-Content -LiteralPath $state -Value 'doctor'
    for ($attempt=1; $attempt -le 12; $attempt++) {
        & $client doctor @options --explain
        if (!$LASTEXITCODE -or !$Stored) { break }
        Start-Sleep -Seconds 10
    }
    if ($LASTEXITCODE) { throw 'Fallo la comprobacion. Revisa los permisos y la organizacion.' }
    Set-Content -LiteralPath $state -Value 'starting'
    Write-Host '3. Deja abierta esta ventana mientras usas Search Chamba en ChatGPT. Ctrl+C para detener.'
    & $client run @options --health.listen-addr '127.0.0.1:0' --health.url-file $health
    if ($LASTEXITCODE) { throw 'Se interrumpio el tunel.' }
    Set-Content -LiteralPath $state -Value 'stopped'
} catch {
    Set-Content -LiteralPath $state -Value 'failed'
    throw
} finally {
    $env:CONTROL_PLANE_API_KEY = $previousKey
    $env:PATH = $originalPath
    Pop-Location
    $guard.ReleaseMutex()
    $guard.Dispose()
}
