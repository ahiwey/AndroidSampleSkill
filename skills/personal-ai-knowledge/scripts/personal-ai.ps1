# Single entry point. The binding records only an absolute local path.
[CmdletBinding()]
param(
    [ValidateSet('Check','Apply','Open','Today','History','Tasks','Status','Article','Image','Video','Collect','Update','Audit','Feedback','Backup','ConfigureBackup')]
    [string]$Action='Check',
    [string]$Root,
    [string]$AssistantSource,
    [string]$FromRestore,
    [string]$Python,
    [string]$Repository,
    [string]$Restic
)
$ErrorActionPreference='Stop'
$binding=Join-Path $env:LOCALAPPDATA 'PersonalAI\knowledge-root.json'
$here=$PSScriptRoot
$entry=Join-Path $here 'knowledge.py'
$assets=[IO.Path]::GetFullPath((Join-Path $here '..\assets\runtime\System'))

function Assert-LocalPath([string]$Name) {
    if ($Name -notmatch '^[a-zA-Z]:[\\/]' -or $Name -match '(^|[\\/])\.\.([\\/]|$)' -or $Name.Length -le 3) {throw 'Choose a dedicated local folder.'}
    $dir=[IO.Path]::GetFullPath($Name)
    if ([IO.DriveInfo]::new($dir.Substring(0,3)).DriveType -notin 'Fixed','Removable') {throw 'Local disk required.'}
    while ($dir) {
        if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Linked path refused.'}
        $dir=[IO.Path]::GetDirectoryName($dir)
    }
}
function New-PrivateDirectory([string]$Path) {
    Assert-LocalPath $Path
    if (Test-Path -LiteralPath $Path) {throw 'New private directory required.'}
    $null=New-Item -ItemType Directory -Path $Path
    $security=Get-Acl -LiteralPath $Path
    $security.SetAccessRuleProtection($true,$false)
    $id=[Security.Principal.WindowsIdentity]::GetCurrent().User
    $rule=[Security.AccessControl.FileSystemAccessRule]::new($id,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
    $security.SetAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $security
}
function Read-Entry([string]$Name) {
    $opts=@('-B','-E','-s','-X','utf8',$entry,$Name,'--root',$Root)
    if ($deps.vendor) {$opts+=@('--vendor',$deps.vendor)}
    if ($Name -in 'CheckBackup','ConfigureBackup') {$opts+=@('--repository',$Repository,'--restic',$Restic)}
    $exe=$deps.python
    $out=& $exe @opts
    if ($LASTEXITCODE -ne 0) {throw ($out -join ' ')}
    return ($out | ConvertFrom-Json)
}
function Write-Result($Value) {
    $Value | ConvertTo-Json -Compress -Depth 8
}
Assert-LocalPath $binding
$known=$null
if ([IO.File]::Exists($binding)) {
    $known=([IO.File]::ReadAllText($binding) | ConvertFrom-Json).root
    Assert-LocalPath $known
}
if (!$Root) {
    if ($known) {$Root=$known}
    else {
        $Root=Join-Path $env:USERPROFILE 'PersonalAI'
        if (!(Test-Path -LiteralPath $Root) -and $Action -in 'Apply','Check') {
            $task=Get-ScheduledTask -TaskName 'PersonalAI-MemoryCollect' -ErrorAction SilentlyContinue
            if ($task -and $task.Actions.WorkingDirectory) {
                $detected=Split-Path -Parent $task.Actions.WorkingDirectory
                if (Test-Path -LiteralPath (Join-Path $detected 'System\memory.py')) {$Root=$detected}
            }
        }
    }
}
Assert-LocalPath $Root
$Root=[IO.Path]::GetFullPath($Root).TrimEnd('\')
if ($known -and $known -ne $Root -and $Action -notin 'Status','Check') {throw 'Another root is linked. No changes made.'}
$system=Join-Path $Root 'System'
Assert-LocalPath $system
$application=$Action -in 'Apply','Check'
$openReader=$Action -in 'Open','Today','History','Tasks'
$created=$false
if ($FromRestore) {
    Assert-LocalPath $FromRestore
    if ($Action -ne 'Apply' -or $known -or (Test-Path -LiteralPath $Root) -or
        !(Test-Path -LiteralPath "$FromRestore\BackupManifest.json" -PathType Leaf)) {throw 'Migration needs a verified source, no binding, and a brand-new root.'}
}
if ($Action -eq 'Apply' -and !(Test-Path -LiteralPath $system)) {
    if (Test-Path -LiteralPath $Root) {
        if (@(Get-ChildItem -LiteralPath $Root -Force).Count) {throw 'An existing directory contains unrelated data.'}
        $acl=Get-Acl -LiteralPath $Root
        if (!$acl.AreAccessRulesProtected) {throw 'Choose a new directory so a private ACL can be applied.'}
    } else {New-PrivateDirectory $Root}
    Copy-Item -LiteralPath $assets -Destination $system -Recurse
    $created=$true
}
if ($Action -eq 'Apply' -and !(Test-Path -LiteralPath "$system\reading_writer.py")) {throw 'Existing runtime is incomplete. No repair attempted.'}
$options=@{Root=$Root;Python=$Python;Action='Check';Knowledge=$application;Media=($application -or $openReader -or $Action -in 'Image','Video');Backup=($application -or $Action -in 'ConfigureBackup','Backup')}
$deps=(& "$here\dependencies.ps1" @options | ConvertFrom-Json)
if ($Action -eq 'Apply' -and !$deps.ok) {
    $options.Action='Apply'
    $deps=(& "$here\dependencies.ps1" @options | ConvertFrom-Json)
}
if (!$deps.python -or !(Test-Path -LiteralPath $system)) {
    Write-Result ([ordered]@{root=$Root;status='unconfigured';dependencies=$deps})
    return
}
if ($FromRestore) {
    if (!$created) {throw 'Expected a newly installed data root.'}
    $exe=$deps.python
    & $exe -B -E -s -X utf8 "$here\migrate.py" --source $FromRestore --root $Root
    if ($LASTEXITCODE -ne 0) {throw 'Migration stopped. Keep both folders intact. No tasks registered.'}
}
$info=Read-Entry Status
if ($openReader) {
    if ($known -ne $Root) {throw 'Please apply the current user binding before opening the assistant.'}
    & "$here\assistant-package.ps1" -Root $Root -Action $Action -Python $deps.python -Vendor $deps.vendor
    return
}
if ($application) {
    if ($Action -eq 'Apply' -and ($created -or $info.missing.Count)) {
        $info=Read-Entry Initialize
    }
    $integrations=(& "$here\integrations.ps1" -Action $Action -Root $Root -Python $deps.python | ConvertFrom-Json)
    $states=@($integrations.obsidian,$integrations.vault,$integrations.chrome,$integrations.extension,$integrations.native_host)
    $states+=@($integrations.tasks.PSObject.Properties.Value)
    $blocked=@($states | Where-Object {$_ -notin 'linked','installed'})
    if ($Action -eq 'Apply' -and !$known -and !$info.missing.Count -and 'conflict' -notin $states) {
        $dir=Split-Path -Parent $binding
        if (!(Test-Path -LiteralPath $dir)) {New-PrivateDirectory $dir}
        $data=[Text.Encoding]::UTF8.GetBytes((@{root=$Root} | ConvertTo-Json -Compress))
        $file=[IO.File]::Open($binding,'CreateNew','Write','None')
        try {$file.Write($data,0,$data.Length)} finally {$file.Dispose()}
        $known=$Root
    }
    $state='linked'
    $assistant=[pscustomobject]@{status='unbound'}
    if ($known -eq $Root -and !$info.missing.Count) {
        $assistant=(& "$here\assistant-package.ps1" -Root $Root -Action $Action -Python $deps.python -Vendor $deps.vendor -SourceDir $AssistantSource | ConvertFrom-Json)
    }
    if ($created) {$state='installed'}
    if (!$deps.ok -or $blocked.Count -or $info.missing.Count -or !$info.writer -or !$info.backup_configured) {$state='attention'}
    if ($assistant.status -notin 'linked','installed' -or !$assistant.running) {$state='attention'}
    Write-Result ([ordered]@{status=$state;root=$Root;bound=($known -eq $Root);runtime=$info;dependencies=$deps;integrations=$integrations;assistant=$assistant})
    return
}
if ($Action -eq 'Status') {Write-Result $info;return}
if ($info.missing.Count) {throw 'Run Apply before using this workspace.'}
if ($Action -eq 'ConfigureBackup') {
    if ($info.backup_configured -or $info.runtime -ne 'portable') {throw 'Existing backup configuration left untouched.'}
    if ($deps.backup -ne 'ready' -or !$Repository -or !$Restic) {throw 'Backup tools and both explicit destinations are required.'}
    Assert-LocalPath $Restic
    $kit=Join-Path $env:USERPROFILE 'PersonalAI-Recovery'
    if ((Test-Path -LiteralPath $kit) -or (Test-Path -LiteralPath $Restic) -or (Test-Path -LiteralPath "$Root\BackupState") -or (Test-Path -LiteralPath "$system\backup-target.json")) {throw 'Backup target or kit already exists.'}
    $null=Read-Entry CheckBackup
    New-PrivateDirectory $kit
    New-PrivateDirectory "$Root\BackupState"
    Write-Result (Read-Entry ConfigureBackup)
    return
}
if ($Action -in 'Article','Image','Video') {
    Write-Result (Read-Entry $Action)
    return
}
$commands=@{Collect=@('memory.py','collect');Update=@('wiki.py','update');Audit=@('wiki.py','audit');Feedback=@('reading.py','feedback');Backup=@('personal_backup.py','trial')}
if ($Action -eq 'Backup' -and (!$info.backup_configured -or $deps.backup -ne 'ready')) {throw 'Backup not configured.'}
$call=$commands[$Action]
$exe=$deps.python
& $exe -B -E -s -X utf8 (Join-Path $system $call[0]) $call[1]
if ($LASTEXITCODE -ne 0) {throw 'Local command did not complete. Check its summary.'}
