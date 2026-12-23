# Makes the local PostgreSQL server listen on the loopback addresses only (listen_addresses = 'localhost'), or undoes it.
# Applied on 2026-12-23 (docs/phases.md, 10A.7); run it only with approval, from an ELEVATED PowerShell (restarting the service needs an administrator):
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\postgres-localhost.ps1 -Action apply
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\postgres-localhost.ps1 -Action rollback
#
# Steps: back up the configuration files, put every L'Atelier task in maintenance (disabled and stopped, so no supervisor or
# trigger restarts a server while the database is down), set or reset listen_addresses with ALTER SYSTEM (postgresql.auto.conf,
# which overrides postgresql.conf), restart the service, check what it listens on, and resume the tasks. If the check fails after
# apply, the setting is reset and the service restarted again before the tasks resume. pg_hba.conf is not changed.
# The superuser password is read from -SuperuserEnvFile (DB_PASSWORD=...) and passed to psql only through PGPASSWORD.
param(
    [Parameter(Mandatory = $true)][ValidateSet("apply", "rollback")][string]$Action,
    [string]$Service = "postgresql-x64-19",
    [string]$Bin = "C:\Program Files\PostgreSQL\19\bin",
    [string]$Data = "C:\Program Files\PostgreSQL\19\data",
    [string]$BackupDir = "D:\Backups\latelier-infra",
    [string]$SuperuserEnvFile = "$env:USERPROFILE\latelier-live\env.superuser.before_roles",
    [string]$Services = ""
)
$ErrorActionPreference = "Stop"
# Not a parameter default: Windows PowerShell 5.1 leaves $PSScriptRoot empty there when the script is run with -File.
if (-not $Services) { $Services = Join-Path $PSScriptRoot "services.ps1" }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Error "Run this from an elevated PowerShell: restarting $Service needs an administrator." }
$line = Get-Content -LiteralPath $SuperuserEnvFile | Where-Object { $_ -match '^DB_PASSWORD=' } | Select-Object -First 1
$env:PGPASSWORD = $line.Substring("DB_PASSWORD=".Length)
function Invoke-Sql([string]$sql) { & "$Bin\psql.exe" -X -q -At -h localhost -U postgres -d postgres -v ON_ERROR_STOP=1 -c $sql; if ($LASTEXITCODE) { throw "psql failed: $sql" } }
function Restart-Database {
    Restart-Service -Name $Service -Force
    for ($i = 0; $i -lt 30; $i++) { & "$Bin\pg_isready.exe" -h localhost -q; if ($LASTEXITCODE -eq 0) { return }; Start-Sleep -Seconds 2 }
    throw "$Service did not accept connections within 60 s"
}
function Get-Listeners { @(Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { $_.LocalAddress } | Sort-Object -Unique) }

$stamp = Get-Date -Format yyyyMMdd_HHmmss
foreach ($f in "postgresql.conf", "postgresql.auto.conf", "pg_hba.conf") { Copy-Item -LiteralPath "$Data\$f" "$BackupDir\$f.before_$($Action)_$stamp" }
"configuration backed up to $BackupDir (*_$stamp); listening before: $((Get-Listeners) -join ', ')"
& powershell -NoProfile -ExecutionPolicy Bypass -File $Services -Action maintenance
try {
    if ($Action -eq "apply") { Invoke-Sql "ALTER SYSTEM SET listen_addresses = 'localhost'" } else { Invoke-Sql "ALTER SYSTEM RESET listen_addresses" }
    Restart-Database
    $now = Get-Listeners
    "listen_addresses = $(Invoke-Sql 'SHOW listen_addresses'); listening on: $($now -join ', ')"
    if ($Action -eq "apply" -and (@($now | Where-Object { $_ -notin "127.0.0.1", "::1" }).Count -or -not $now.Count)) {
        "check failed: resetting listen_addresses and restarting again"
        Invoke-Sql "ALTER SYSTEM RESET listen_addresses"
        Restart-Database
        throw "listen_addresses was reset; the server listens on $((Get-Listeners) -join ', ') again"
    }
    "pg_hba.conf errors: $(Invoke-Sql 'SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL')"
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Services -Action resume
    Start-Sleep -Seconds 15
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Services -Action status
}
