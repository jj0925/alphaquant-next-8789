param(
    [Parameter(Mandatory)][ValidateSet('Start','Status','Stop','Sync')][string]$Action,
    [Parameter(Mandatory)][string]$Runtime,
    [Parameter(Mandatory)][string]$Python
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath "$PSScriptRoot/../..").Path
$runtimePath=(Resolve-Path -LiteralPath $Runtime).Path
$state=Join-Path $runtimePath 'status.json'
$stop=Join-Path $runtimePath 'stop'
$process=$null
if (Test-Path -LiteralPath $state) {
    $saved=Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
    $candidate=Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$saved.pid)" -ErrorAction SilentlyContinue
    if ($candidate -and $candidate.CommandLine -like '*hybrid_bridge.py*' -and
        $candidate.CommandLine.Contains($runtimePath)) { $process=$candidate }
}
switch ($Action) {
    'Start' {
        if ($process) { throw 'The configured bridge is already running.' }
        if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop }
        $arguments=@('-B','-u',('"{0}"' -f (Join-Path $root 'scripts/hybrid_bridge.py')),'run','--runtime',('"{0}"' -f $runtimePath))
        Start-Process -FilePath $Python -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden
    }
    'Status' {
        if ($process) { Get-Content -LiteralPath $state } else { '{"running":false}' }
    }
    'Stop' {
        if ($process) {
            New-Item -ItemType File -Path $stop -Force | Out-Null
            Wait-Process -Id $process.ProcessId -Timeout 20
        }
    }
    'Sync' { & $Python -B (Join-Path $root 'scripts/hybrid_bridge.py') sync --runtime $runtimePath; exit $LASTEXITCODE }
}
