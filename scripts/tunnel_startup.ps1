param([ValidateSet('Enable','Disable','Start','Stop','Status')] [string]$Action='Status')
$ErrorActionPreference = 'Stop'
$path = Join-Path ([Environment]::GetFolderPath('Startup')) 'Search Chamba MCP.lnk'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + (Join-Path $root 'scripts\link_chatgpt.ps1') + '" -Stored'
$client = Join-Path $root '.venv\chamba-tunnel\tunnel-client.exe'
switch ($Action) {
    'Stop' {
        Get-Process -Name tunnel-client -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq $client -and $_.SessionId -eq (Get-Process -Id $PID).SessionId } |
            Stop-Process
    }
    'Disable' { if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path } }
    'Enable' {
        if (!(Test-Path -LiteralPath "$env:LOCALAPPDATA\SearchChamba\tunnel.xml")) {
            throw 'Ejecuta primero scripts\tunnel_credentials.ps1'
        }
        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
        $shortcut.TargetPath = $exe
        $shortcut.Arguments = $arguments
        $shortcut.WorkingDirectory = $root
        $shortcut.Save()
    }
    'Start' {
        Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden
    }
}
[PSCustomObject]@{
    AutoStart = Test-Path -LiteralPath $path
    Credential = Test-Path -LiteralPath "$env:LOCALAPPDATA\SearchChamba\tunnel.xml"
}
