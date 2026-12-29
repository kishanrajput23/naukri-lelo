<#
Registers (or removes) the Windows scheduled task that runs Naukri Lelo automatically.

  .\schedule.ps1                      # every 3 hours, 09:00 to 22:00 (runs 9, 12, 15, 18, 21)
  .\schedule.ps1 -EveryHours 2 -StartTime 08:00 -EndTime 22:00
  .\schedule.ps1 -WakeToRun           # also wake the laptop from sleep to run
  .\schedule.ps1 -Remove              # delete the task
#>
param(
    [ValidateRange(1, 24)][int]$EveryHours = 3,
    [string]$StartTime = "09:00",
    [string]$EndTime = "22:00",
    [switch]$WakeToRun,
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$TaskName = "Naukri Lelo"
$Root = $PSScriptRoot

if ($Remove) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Removed scheduled task '$TaskName'."
    } else {
        Write-Host "No task named '$TaskName' exists."
    }
    return
}

$start = [datetime]::ParseExact($StartTime, "HH:mm", $null)
$end = [datetime]::ParseExact($EndTime, "HH:mm", $null)
if ($end -le $start) { throw "EndTime must be later than StartTime." }

# pythonw.exe runs without a console window popping up.
$python = (Get-Command python -ErrorAction Stop).Source
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found next to $python" }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$Root\run_scheduled.py`"" -WorkingDirectory $Root

# One daily trigger per run time (e.g. 09:00, 12:00, ... before EndTime). Separate triggers are used
# instead of one trigger with repetition: if the laptop is asleep when a repeating trigger first fires,
# Windows drops that day's remaining repetitions, while separate triggers each run (or catch up) on their own.
$trigger = @()
for ($t = $start; $t -lt $end; $t = $t.AddHours($EveryHours)) {
    $trigger += New-ScheduledTaskTrigger -Daily -At $t
}
$runTimes = ($trigger | ForEach-Object { ([datetime]$_.StartBoundary).ToString("HH:mm") }) -join ", "

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -WakeToRun:$WakeToRun

# Interactive logon: runs only while you are signed in (Naukri needs a visible browser session).
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Finds new Naukri jobs and writes output\latest.html" -Force | Out-Null

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host "Scheduled '$TaskName' daily at: $runTimes"
Write-Host "Next run: $($info.NextRunTime)   Wake from sleep: $([bool]$WakeToRun)"
Write-Host "Run now:  Start-ScheduledTask -TaskName '$TaskName'"
