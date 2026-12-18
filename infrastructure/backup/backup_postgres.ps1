param(
    [string]$OutputDir = ".\backups",
    [string]$Database = "competex",
    [string]$User = "competex_user",
    [string]$DockerContainer = "competex-postgres",
    [int]$RetentionDays = 14
)

$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..\..\backend")
try {
    $encArgs = @()
    if ($env:BACKUP_ENCRYPTION_KEY) {
        $encArgs = @("--encryption-key", $env:BACKUP_ENCRYPTION_KEY)
    }
    .\.venv\Scripts\python.exe -m app.ops.backup_restore backup `
        --output-dir $OutputDir `
        --database $Database `
        --user $User `
        --docker-container $DockerContainer `
        @encArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    .\.venv\Scripts\python.exe -m app.ops.backup_restore prune `
        --backup-dir $OutputDir `
        --retention-days $RetentionDays
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
