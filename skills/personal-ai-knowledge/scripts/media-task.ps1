# Optional local schedules. Applications and early generation never call this script.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Image','Video')][string]$Mode,
    [ValidateSet('Check','Enable','Pause','Resume')][string]$Action='Check',
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')][string]$At
)
$ErrorActionPreference='Stop'
$state=(& "$PSScriptRoot\personal-ai.ps1" -Action Check | ConvertFrom-Json)
if (!$state.bound -or $state.runtime.missing.Count -or $state.dependencies.media -ne 'ready') {throw 'Run Apply and check the media dependencies.'}
if ((Get-TimeZone).Id -ne 'China Standard Time') {throw 'Review the local time zone.'}
if ($Action -eq 'Enable' -and !$At) {throw 'Please specify an explicit HH:mm time.'}
$root=$state.root
$user=[Security.Principal.WindowsIdentity]::GetCurrent()
$runner=Join-Path (Split-Path -Parent $state.dependencies.python) 'pythonw.exe'
$command='-B -E -s -X utf8 "' + (Join-Path $PSScriptRoot 'knowledge.py') + '" ' + $Mode + ' --root "' + $root + '"'
if ($state.dependencies.vendor) {$command+=' --vendor "'+$state.dependencies.vendor+'"'}
$name='PersonalAI-Daily'+$Mode
$created=$false
function Read-MediaTask {
    try {Get-ScheduledTask -TaskName $name -ErrorAction Stop}
    catch {if ($_.CategoryInfo.Category -ne 'ObjectNotFound') {throw}}
}
$existing=@(Read-MediaTask)
if (!$existing.Count -and $Action -eq 'Enable') {
    $trigger=New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.Add([timespan]::Parse($At)))
    $run=New-ScheduledTaskAction -Execute $runner -Argument $command -WorkingDirectory $PSScriptRoot
    $who=New-ScheduledTaskPrincipal -UserId $user.Name -LogonType Interactive -RunLevel Limited
    $settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 20) -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    $null=Register-ScheduledTask -TaskName $name -Action $run -Trigger $trigger -Principal $who -Settings $settings
    $existing=@(Read-MediaTask)
    $created=$true
}
if (!$existing.Count -and $Action -eq 'Check') {return 'not_scheduled'}
$t=$existing[0]
if ($existing.Count -ne 1 -or $t.TaskPath -ne '\' -or @($t.Actions).Count -ne 1 -or @($t.Triggers).Count -ne 1 -or
    $t.Actions[0].Execute -ne $runner -or $t.Actions[0].Arguments -cne $command -or $t.Actions[0].WorkingDirectory -ne $PSScriptRoot -or
    $t.Principal.UserId -notin @($user.Name,$user.User.Value) -or [string]$t.Principal.LogonType -ne 'Interactive' -or
    [string]$t.Principal.RunLevel -ne 'Limited' -or $t.Triggers[0].DaysInterval -ne 1 -or !$t.Triggers[0].Enabled -or
    $t.Triggers[0].EndBoundary -or $t.Triggers[0].Repetition.Interval) {throw 'No matching local schedule. No replacement performed.'}
$time=([datetime]::Parse($t.Triggers[0].StartBoundary)).ToString('HH:mm')
if ($At -and $time -ne $At) {throw 'Another time is already registered.'}
if ($Action -eq 'Pause') {$null=Disable-ScheduledTask -InputObject $t}
if ($Action -eq 'Resume') {$null=Enable-ScheduledTask -InputObject $t}
$after=Read-MediaTask
@{name=$name;at=$time;enabled=$after.Settings.Enabled;created=$created} | ConvertTo-Json -Compress
