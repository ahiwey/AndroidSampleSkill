# No real user shortcuts or processes. All compiler output and COM shortcut targets are isolated.
[CmdletBinding()]
param([switch]$UseBundledSources,[string]$SourceDir='')
$ErrorActionPreference='Stop'
$repo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
if (!(Test-Path -LiteralPath (Join-Path $repo '.git'))) {throw 'Run the test from the project checkout.'}
$area=Join-Path $repo ('testdocs\'+(Get-Date -Format yyyy-MM-dd)+'-knowledge-assistant')
$test=Join-Path $area ('installer-'+[Guid]::NewGuid().ToString('N').Substring(0,10))
if (Test-Path -LiteralPath $test) {throw 'Expected unique test folder.'}
$src=Join-Path $repo 'skills\personal-ai-knowledge'
$script:folderMap=@{desktop="$test\desk";menu="$test\menu";startup="$test\startup"}
$homePath="$test\User Space"
$fakePython="$test\python.exe"
$media="$test\vendor"
$bundle="$test\skill\assets\assistant"
$setup="$test\skill\scripts\assistant-setup.ps1"
$oldTmp=$env:TMP
$oldTemp=$env:TEMP
foreach ($path in @($homePath,$media,$bundle,"$test\skill\scripts","$test\tmp")) {
    [void][IO.Directory]::CreateDirectory($path)
}
$env:TMP=$env:TEMP="$test\tmp"
try {
    [IO.File]::WriteAllBytes($fakePython,[byte[]]@(0))
    [IO.File]::Copy("$src\scripts\assistant-setup.ps1",$setup)
    if ($UseBundledSources -or $SourceDir) {
        if (!$SourceDir) {$SourceDir="$src\assets\assistant"}
        foreach ($file in (Get-ChildItem -LiteralPath $SourceDir -File)) {
            if ($file.Extension -ne '.cs' -and $file.Name -notin 'app.ico','app.manifest') {continue}
            [IO.File]::Copy($file.FullName,(Join-Path $bundle $file.Name))
        }
    } else {
        [IO.File]::WriteAllText("$bundle\Main.cs",'using System; using System.Windows.Forms; static class Test { [STAThread] public static void Main() {} }')
    }
    . $setup -Root $homePath -Python $fakePython
    $script:fakeRunning=$false
    $script:requests=@()
    $script:override=''
    function Get-AssistantFolders {return $script:folderMap}
    function Test-AssistantRunning {return $script:fakeRunning}
    function Start-AssistantProcess([string]$Exe,[string]$Flag) {
        if ($Exe -ne "$homePath\Assistant\PersonalAI.exe") {throw 'unexpected_exe'}
        $script:requests+=$Flag
        $script:fakeRunning=$true
    }
    function Assert-Assistant([bool]$Condition,[string]$Message) {
        if (!$Condition) {throw "Test failed: $Message"}
    }
    function Invoke-Fixture([string]$Mode,[string]$Expect,[string]$VendorDir=$media) {
        $state=Invoke-AssistantSetup $homePath $fakePython $Mode $VendorDir $script:override
        if ($state.status -ne $Expect) {
            throw "Expected $Expect on $Mode, got $($state.status), reason $($state.reason)"
        }
        return $state
    }
    $missing=Invoke-Fixture Check missing
    Assert-Assistant ($missing.missing.Count -eq 5 -and !(Test-Path -LiteralPath "$homePath\Assistant")) 'read-only check'
    [void](Invoke-Fixture Today missing)
    Assert-Assistant ($script:requests.Count -eq 0) 'no activation without install'
    [void][IO.Directory]::CreateDirectory($script:folderMap.desktop)
    [IO.File]::WriteAllText($missing.links.desktop,'existing unrelated link')
    [void](Invoke-Fixture Apply conflict)
    Assert-Assistant (![IO.File]::Exists($missing.exe) -and [IO.File]::ReadAllText($missing.links.desktop) -eq 'existing unrelated link') 'preflight conflict'
    [IO.File]::Move($missing.links.desktop,"$test\prior.lnk")
    [IO.File]::WriteAllText("$bundle\Broken.cs",'This is a deliberately broken isolated fixture.')
    $bad=Invoke-Fixture Apply error
    Assert-Assistant ($bad.reason -like 'compile_failed*' -and ![IO.File]::Exists($missing.exe) -and !$script:requests.Count) 'failed compile must not activate'
    [IO.File]::Move("$bundle\Broken.cs","$test\bad.cs.txt")
    $initial=Invoke-Fixture Apply installed
    Assert-Assistant ($initial.desktop -and $initial.menu -and $initial.startup -and $initial.running -and !$initial.missing.Count) 'installed state'
    $bytes=[IO.File]::ReadAllBytes($initial.exe)
    $pe=[BitConverter]::ToInt32($bytes,60)
    Assert-Assistant ([BitConverter]::ToUInt16($bytes,$pe+4) -eq 0x8664 -and
        [BitConverter]::ToUInt16($bytes,$pe+92) -eq 2) 'x64 Windows GUI executable'
    Assert-Assistant ((Test-AssistantLink $initial.links.desktop $initial.exe '--today') -and
        (Test-AssistantLink $initial.links.startup $initial.exe '--tray') -and
        (Test-AssistantLink $initial.links.menu $initial.exe '--open')) 'shortcut commands'
    $dir=Split-Path -Parent $initial.exe
    $config="$dir\config.json"
    $cfg=[IO.File]::ReadAllText($config) | ConvertFrom-Json
    Assert-Assistant ($cfg.skill -eq "$test\skill" -and $cfg.python -eq $fakePython -and $cfg.vendor -eq $media) 'config paths'
    $times=@{}
    foreach ($file in (@($initial.exe,$config)+@($initial.links.Values))) {$times[$file]=[IO.File]::GetLastWriteTimeUtc($file)}
    [void](Invoke-Fixture Apply linked)
    [void](Invoke-Fixture Check linked)
    foreach ($file in $times.Keys) {Assert-Assistant ($times[$file] -eq [IO.File]::GetLastWriteTimeUtc($file)) 'idempotency'}
    foreach ($mode in @('Open','Today','History','Tasks')) {[void](Invoke-Fixture $mode linked)}
    Assert-Assistant (($script:requests -join ',') -eq '--tray,--open,--today,--history,--tasks') 'activation flags'
    $saved=Join-Path $test 'exported-build-inputs'
    if (!$bundle.StartsWith($test+'\') -or !$saved.StartsWith($test+'\')) {throw 'test directory only'}
    [IO.Directory]::Move($bundle,$saved)
    [void](Invoke-Fixture Check linked)
    [void](Invoke-Fixture Apply linked)
    [IO.File]::Move($initial.links.startup,"$test\prev-startup.lnk")
    [void](Invoke-Fixture Check missing)
    [void](Invoke-Fixture Apply installed)
    Assert-Assistant ([IO.File]::GetLastWriteTimeUtc($initial.exe) -eq $times[$initial.exe]) 'missing link should not rebuild'
    [IO.File]::Move($config,"$test\prev-config.json")
    [void](Invoke-Fixture Apply installed)
    [void](Invoke-Fixture Apply conflict '')
    [IO.File]::Move($initial.exe,"$test\prev.exe")
    $script:fakeRunning=$false
    $sourceMissing=Invoke-Fixture Apply missing
    Assert-Assistant ($sourceMissing.reason -eq 'sources_missing') 'unavailable build inputs'
    $script:override=$saved
    [void](Invoke-Fixture Apply installed)
    [void](Invoke-Fixture Check linked)
    $script:fakeRunning=$false
    $count=$script:requests.Count
    [IO.File]::WriteAllText("$saved\VersionChange.cs",'// changed source set')
    [void](Invoke-Fixture Apply conflict)
    [IO.File]::Move("$saved\VersionChange.cs","$test\version-check.txt")
    [IO.File]::AppendAllText($config,' unexpected')
    [void](Invoke-Fixture Apply conflict)
    [IO.File]::Move($config,"$test\bad-config.json")
    [IO.File]::Move("$test\prev-config.json",$config)
    [IO.File]::AppendAllText($initial.exe,' altered')
    [void](Invoke-Fixture Apply conflict)
    [void](Invoke-Fixture Open conflict)
    Assert-Assistant ($count -eq $script:requests.Count) 'do not launch altered installation'
    Write-Output "PASS assistant setup; PowerShell $($PSVersionTable.PSVersion); bundled=$UseBundledSources; folder=$test"
} finally {
    $env:TMP=$oldTmp
    $env:TEMP=$oldTemp
}
