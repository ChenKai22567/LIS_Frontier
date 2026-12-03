$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$state = Join-Path $root '.preview'
foreach ($port in 18100,18025) {
    $listener = Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $port -ErrorAction SilentlyContinue
    if (!$listener) { continue }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    if ($port -eq 18100) {
        $owned = $process.CommandLine.Contains('uvicorn local_preview:app') -and $process.CommandLine.Contains($PSScriptRoot)
    } else {
        $owned = $process.ExecutablePath -eq [IO.Path]::GetFullPath((Join-Path $state 'mailpit/mailpit.exe'))
    }
    if (!$owned) { throw "Another application owns port $port" }
    Stop-Process -Id $process.ProcessId -ErrorAction Stop
    Write-Output "Stopped local preview listener $port"
}
