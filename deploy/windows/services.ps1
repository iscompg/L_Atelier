# L'Atelier on one Windows machine: scheduled tasks that keep the API and frontend running for the signed-in account, independent of
# any editor or terminal, and the daily backups. Everything listens on 127.0.0.1 only; no firewall rule is added or needed.
# See docs/operations.md, "Services on Windows", for the exact procedures.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\services.ps1 -Action install     # register (or update) the tasks
#   ... -Action start | stop | restart | status [-Only "LAtelier API"]
#   ... -Action maintenance                                                                             # disable every task, then stop: nothing restarts
#   ... -Action resume                                                                                  # enable the tasks again, then start the servers
#   ... -Action uninstall                                                                               # unregister; files are kept
#
# The monitoring worker is not registered unless -WorkerEnvFile names its settings file: enabling it on the live database is a
# separate, approved step (docs/operations.md).
param(
    [Parameter(Mandatory = $true)][ValidateSet("install", "start", "stop", "restart", "status", "uninstall", "maintenance", "resume")][string]$Action,
    [string]$Only = "",
    [string]$LiveRoot = "D:\Projects\L_Atelier",
    [string]$DemoRoot = "D:\Projects\L_Atelier_94",
    [string]$SecretDir = "$env:USERPROFILE\latelier-live",
    [string]$BackupDir = "D:\Backups\latelier-auto",
    [string]$WorkerEnvFile = "",
    [string]$BackupTime = "02:30"
)
$ErrorActionPreference = "Stop"
$folder = "\LAtelier\"
$services = @(
    @{ Task = "LAtelier API";      Kind = "api"; Root = $LiveRoot; Port = 8000; Health = "http://127.0.0.1:8000/health/ready" },
    @{ Task = "LAtelier Web";      Kind = "web"; Root = $LiveRoot; Port = 4173; ApiUrl = "http://127.0.0.1:8000"; Health = "http://127.0.0.1:4173/" },
    @{ Task = "LAtelier Demo API"; Kind = "api"; Root = $DemoRoot; Port = 8020; EnvFile = "$SecretDir\demo.env"; Python = "$LiveRoot\.venv\Scripts\python.exe"; Health = "http://127.0.0.1:8020/health/ready" },
    @{ Task = "LAtelier Demo Web"; Kind = "web"; Root = $DemoRoot; Port = 5174; ApiUrl = "http://127.0.0.1:8020"; Health = "http://127.0.0.1:5174/" }
)
if ($WorkerEnvFile) { $services += @{ Task = "LAtelier Monitor Worker"; Kind = "worker"; Root = $LiveRoot; Port = 0; EnvFile = $WorkerEnvFile } }
$backups = @(
    @{ Task = "LAtelier Backup Live"; Database = "latelier_arora"; Delay = 0 },
    @{ Task = "LAtelier Backup Demo"; Database = "latelier_demo"; Delay = 15 }
)
if ($Only) { $services = @($services | Where-Object { $_.Task -eq $Only }); $backups = @($backups | Where-Object { $_.Task -eq $Only }) }
$user = "$env:USERDOMAIN\$env:USERNAME"

function Get-ServiceName($s) { if ($s.Port) { "$($s.Kind)-$($s.Port)" } else { $s.Kind } }

function Stop-ServiceProcess($s) {
    # The supervisor first, so it cannot start the server again, then the server it started.
    $name = Get-ServiceName $s
    Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like "*run-service.ps1*-Name $name *" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    if ($s.Port) {
        foreach ($c in @(Get-NetTCPConnection -LocalPort $s.Port -State Listen -ErrorAction SilentlyContinue)) {
            $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
            if ($p -and ($p.CommandLine -match "uvicorn|vite")) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
        }
    } else {
        Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*app.monitor_worker*" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
}

switch ($Action) {
    "install" {
        # Every 5 minutes as well: a supervisor that has stopped comes back (a running one is left alone: IgnoreNew).
        $watch = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
        foreach ($s in $services) {
            $script = Join-Path $s.Root "deploy\windows\run-service.ps1"
            # conhost --headless: no console window at all, so neither a user nor Windows Terminal can close the supervisor.
            $arguments = "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`" -Kind $($s.Kind) -Root `"$($s.Root)`" -Name $(Get-ServiceName $s) -Port $($s.Port)"
            if ($s.EnvFile) { $arguments += " -EnvFile `"$($s.EnvFile)`"" }
            if ($s.ApiUrl) { $arguments += " -ApiUrl $($s.ApiUrl)" }
            if ($s.Python) { $arguments += " -Python `"$($s.Python)`"" }
            $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
                -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
            Register-ScheduledTask -TaskPath $folder -TaskName $s.Task -Force -Settings $settings `
                -Action (New-ScheduledTaskAction -Execute "conhost.exe" -Argument $arguments -WorkingDirectory $s.Root) `
                -Trigger @((New-ScheduledTaskTrigger -AtLogOn -User $user), $watch) `
                -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited) `
                -Description "L'Atelier $($s.Kind) on 127.0.0.1:$($s.Port), supervised by run-service.ps1" | Out-Null
            "registered $($s.Task)"
        }
        foreach ($b in $backups) {
            # Through run-hidden.pyw: no window (Windows Terminal ignores -WindowStyle Hidden), and unlike conhost --headless it passes
            # the exit code on, so a failed backup still shows as 1.
            $arguments = "`"$LiveRoot\deploy\windows\run-hidden.pyw`" powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$LiveRoot\deploy\backup-task.ps1`" -EnvFile `"$SecretDir\backup.env`" " +
                         "-Database $($b.Database) -Dir `"$BackupDir`" -Schema public -RestoreTest -Template latelier_restore_template -KeepDays 30 -KeepMin 7"
            $at = ([datetime]::ParseExact($BackupTime, "HH:mm", $null)).AddMinutes($b.Delay)
            $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
                -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
            Register-ScheduledTask -TaskPath $folder -TaskName $b.Task -Force -Settings $settings `
                -Action (New-ScheduledTaskAction -Execute "$LiveRoot\.venv\Scripts\pythonw.exe" -Argument $arguments -WorkingDirectory $LiveRoot) `
                -Trigger (New-ScheduledTaskTrigger -Daily -At $at) `
                -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited) `
                -Description "Daily backup of $($b.Database) with a restore test (scripts/backup.py); exit 1 is recorded as the last result" | Out-Null
            "registered $($b.Task) daily at $($at.ToString('HH:mm'))"
        }
    }
    "start" { foreach ($s in $services) { Start-ScheduledTask -TaskPath $folder -TaskName $s.Task; "started $($s.Task)" } }
    "stop" {
        foreach ($s in $services) {
            Stop-ScheduledTask -TaskPath $folder -TaskName $s.Task -ErrorAction SilentlyContinue
            Stop-ServiceProcess $s
            "stopped $($s.Task)"
        }
    }
    "restart" {
        & $PSCommandPath -Action stop -Only $Only -LiveRoot $LiveRoot -DemoRoot $DemoRoot -SecretDir $SecretDir -WorkerEnvFile $WorkerEnvFile
        Start-Sleep -Seconds 3
        & $PSCommandPath -Action start -Only $Only -LiveRoot $LiveRoot -DemoRoot $DemoRoot -SecretDir $SecretDir -WorkerEnvFile $WorkerEnvFile
    }
    "status" {
        foreach ($t in @($services) + @($backups)) {
            $task = Get-ScheduledTask -TaskPath $folder -TaskName $t.Task -ErrorAction SilentlyContinue
            if (-not $task) { "$($t.Task): not registered"; continue }
            $info = $task | Get-ScheduledTaskInfo
            $line = "$($t.Task): task $($task.State), last result $($info.LastTaskResult), next run $($info.NextRunTime)"
            if ($t.Port) {
                $listeners = @(Get-NetTCPConnection -LocalPort $t.Port -State Listen -ErrorAction SilentlyContinue)
                $code = try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $t.Health).StatusCode } catch { "unreachable" }
                $line += ", listening $($listeners.Count)x on $(($listeners.LocalAddress | Sort-Object -Unique) -join ',') port $($t.Port), health $code"
            }
            $line
        }
    }
    "maintenance" {
        # Disabled tasks are not started by any trigger, so neither the 5-minute repeat nor a sign-in brings a server back.
        foreach ($t in @($services) + @($backups)) { Disable-ScheduledTask -TaskPath $folder -TaskName $t.Task | Out-Null; "disabled $($t.Task)" }
        & $PSCommandPath -Action stop -Only $Only -LiveRoot $LiveRoot -DemoRoot $DemoRoot -SecretDir $SecretDir -WorkerEnvFile $WorkerEnvFile
    }
    "resume" {
        foreach ($t in @($services) + @($backups)) { Enable-ScheduledTask -TaskPath $folder -TaskName $t.Task | Out-Null; "enabled $($t.Task)" }
        & $PSCommandPath -Action start -Only $Only -LiveRoot $LiveRoot -DemoRoot $DemoRoot -SecretDir $SecretDir -WorkerEnvFile $WorkerEnvFile
    }
    "uninstall" {
        & $PSCommandPath -Action stop -Only $Only -LiveRoot $LiveRoot -DemoRoot $DemoRoot -SecretDir $SecretDir -WorkerEnvFile $WorkerEnvFile | Out-Null
        foreach ($t in @($services) + @($backups)) { Unregister-ScheduledTask -TaskPath $folder -TaskName $t.Task -Confirm:$false -ErrorAction SilentlyContinue; "unregistered $($t.Task)" }
    }
}
