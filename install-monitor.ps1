$ErrorActionPreference = 'Stop'
$name = 'BrandDiscovery-LocalAPI'
$root = $PSScriptRoot
$python = (Resolve-Path (Join-Path $root '.venv\Scripts\pythonw.exe')).Path
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $python -Argument 'serve.pyw' -WorkingDirectory $root
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$login = New-ScheduledTaskTrigger -AtLogOn -User $user
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($login, $repeat) `
    -Principal $principal -Settings $settings -Description 'Brand Discovery local API and topic scheduler'
Start-ScheduledTask -TaskName $name
