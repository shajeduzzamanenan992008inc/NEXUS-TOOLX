# NEXUS TOOLX — Windows Database Backup Script
param([string]$BackupDir = "./backups")
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")

if ($env:DATABASE_URL -and $env:DATABASE_URL.StartsWith("postgres")) {
    $out = Join-Path $BackupDir "nexus_toolx_$stamp.sql"
    $pgUrl = $env:DATABASE_URL.Replace("+psycopg", "")
    pg_dump $pgUrl --file=$out
    Write-Host "PostgreSQL backup written to $out"
} elseif (Test-Path "./data/nexus_toolx.db") {
    $out = Join-Path $BackupDir "nexus_toolx_$stamp.db"
    Copy-Item "./data/nexus_toolx.db" $out
    Write-Host "SQLite backup written to $out"
} else {
    Write-Error "No database found to back up."
}
