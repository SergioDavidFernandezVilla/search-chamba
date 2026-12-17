param([switch]$Remove, [switch]$ReuseTunnel)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'SearchChamba'
$file = Join-Path $folder 'tunnel.xml'
if ($Remove) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
    return
}
$root = Split-Path -Parent $PSScriptRoot
$client = Join-Path $root '.venv\chamba-tunnel\tunnel-client.exe'
$Host.UI.RawUI.WindowTitle = 'Search Chamba - Credencial local de Windows'
if ($ReuseTunnel) {
    $id = (Import-Clixml -LiteralPath $file).UserName
    if ($id -cnotmatch '^tunnel_[A-Za-z0-9_-]+$') { throw 'ID invalido' }
    Write-Host 'Usando el ID del tunel guardado. Pega solo la clave secreta completa sk-...'
} else {
    do {
        $id = (Read-Host 'ID del tunel que funciona con ChatGPT (tunnel_...)').Trim()
    } until ($id -cmatch '^tunnel_[A-Za-z0-9_-]+$')
}
$key = Read-Host 'Clave API de ejecucion (entrada oculta)' -AsSecureString
$oldPath = $env:PATH
$old = $env:CONTROL_PLANE_API_KEY
Push-Location $root
try {
    $cred = [PSCredential]::new($id, $key)
    $env:CONTROL_PLANE_API_KEY = $cred.GetNetworkCredential().Password.Trim()
    if ($env:CONTROL_PLANE_API_KEY -cnotmatch '^sk-[A-Za-z0-9_-]+$' -or $env:CONTROL_PLANE_API_KEY.StartsWith('sk-admin-')) {
        throw 'Se necesita una clave API de ejecucion completa (sk-...). No uses el ID, nombre o vista enmascarada.'
    }
    $env:PATH = (Join-Path $root '.venv\Scripts') + ';' + $env:PATH
    & $client doctor --control-plane.base-url https://api.openai.com --control-plane.tunnel-id $id --mcp.command 'python -m backend.mcp_server'
    if ($LASTEXITCODE) { throw 'No se guardo la credencial. Revisa clave y tunel.' }
    [void][IO.Directory]::CreateDirectory($folder)
    $cred | Export-Clixml -LiteralPath "$file.new"
    Move-Item -LiteralPath "$file.new" -Destination $file -Force
    Write-Host 'Credencial protegida con Windows DPAPI. Puedes cerrar esta ventana.'
} finally {
    $env:CONTROL_PLANE_API_KEY = $old
    $env:PATH = $oldPath
    $key.Dispose()
    Pop-Location
}
