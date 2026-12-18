param(
    [string]$Database = '',
    [string]$Directory = '',
    [ValidateRange(1, 36500)][int]$Keep = 14,
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')][string]$At = '03:00',
    [switch]$RunInitialBackup
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = (Resolve-Path (Join-Path $root '.venv\Scripts\python.exe')).Path
if (-not $Database) {
    $Database = if ($env:DISCOVERY_DB) { $env:DISCOVERY_DB } else { Join-Path $root 'discovery.sqlite3' }
}
if (-not $Directory) { $Directory = Join-Path $root 'backups' }
if (-not [System.IO.Path]::IsPathRooted($Database)) { $Database = Join-Path $root $Database }
if (-not [System.IO.Path]::IsPathRooted($Directory)) { $Directory = Join-Path $root $Directory }
$Database = (Resolve-Path -LiteralPath $Database).Path
$Directory = [System.IO.Path]::GetFullPath($Directory)
if ($Database.Contains('"') -or $Directory.Contains('"')) { throw 'Paths cannot contain double quotes.' }

# Registering/running is an explicit user action: this script is never invoked on import/startup.
if ($RunInitialBackup) {
    Push-Location $root
    try {
        & $python -m src.maintenance backup --db $Database --directory $Directory --keep $Keep
        if ($LASTEXITCODE -ne 0) { throw 'Initial backup failed; task was not registered.' }
    } finally { Pop-Location }
}
$name = 'BrandDiscovery-DailyBackup'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
# A trailing backslash before a quoted argument would escape its closing quote.
$taskDirectory = if ($Directory.EndsWith('\')) { $Directory + '.' } else { $Directory }
$arguments = '-m src.maintenance backup --db "{0}" --directory "{1}" --keep {2}' -f $Database, $taskDirectory, $Keep
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 15) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description 'Checked daily SQLite backup; retains owned validated snapshots'
Write-Output "Registered $name daily at $At for $user (requires a logged-in user)."
