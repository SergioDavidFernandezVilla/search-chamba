$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$file = Join-Path $root '.venv\chamba-tunnel-health.url'
if (-not (Test-Path -LiteralPath $file)) { throw 'Inicia primero scripts\link_chatgpt.ps1' }
$url = (Get-Content -LiteralPath $file -Raw).Trim().TrimEnd('/')
if ($url -notmatch '^http://127\.0\.0\.1:[0-9]{1,5}$') { throw 'La URL local de salud no es valida.' }
$status = Invoke-WebRequest -UseBasicParsing -Uri "$url/readyz" -TimeoutSec 5 -MaximumRedirection 0
if ($status.StatusCode -ne 200) { throw 'Tunel no disponible.' }
# The local readiness endpoint can still return 200 when OpenAI rejects every poll.
$response = Invoke-WebRequest -UseBasicParsing -Uri "$url/metrics" -TimeoutSec 5 -MaximumRedirection 0
$metrics = $response.Content
if ($metrics -is [byte[]]) { $metrics = [Text.Encoding]::UTF8.GetString($metrics) }
function Get-TunnelCounter([string]$Name) {
    $total = 0
    foreach ($line in ($metrics -split "\n")) {
        if ($line -match "^$Name(?:\{.*\})?\s+([0-9]+)") { $total += [long]$Matches[1] }
    }
    return $total
}
$cycles = Get-TunnelCounter 'commands_poll_cycles_total'
$errors = Get-TunnelCounter 'commands_poll_errors_total'
if ($errors -gt 0 -and $errors -ge $cycles) {
    throw 'Fallan todas las consultas a OpenAI. Revisa la clave de ejecucion, permisos, tunel y red.'
}
if (!$cycles) { Write-Warning 'Sin ciclos registrados. Repite la comprobacion en un minuto.' }
elseif ($errors) { Write-Warning "Errores acumulados de consulta: $errors de $cycles. Verifica la conexion en ChatGPT." }
Write-Host "Cliente local HTTP 200. Ciclos: $cycles. Errores: $errors. Comprueba la llamada del plugin en ChatGPT."
