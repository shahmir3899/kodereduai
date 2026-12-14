# Creates the Windows task that runs the EducationAI backup on the 1st of each month at 10:00 (docs\BACKUP_AND_RESTORE.md).
# Run once:     powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1
# To remove it: powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1 -Remove
param([switch]$Remove)

$TaskName = 'EducationAI monthly backup'

if ($Remove) {
    schtasks /Delete /TN $TaskName /F
    exit $LASTEXITCODE
}

$Bat = Join-Path $PSScriptRoot 'backup_now.bat'
# Runs as you, only while you are logged in: it needs your backend\.env and Python, and no stored password.
schtasks /Create /SC MONTHLY /D 1 /ST 10:00 /TN $TaskName /TR "`"$Bat`" --scheduled" /F
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# schtasks has no switch for this: if the PC was off at 10:00 on the 1st, run at the next chance instead of skipping a month.
# Settings only: sending the whole task back is refused for a monthly trigger made by schtasks. Battery switches are set
# because the defaults would skip the run on a laptop that is unplugged.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Set-ScheduledTask -TaskName $TaskName -Settings $settings | Out-Null
if (-not $?) { exit 1 }

Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
