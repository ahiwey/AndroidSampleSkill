[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Root,
    [Parameter(Mandatory=$true)][string]$Python,
    [ValidateSet('Check','Apply')][string]$Action='Check'
)

# Portable Windows bindings. A non-empty, different binding is never replaced.
function Test-PersonalAIProgram([string]$Name) {
    $suffix = if ($Name -eq 'Chrome') { 'Google\Chrome\Application\chrome.exe' } else { 'Obsidian\Obsidian.exe' }
    $leaf = [IO.Path]::GetFileName($suffix)
    foreach ($directory in @($env:LOCALAPPDATA, (Join-Path $env:LOCALAPPDATA 'Programs'), $env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($directory -and (Test-Path -LiteralPath (Join-Path $directory $suffix) -PathType Leaf)) {return $true}
    }
    foreach ($key in @('HKCU:', 'HKLM:')) {
        $entry = Get-Item -LiteralPath "$key\Software\Microsoft\Windows\CurrentVersion\App Paths\$leaf" -ErrorAction SilentlyContinue
        if ($entry -and (Test-Path -LiteralPath ([string]$entry.GetValue('')).Trim('"') -PathType Leaf)) {return $true}
    }
    return $false
}
function Connect-PersonalAIProgram([string]$Name,[bool]$Write) {
    if (Test-PersonalAIProgram $Name) {return 'linked'}
    if (-not $Write) {return 'missing'}
    $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
    if (-not [IO.File]::Exists($winget)) {return 'manual'}
    $pkg = if ($Name -eq 'Chrome') {'Google.Chrome'} else {'Obsidian.Obsidian'}
    try {
        $opts = @('install','--id',$pkg,'--exact','--source','winget','--silent','--disable-interactivity',
                  '--no-upgrade','--accept-source-agreements','--accept-package-agreements')
        if ($Name -eq 'Obsidian') {$opts+=@('--scope','user')}
        & $winget @opts *> $null
        if (Test-PersonalAIProgram $Name) {return 'installed'}
    } catch {}
    return 'manual'
}
function Read-PersonalAIIntegration([string]$HomeDir,[string]$Exe) {
    $probe = Join-Path $PSScriptRoot 'integrations_probe.py'
    $summary = & $Exe -I -B -X utf8 $probe $HomeDir
    if ($LASTEXITCODE -ne 0) {throw 'Integration probe failed'}
    return ($summary | ConvertFrom-Json)
}
function Get-PersonalAIPlan {
    @(
        @{Name='PersonalAI-MemoryCollect';File='memory.py';Mode='collect';Kind='collect';Limit=10}
        @{Name='PersonalAI-MemoryProcess';File='wiki.py';Mode='update';Kind='daily';At='09:00';Limit=120}
        @{Name='PersonalAI-WikiMaintenance';File='wiki.py';Mode='audit';Kind='weekly';At='17:00';Mask=1;Days=@('Sunday');Limit=120}
        @{Name='PersonalAI-DailyBlindspot';File='reading.py';Mode='daily';Kind='daily';At='10:00';Retry=20;Limit=120}
        @{Name='PersonalAI-FeedbackSync';File='reading.py';Mode='feedback';Kind='feedback';Limit=5}
        @{Name='PersonalAI-PersonalBackup';File='personal_backup.py';Mode='scheduled';Kind='weekly';At='18:00';Mask=42;Days=@('Monday','Wednesday','Friday');Retry=25;Limit=180}
    )
}
function Test-PersonalAIIdentity([string]$Id) {
    $current = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($Id -in @($current.Name,$current.User.Value)) {return $true}
    if (-not $Id) {return $false}
    try {return [Security.Principal.NTAccount]::new($Id).Translate([Security.Principal.SecurityIdentifier]).Value -eq $current.User.Value}
    catch {return $false}
}
function Get-PersonalAIArguments($Plan,[string]$SystemDir) {
    return ('-B -E -s -X utf8 "' + (Join-Path $SystemDir $Plan.File) + '" ' + $Plan.Mode)
}
function Test-PersonalAITask($Task,$Plan,[string]$SystemDir,[string]$Runner) {
    if ($Task.TaskPath -ne '\' -or @($Task.Actions).Count -ne 1 -or
        -not (Test-PersonalAIIdentity $Task.Principal.UserId) -or
        [string]$Task.Principal.LogonType -ne 'Interactive' -or [string]$Task.Principal.RunLevel -ne 'Limited') {return $false}
    $run = $Task.Actions[0]
    if ($run.Execute -ne $Runner -or $run.Arguments -cne (Get-PersonalAIArguments $Plan $SystemDir) -or $run.WorkingDirectory -ne $SystemDir) {return $false}
    $all = @($Task.Triggers)
    foreach ($trigger in $all) {
        if (-not $trigger.Enabled -or $trigger.EndBoundary -or $trigger.Repetition.Duration) {return $false}
    }
    if ($Plan.Kind -eq 'collect') {
        $logon = @($all | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' })
        if ($all.Count -ne 2 -or $logon.Count -ne 1 -or -not (Test-PersonalAIIdentity $logon[0].UserId)) {return $false}
        $all = @($all | Where-Object { $_.CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger' })
    }
    if ($all.Count -ne 1) {return $false}
    $t = $all[0]
    $kind = $t.CimClass.CimClassName
    if ($Plan.Kind -eq 'collect') {return $kind -eq 'MSFT_TaskTimeTrigger' -and $t.Repetition.Interval -eq 'PT5M'}
    if (-not $t.StartBoundary) {return $false}
    $start = [DateTimeOffset]::Parse([string]$t.StartBoundary).ToOffset([TimeSpan]::FromHours(8))
    if ($Plan.Kind -eq 'feedback') {
        return $kind -eq 'MSFT_TaskTimeTrigger' -and $t.Repetition.Interval -eq 'PT30M' -and ($start.Minute % 30) -eq 15 -and $start.Second -eq 0
    }
    if ($start.ToString('HH:mm:ss') -ne ($Plan.At + ':00') -or $t.Repetition.Interval) {return $false}
    if ($Plan.Kind -eq 'daily') {return $kind -eq 'MSFT_TaskDailyTrigger' -and $t.DaysInterval -eq 1}
    return $kind -eq 'MSFT_TaskWeeklyTrigger' -and $t.WeeksInterval -eq 1 -and $t.DaysOfWeek -eq $Plan.Mask
}
function Read-PersonalAITasks {
    try {Get-ScheduledTask -TaskName 'PersonalAI-*' -ErrorAction Stop}
    catch {
        if ($_.CategoryInfo.Category -ne 'ObjectNotFound') {throw}
    }
}
function Register-PersonalAITask($Plan,[string]$SystemDir,[string]$Runner) {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $now = Get-Date
    $triggers = switch ($Plan.Kind) {
        'collect' {
            New-ScheduledTaskTrigger -AtLogOn -User $user
            New-ScheduledTaskTrigger -Once -At $now.AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
        }
        'feedback' {
            $start = $now.Date.AddMinutes(15)
            while ($start -le $now) {$start = $start.AddMinutes(30)}
            New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Minutes 30)
        }
        'daily' {New-ScheduledTaskTrigger -Daily -At $Plan.At}
        'weekly' {New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek $Plan.Days -At $Plan.At}
    }
    $options = @{MultipleInstances='IgnoreNew';StartWhenAvailable=$true;DontStopIfGoingOnBatteries=$true;AllowStartIfOnBatteries=$true;ExecutionTimeLimit=(New-TimeSpan -Minutes $Plan.Limit)}
    if ($Plan.Retry) {$options.RestartCount=3; $options.RestartInterval=New-TimeSpan -Minutes $Plan.Retry}
    $settings = New-ScheduledTaskSettingsSet @options
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $exec = New-ScheduledTaskAction -Execute $Runner -WorkingDirectory $SystemDir -Argument (Get-PersonalAIArguments $Plan $SystemDir)
    Register-ScheduledTask -TaskPath '\' -TaskName $Plan.Name -Action $exec -Trigger $triggers -Principal $principal -Settings $settings -ErrorAction Stop | Out-Null
}
function Test-PersonalAIBackup([string]$HomeDir,[string]$Exe,[bool]$Verify) {
    foreach ($name in @('System\backup-target.json','BackupState\repository.json','BackupState\scheduler.dpapi','System\backup-tools\restic.exe','System\backup-tools\gitleaks.exe')) {
        if (-not (Test-Path -LiteralPath (Join-Path $HomeDir $name) -PathType Leaf)) {return $false}
    }
    if (-not $Verify) {return $true}
    $code = 'import sys;sys.path.insert(0,sys.argv[1]);import backup_restic as r;from backup_git import guard;r.checked(r.GL);r.validate();guard()'
    & $Exe -I -B -X utf8 -c $code (Join-Path $HomeDir 'System') *> $null
    return $LASTEXITCODE -eq 0
}
function Connect-PersonalAITasks([string]$HomeDir,[string]$Exe,[bool]$Write) {
    $planItems = Get-PersonalAIPlan
    $result = [ordered]@{}
    $systemDir = Join-Path $HomeDir 'System'
    $runner = Join-Path (Split-Path $Exe -Parent) 'pythonw.exe'
    try {$tasks = @(Read-PersonalAITasks)}
    catch {
        foreach ($p in $planItems) {$result[$p.Name]='unavailable'}
        return $result
    }
    foreach ($p in $planItems) {
        try {
            $entries = @($tasks | Where-Object TaskName -eq $p.Name)
            if ($entries.Count -gt 0) {
                if ($entries.Count -ne 1 -or -not (Test-PersonalAITask $entries[0] $p $systemDir $runner)) {$result[$p.Name]='conflict'}
                elseif (-not $entries[0].Settings.Enabled) {$result[$p.Name]='disabled'}
                else {$result[$p.Name]='linked'}
                continue
            }
            if ($p.Mode -eq 'scheduled' -and -not (Test-PersonalAIBackup $HomeDir $Exe $Write)) {$result[$p.Name]='unconfigured';continue}
            if (-not (Test-Path -LiteralPath $runner -PathType Leaf) -or -not (Test-Path -LiteralPath (Join-Path $systemDir $p.File) -PathType Leaf)) {
                $result[$p.Name]='incomplete';continue
            }
            if (-not $Write) {$result[$p.Name]='missing';continue}
            if ((Get-TimeZone).Id -ne 'China Standard Time') {$result[$p.Name]='check_timezone';continue}
            Register-PersonalAITask $p $systemDir $runner
            $created = @(Read-PersonalAITasks | Where-Object TaskName -eq $p.Name)
            if ($created.Count -eq 1 -and (Test-PersonalAITask $created[0] $p $systemDir $runner)) {$result[$p.Name]='installed'}
            else {$result[$p.Name]='conflict'}
        } catch {$result[$p.Name]='unavailable'}
    }
    return $result
}
function Invoke-PersonalAIIntegrations([string]$HomeDir,[string]$Exe,[bool]$Write) {
    if ($HomeDir -notmatch '^[A-Za-z]:[\\/]' -or $Exe -notmatch '^[A-Za-z]:[\\/]' -or
        -not (Test-Path -LiteralPath $Exe -PathType Leaf)) {throw 'Expected absolute local root and Python executable.'}
    $homeDir = [IO.Path]::GetFullPath($homeDir).TrimEnd('\')
    $dir = Join-Path $HomeDir 'System'
    foreach ($folder in @($HomeDir,$dir)) {
        $item = Get-Item -LiteralPath $folder -ErrorAction Stop
        if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Unexpected runtime folder.'}
    }
    $obs = Connect-PersonalAIProgram 'Obsidian' $Write
    $chrome = Connect-PersonalAIProgram 'Chrome' $Write
    $state = Read-PersonalAIIntegration $HomeDir $Exe
    if ($Write -and $obs -in @('linked','installed') -and $state.vault -in @('initialize','missing')) {
        try {
            & $Exe -B -E -s -X utf8 (Join-Path $dir 'init_obsidian.py') *> $null
            $state.vault = (Read-PersonalAIIntegration $HomeDir $Exe).vault
            if ($state.vault -eq 'linked') {$state.vault='installed'}
        } catch {$state.vault='unavailable'}
    }
    if ($Write -and $chrome -in @('linked','installed') -and $state.native_host -eq 'missing' -and $state.extension -notin @('conflict','unavailable')) {
        try {
            & $Exe -B -E -s -X utf8 (Join-Path $dir 'connect_chrome.py') --register *> $null
            $state.native_host = (Read-PersonalAIIntegration $HomeDir $Exe).native_host
            if ($state.native_host -eq 'linked') {$state.native_host='installed'}
        } catch {$state.native_host='unavailable'}
    }
    $guidance = @()
    if ($obs -eq 'manual') {$guidance+='Install Obsidian from https://obsidian.md/download and rerun Apply.'}
    if ($chrome -eq 'manual') {$guidance+='Install Google Chrome from https://www.google.com/chrome/ and rerun Apply.'}
    if ($state.extension -in @('disabled','manual')) {$guidance+='chrome://extensions/ -> Developer mode -> Load unpacked: System\chrome. Enable the matching entry if present.'}
    if ($state.vault -eq 'manual') {$guidance+='Obsidian -> Open folder as vault -> KnowledgeVault.'}
    $tasks=Connect-PersonalAITasks $HomeDir $Exe $Write
    return [ordered]@{obsidian=$obs;chrome=$chrome;vault=$state.vault;extension=$state.extension;native_host=$state.native_host;tasks=$tasks;manual=$guidance}
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference='Stop'
    Invoke-PersonalAIIntegrations $Root $Python ($Action -eq 'Apply') | ConvertTo-Json -Compress -Depth 5
}
