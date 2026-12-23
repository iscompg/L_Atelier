# Scheduled backup on Windows: loads the connection from an environment file kept outside Git, runs scripts/backup.py,
# and returns its exit status so Task Scheduler records a failure. See docs/operations.md, "Scheduled backups".
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\backup-task.ps1 -EnvFile C:\path\backup.env `
#       -Database latelier_arora -Dir D:\Backups\latelier-auto -Schema public [-RestoreTest -Template latelier_restore_template]
#
# The environment file holds DB_HOST, DB_PORT, DB_USER, DB_PASSWORD (and PG_BIN if pg_dump is not on PATH), one per line.
# Restrict it to the account that runs the task. The password is passed to pg_dump through its environment only.
param(
    [Parameter(Mandatory = $true)][string]$EnvFile,
    [Parameter(Mandatory = $true)][string]$Database,
    [Parameter(Mandatory = $true)][string]$Dir,
    [string]$Schema = "",
    [switch]$RestoreTest,
    [string]$Template = "",
    [int]$KeepDays = 30,
    [int]$KeepMin = 7
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
foreach ($line in Get-Content -LiteralPath $EnvFile) {
    if ($line -match '^\s*([A-Z_][A-Z0-9_]*)=(.*)$') { Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2] }
}
$arguments = @("$root\scripts\backup.py", "--database", $Database, "--dir", $Dir, "--keep-days", $KeepDays, "--keep-min", $KeepMin)
if ($Schema) { $arguments += @("--schema", $Schema) }
if ($RestoreTest) { $arguments += "--restore-test" }
if ($Template) { $arguments += @("--template", $Template) }
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python @arguments | Out-Null
exit $LASTEXITCODE
