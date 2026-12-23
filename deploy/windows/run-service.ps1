# Keeps one L'Atelier process running on this Windows machine, for Task Scheduler (deploy/windows/services.ps1 registers it).
# The process listens on 127.0.0.1 only. It is started again after it stops, and never twice: a named mutex refuses a second
# supervisor for the same service; a server of the same kind already on the port is adopted and watched; any other program on the
# port is waited on, not shared. Task Scheduler starts it through conhost --headless, so it has no window to close.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\run-service.ps1 -Kind api -Root D:\Projects\L_Atelier -Port 8000
#
# -Kind api     uvicorn app.main:app from Root, configured by Root\.env or -EnvFile (LATELIER_ENV_FILE)
# -Kind web     the built frontend (vite preview) from Root\frontend, forwarding /api to -ApiUrl
# -Kind worker  python -m app.monitor_worker from Root, configured like the API (no port)
# -Python       the interpreter, when Root has no .venv of its own
# Logs go to -LogDir: NAME.supervisor.log, and NAME-STAMP.out.log / .err.log for each start. No secret is written to them.
param(
    [Parameter(Mandatory = $true)][ValidateSet("api", "web", "worker")][string]$Kind,
    [Parameter(Mandatory = $true)][string]$Root,
    [int]$Port = 0,
    [string]$EnvFile = "",
    [string]$ApiUrl = "http://127.0.0.1:8000",
    [string]$Name = "",
    [string]$Python = "",
    [string]$LogDir = "$env:LOCALAPPDATA\LAtelier\logs",
    [int]$RestartSeconds = 10
)
$ErrorActionPreference = "Stop"
if (-not $Name) { $Name = if ($Port) { "$Kind-$Port" } else { $Kind } }
New-Item -ItemType Directory -Force $LogDir | Out-Null
$supervisorLog = Join-Path $LogDir "$Name.supervisor.log"
function Write-Log([string]$message) { Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format s) $message" }

$mutex = New-Object System.Threading.Mutex($false, "Local\LAtelier-$Name")
if (-not $mutex.WaitOne(0)) { Write-Log "another supervisor for $Name is running; exiting"; exit 0 }

# Only the settings file decides the configuration: nothing inherited from the account's environment.
foreach ($n in "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "APP_ENV", "ALLOW_REGISTRATION", "LATELIER_INSTANCE",
               "ALLOWED_HOSTS", "RATE_LIMITS", "LATELIER_ENV_FILE", "LATELIER_API") {
    Remove-Item "Env:$n" -ErrorAction SilentlyContinue
}
if ($EnvFile) { $env:LATELIER_ENV_FILE = $EnvFile }
# -Python names the interpreter of a checkout without its own environment (the demonstration folder uses the live one).
$python = if ($Python) { $Python } else { Join-Path $Root ".venv\Scripts\python.exe" }
if ($Kind -ne "web" -and -not (Test-Path $python)) { Write-Log "no Python environment at $python; not starting"; exit 1 }
switch ($Kind) {
    "api" { $exe = $python; $work = $Root
            $arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port $Port --no-server-header" }
    "web" { $exe = (Get-Command node).Source; $work = Join-Path $Root "frontend"; $env:LATELIER_API = $ApiUrl
            $arguments = "node_modules\vite\bin\vite.js preview --host 127.0.0.1 --port $Port --strictPort" }
    "worker" { $exe = $python; $work = $Root; $arguments = "-m app.monitor_worker --poll-seconds 5" }
}
Write-Log "supervisor started (pid $PID): $Kind from $Root, port $Port"
while ($true) {
    $listener = if ($Port) { Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 }
    if ($listener) {
        # A server of this kind left running by an earlier supervisor is adopted and watched; anything else is waited on.
        $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
        if ($owner -and $owner.CommandLine -like "*--port $Port*" -and $owner.CommandLine -match "uvicorn|vite") {
            Write-Log "adopting pid $($owner.ProcessId), already serving port $Port"
            Wait-Process -Id $owner.ProcessId -ErrorAction SilentlyContinue
            Write-Log "adopted pid $($owner.ProcessId) exited; starting again in $RestartSeconds s"
            Start-Sleep -Seconds $RestartSeconds
        } else {
            Write-Log "port $Port is in use by another program; not starting a second server, checking again in 30 s"
            Start-Sleep -Seconds 30
        }
        continue
    }
    $stamp = Get-Date -Format yyyyMMdd_HHmmss
    $child = Start-Process -FilePath $exe -ArgumentList $arguments -WorkingDirectory $work -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "$Name-$stamp.out.log") -RedirectStandardError (Join-Path $LogDir "$Name-$stamp.err.log")
    $null = $child.Handle  # keeps the handle, so the exit code can be read after it stops
    Write-Log "started pid $($child.Id)"
    $child.WaitForExit()
    Write-Log "pid $($child.Id) exited with code $($child.ExitCode); starting again in $RestartSeconds s"
    Start-Sleep -Seconds $RestartSeconds
}
