# Tests are memory-only. No scheduled task, application or real profile is modified.
$ErrorActionPreference = 'Stop'
$fixtureRoot = 'C:\Fixture\Windows User\PersonalAI'
$fixturePython = 'C:\Fixture\python.exe'
$fixtureDir = Join-Path $fixtureRoot 'System'
$fixtureRunner = 'C:\Fixture\pythonw.exe'
. (Join-Path $PSScriptRoot '..\scripts\integrations.ps1') -Root $fixtureRoot -Python $fixturePython

function Assert-State($Actual,$Expected) {
    if ($Actual -cne $Expected) {throw "Expected '$Expected', got '$Actual' at $($MyInvocation.ScriptLineNumber)"}
}

function New-FixtureTask($p) {
    $t = [pscustomobject]@{
        Enabled=$true;CimClass=@{CimClassName='MSFT_TaskTimeTrigger'}
        Repetition=@{Interval=$null};StartBoundary='2026-01-01T00:15:00+08:00'
    }
    $triggers=@($t)
    switch ($p.Kind) {
        'collect' {
            $t.Repetition.Interval='PT5M'
            $triggers+= [pscustomobject]@{Enabled=$true;CimClass=@{CimClassName='MSFT_TaskLogonTrigger'};UserId='self'}
        }
        'feedback' {$t.Repetition.Interval='PT30M'}
        'daily' {
            $t.CimClass.CimClassName='MSFT_TaskDailyTrigger'
            $t.StartBoundary='2026-01-01T'+$p.At+':00+08:00'
            $t | Add-Member NoteProperty DaysInterval 1
        }
        'weekly' {
            $t.CimClass.CimClassName='MSFT_TaskWeeklyTrigger'
            $t.StartBoundary='2026-01-01T'+$p.At+':00+08:00'
            $t | Add-Member NoteProperty DaysOfWeek $p.Mask
            $t | Add-Member NoteProperty WeeksInterval 1
        }
    }
    return [pscustomobject]@{
        TaskPath='\';TaskName=$p.Name
        Principal=@{UserId='self';LogonType='Interactive';RunLevel='Limited'}
        Actions=@(@{Execute=$fixtureRunner;WorkingDirectory=$fixtureDir;Arguments=(Get-PersonalAIArguments $p $fixtureDir)})
        Triggers=$triggers;Settings=@{Enabled=$true}
    }
}
function Test-PersonalAIIdentity([string]$Id) {return $Id -eq 'self'}
function Read-PersonalAITasks {
    if ($script:denied) {throw 'mock CIM unavailable'}
    return $script:known
}
function Register-PersonalAITask($Plan,[string]$SystemDir,[string]$Runner) {
    $script:known += New-FixtureTask $Plan
    $script:changes++
}
function Get-TimeZone {return @{Id=$script:zone}}
function Test-Path {return $true}
function Test-PersonalAIBackup {return $false}
function Test-PersonalAIProgram {return $true}
function Read-PersonalAIIntegration {return [pscustomobject]@{vault='manual';extension='disabled';native_host='conflict'}}
function Get-Item {return @{PSIsContainer=$true;Attributes=0}}

$script:zone='China Standard Time'
$script:known=@()
$script:denied=$false
$script:changes=0
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $false
Assert-State @($state.Values | Where-Object {$_ -eq 'missing'}).Count 5
Assert-State $state['PersonalAI-PersonalBackup'] 'unconfigured'
Assert-State $script:changes 0
$script:denied=$true
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $true
Assert-State @($state.Values | Where-Object {$_ -eq 'unavailable'}).Count 6
Assert-State $script:changes 0
$script:denied=$false
$script:zone='UTC'
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $true
Assert-State @($state.Values | Where-Object {$_ -eq 'check_timezone'}).Count 5
Assert-State $script:changes 0
$script:zone='China Standard Time'
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $true
Assert-State @($state.Values | Where-Object {$_ -eq 'installed'}).Count 5
Assert-State $state['PersonalAI-PersonalBackup'] 'unconfigured'
Assert-State $script:changes 5
function Test-PersonalAIBackup {return $true}
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $true
Assert-State $state['PersonalAI-PersonalBackup'] 'installed'
Assert-State $script:changes 6
$summary=Invoke-PersonalAIIntegrations $fixtureRoot $fixturePython $true
Assert-State @($summary.tasks.Values | Where-Object {$_ -eq 'linked'}).Count 6
Assert-State $summary.manual.Count 2
Assert-State $summary.native_host 'conflict'
Assert-State $summary.obsidian 'linked'
Assert-State $summary.chrome 'linked'
Assert-State $script:changes 6

$script:known[0].Principal.UserId='other'
$script:known[1].Actions[0].Execute='C:\Other\pythonw.exe'
$script:known[2].Triggers[0].DaysOfWeek=42
$script:known[3].Triggers[0].StartBoundary='2026-01-01T11:00:00+08:00'
$script:known[4].Settings.Enabled=$false
$script:known[5].Actions[0].Arguments='unexpected'
$state=Connect-PersonalAITasks $fixtureRoot $fixturePython $true
Assert-State @($state.Values | Where-Object {$_ -eq 'conflict'}).Count 5
Assert-State $state['PersonalAI-FeedbackSync'] 'disabled'
Assert-State $script:changes 6
Write-Output 'PASS integrations: read-only, idempotency, manual setup, conflicts, unavailable CIM, timezone and backup gates'
