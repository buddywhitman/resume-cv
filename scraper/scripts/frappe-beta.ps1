# Run under the Windows user that owns the Ubuntu distro and SSH host alias.
$ErrorActionPreference = 'Stop'
$task = 'Employed-Frappe-Beta'
$containers = 'db','redis-cache','redis-queue','backend','websocket','frontend' |
    ForEach-Object { "employed-hrms-v15-$_-1" }
if ($args -contains '-Install') {
    $folder = Join-Path $env:LOCALAPPDATA 'Employed'
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $file = Join-Path $folder 'frappe-beta.ps1'
    Copy-Item -LiteralPath $PSCommandPath -Destination $file -Force
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute (Get-Command pwsh.exe).Source -Argument "-WindowStyle Hidden -NoProfile -NonInteractive -File `"$file`""
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartInterval (New-TimeSpan -Minutes 1) -RestartCount 999
    $trigger = @(
        New-ScheduledTaskTrigger -AtLogOn -User $user
        New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2)
    )
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $task -Principal $principal -Action $action -Trigger $trigger -Settings $settings -Force
    Start-ScheduledTask -TaskName $task
    return
}
while ($true) {
    $ready = & wsl.exe -d Ubuntu -- docker inspect --format '{{.State.Running}}' @containers
    if ($LASTEXITCODE -eq 0) {
        if ($ready -contains 'false') { & wsl.exe -d Ubuntu -- docker start @containers | Out-Null }
        $binding = & wsl.exe -d Ubuntu -- docker port employed-hrms-v15-frontend-1 8080
        if ($binding -eq '127.0.0.1:18121') {
            & ssh.exe -NT -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ConnectTimeout=10 -R 127.0.0.1:18121:127.0.0.1:18121 edge-node
        }
    }
    Start-Sleep -Seconds 15
}
