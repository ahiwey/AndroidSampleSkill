[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Root,
    [Parameter(Mandatory=$true)][string]$Python,
    [ValidateSet('Check','Apply','Open','Today','History','Tasks')][string]$Action='Check',
    [string]$Vendor='',
    [string]$SourceDir=''
)

# Only this user's known folders. Existing files are never opened for writing.
function Get-AssistantFolders {
    $how=[Environment+SpecialFolderOption]::DoNotVerify
    return @{
        desktop=[Environment]::GetFolderPath('DesktopDirectory',$how)
        menu=[Environment]::GetFolderPath('Programs',$how)
        startup=[Environment]::GetFolderPath('Startup',$how)
    }
}
function Resolve-AssistantPath([string]$Name) {
    if ($Name -notmatch '^[A-Za-z]:[\\/]' -or $Name -match '(^|[\\/])\.\.([\\/]|$)' -or $Name.Substring(2).Contains(':')) {throw 'unsafe_path'}
    $full=[IO.Path]::GetFullPath($Name).TrimEnd('\')
    if ($full.Length -lt 4 -or [IO.DriveInfo]::new($full.Substring(0,3)).DriveType -notin 'Fixed','Removable') {throw 'unsafe_path'}
    for ($part=$full; $part; $part=[IO.Path]::GetDirectoryName($part)) {
        $item=Get-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'linked_path'}
    }
    return $full
}
function Get-AssistantHash([string]$File) {
    return (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
}
function Get-AssistantSources([string]$Skill,[string]$BuildDir) {
    if (!$BuildDir) {$BuildDir=Join-Path $Skill 'assets\assistant'}
    $folder=Resolve-AssistantPath $BuildDir
    if (![IO.Directory]::Exists($folder)) {return $null}
    $files=@(Get-ChildItem -LiteralPath $folder -File -Filter '*.cs' | Sort-Object Name)
    if (!$files.Count) {return $null}
    foreach ($name in @('app.ico','app.manifest')) {
        $file=Join-Path $folder $name
        if ([IO.File]::Exists($file)) {$files+=(Get-Item -LiteralPath $file)}
    }
    $hashes=[ordered]@{}
    foreach ($item in $files) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'linked_path'}
        $hashes[$item.Name]=Get-AssistantHash $item.FullName
    }
    return @{folder=$folder;hashes=$hashes;files=$files}
}
function New-AssistantExecutable($Sources,[string]$OutputFile) {
    $compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    if (![IO.File]::Exists($compiler)) {throw 'compiler_missing'}
    $opts=@('/nologo','/noconfig','/target:winexe','/platform:x64','/codepage:65001','/optimize+',"/out:$OutputFile")
    foreach ($assembly in @('System','System.Core','System.Drawing','System.Windows.Forms','System.Web.Extensions','Microsoft.CSharp')) {
        $opts+="/reference:$assembly.dll"
    }
    foreach ($file in $Sources.files) {
        if ($file.Name -eq 'app.ico') {$opts+='/win32icon:'+$file.FullName}
        elseif ($file.Name -eq 'app.manifest') {$opts+='/win32manifest:'+$file.FullName}
        else {$opts+=$file.FullName}
    }
    $log=& $compiler @opts 2>&1
    if ($LASTEXITCODE -ne 0 -or ![IO.File]::Exists($OutputFile)) {
        $errorsFound=@([regex]::Matches(($log -join ' '),'\bCS\d{4}\b') | ForEach-Object {$_.Value} | Select-Object -Unique -First 5)
        if ($errorsFound.Count) {throw ('compile_failed_'+($errorsFound -join '_'))}
        throw 'compile_failed'
    }
}
function Test-AssistantRunning([string]$Exe) {
    $session=[Diagnostics.Process]::GetCurrentProcess().SessionId
    foreach ($process in [Diagnostics.Process]::GetProcessesByName('PersonalAI')) {
        try {
            if ($process.SessionId -eq $session -and $process.MainModule.FileName -eq $Exe -and !$process.HasExited) {return $true}
        } catch {} finally {$process.Dispose()}
    }
    return $false
}
function Start-AssistantProcess([string]$Exe,[string]$Flag) {
    # A second instance only relays the command. Wait for its acknowledgment.
    $relay=Test-AssistantRunning $Exe
    $proc=Start-Process -FilePath $Exe -ArgumentList $Flag -WindowStyle Hidden -WorkingDirectory (Split-Path -Parent $Exe) -PassThru -ErrorAction Stop
    try {
        $timeout=if ($relay) {6000} else {650}
        $exited=$proc.WaitForExit($timeout)
        if ($exited -and $proc.ExitCode -ne 0) {throw 'launch_failed'}
        if ($relay -and !$exited) {throw 'relay_timeout'}
        for ($i=0;$i -lt 20;$i++) {
            if (Test-AssistantRunning $Exe) {return}
            Start-Sleep -Milliseconds 150
        }
        throw 'not_running'
    } finally {$proc.Dispose()}
}
function Test-AssistantLink([string]$Path,[string]$Exe,[string]$Flag) {
    if (![IO.File]::Exists($Path)) {return $false}
    $shell=New-Object -ComObject WScript.Shell
    try {
        $link=$shell.CreateShortcut($Path)
        return ($link.TargetPath -eq $Exe -and $link.Arguments -ceq $Flag -and
            (!$link.WorkingDirectory -or $link.WorkingDirectory -eq (Split-Path -Parent $Exe)))
    } finally {
        if ($link) {[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($link)}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
    }
}
function New-AssistantLink([string]$Path,[string]$Exe,[string]$Flag) {
    $parent=Split-Path -Parent $Path
    if (![IO.Directory]::Exists($parent)) {[void][IO.Directory]::CreateDirectory($parent)}
    $temp=Join-Path $parent ('.'+[Guid]::NewGuid().ToString('N')+'.lnk')
    try {
        $shell=New-Object -ComObject WScript.Shell
        try {
            $link=$shell.CreateShortcut($temp)
            $link.TargetPath=$Exe
            $link.Arguments=$Flag
            $link.WorkingDirectory=Split-Path -Parent $Exe
            $link.IconLocation="$Exe,0"
            $link.Save()
        } finally {
            if ($link) {[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($link)}
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
        }
        if (!(Test-AssistantLink $temp $Exe $Flag)) {throw 'shortcut_failed'}
        [IO.File]::Move($temp,$Path)
    } finally {
        if ([IO.File]::Exists($temp)) {[IO.File]::Delete($temp)}
    }
}
function Install-AssistantFiles($Plan) {
    # Stage the complete application before creating any startup or desktop link.
    $scratch=Join-Path $Plan.root ('.assistant-'+[Guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $scratch -ErrorAction Stop)
    $exe=Join-Path $scratch 'PersonalAI.exe'
    $cfg=Join-Path $scratch 'config.json'
    $receipt=Join-Path $scratch 'receipt.json'
    try {
        if ($Plan.needExe) {
            New-AssistantExecutable $Plan.sources $exe
            $hash=Get-AssistantHash $exe
            $record=[ordered]@{version=1;sha256=$hash;config=$Plan.json;sources=$Plan.sources.hashes}
            [IO.File]::WriteAllText($receipt,($record | ConvertTo-Json -Depth 5 -Compress))
        }
        if ($Plan.needConfig) {[IO.File]::WriteAllText($cfg,$Plan.json)}
        if (![IO.Directory]::Exists($Plan.dir)) {[void][IO.Directory]::CreateDirectory($Plan.dir)}
        if ($Plan.needExe) {
            # Framework csc can emit different hashes on a rebuild. Retain previous receipts.
            $dest=Join-Path $Plan.dir "install-$hash.json"
            if (![IO.File]::Exists($dest)) {[IO.File]::Move($receipt,$dest)}
        }
        if ($Plan.needConfig) {[IO.File]::Move($cfg,$Plan.config)}
        if ($Plan.needExe) {[IO.File]::Move($exe,$Plan.exe)}
    } finally {
        foreach ($name in @($exe,$cfg,$receipt)) {
            if ([IO.File]::Exists($name)) {[IO.File]::Delete($name)}
        }
        [IO.Directory]::Delete($scratch,$false)
    }
}
function Test-AssistantRecord($Plan,[string]$Path) {
    try {
        $record=[IO.File]::ReadAllText($Path) | ConvertFrom-Json
        if ($record.version -ne 1 -or $record.sha256 -notmatch '^[A-F0-9]{64}$' -or
            [IO.Path]::GetFileName($Path) -ne ('install-'+$record.sha256+'.json') -or
            $record.config -ne $Plan.json -or !@($record.sources.PSObject.Properties | Where-Object Name -like '*.cs').Count) {return $false}
        # The installed binary and its receipt remain usable without the optional build sources.
        if (!$Plan.sources) {return $true}
        if (@($record.sources.PSObject.Properties).Count -ne $Plan.sources.hashes.Count) {return $false}
        foreach ($name in $Plan.sources.hashes.Keys) {
            if ($record.sources.PSObject.Properties[$name].Value -ne $Plan.sources.hashes[$name]) {return $false}
        }
        return $true
    } catch {return $false}
}
function Invoke-AssistantSetup([string]$HomeDir,[string]$Interpreter,[string]$Mode,[string]$MediaDir,[string]$BuildDir='') {
    $ErrorActionPreference='Stop'
    $result=[ordered]@{status='error';exe='';startup=$false;desktop=$false;menu=$false;running=$false;links=[ordered]@{};missing=@();reason=''}
    try {
        $homeDir=Resolve-AssistantPath $HomeDir
        $skill=Resolve-AssistantPath (Split-Path -Parent $PSScriptRoot)
        $pythonPath=Resolve-AssistantPath $Interpreter
        if ($MediaDir) {$MediaDir=Resolve-AssistantPath $MediaDir}
        $dir=Resolve-AssistantPath (Join-Path $HomeDir 'Assistant')
        $exe=Resolve-AssistantPath (Join-Path $dir 'PersonalAI.exe')
        $config=Resolve-AssistantPath (Join-Path $dir 'config.json')
        $result.exe=$exe
        $result.running=Test-AssistantRunning $exe
        $folders=Get-AssistantFolders
        $flags=[ordered]@{desktop='--today';menu='--open';startup='--tray'}
        foreach ($key in $flags.Keys) {
            $name=if ($key -eq 'desktop') {'今日阅读.lnk'} else {'个人知识助手.lnk'}
            $result.links[$key]=Resolve-AssistantPath (Join-Path $folders[$key] $name)
        }
        if (![IO.Directory]::Exists($HomeDir) -or ![IO.File]::Exists($pythonPath) -or ($MediaDir -and ![IO.Directory]::Exists($MediaDir))) {
            $result.status='missing';$result.reason='runtime_missing';return $result
        }
        $json=([ordered]@{python=$pythonPath;skill=$skill;vendor=$MediaDir} | ConvertTo-Json -Compress)
        $plan=@{root=$HomeDir;dir=$dir;exe=$exe;config=$config;sources=(Get-AssistantSources $skill $BuildDir);json=$json
            needExe=![IO.File]::Exists($exe);needConfig=![IO.File]::Exists($config)}
        if ([IO.File]::Exists($dir) -or [IO.Directory]::Exists($exe) -or [IO.Directory]::Exists($config)) {throw 'conflict_layout'}
        if ([IO.Directory]::Exists($dir)) {
            foreach ($item in (Get-ChildItem -LiteralPath $dir -Force)) {
                if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.Name -match '\.(dll|exe\.config|exe\.local|exe\.manifest)$') {throw 'conflict_layout'}
                if ($item.Name -like 'install-*.json' -and !(Test-AssistantRecord $plan $item.FullName)) {throw 'conflict_receipt'}
            }
        }
        if ($plan.needExe) {$result.missing+='exe'}
        else {
            $hash=Get-AssistantHash $exe
            if (![IO.File]::Exists((Join-Path $dir "install-$hash.json"))) {throw 'conflict_binary'}
        }
        if ($plan.needConfig) {$result.missing+='config'}
        elseif ([IO.File]::ReadAllText($config) -cne $json) {throw 'conflict_config'}
        foreach ($key in $flags.Keys) {
            $path=$result.links[$key]
            if (Test-Path -LiteralPath $path) {
                try {$result[$key]=Test-AssistantLink $path $exe $flags[$key]}
                catch {throw "conflict_$key"}
                if (!$result[$key]) {throw "conflict_$key"}
            } else {$result.missing+=$key}
        }
        if ($plan.needExe -and !$plan.sources) {
            $result.status='missing';$result.reason='sources_missing';$result.missing+='sources'
            return $result
        }
        if ($result.missing.Count -and $Mode -ne 'Apply') {$result.status='missing';return $result}
        if ($Mode -eq 'Apply' -and $result.missing.Count) {
            if ($plan.needExe -or $plan.needConfig) {Install-AssistantFiles $plan}
            foreach ($key in $flags.Keys) {
                if (!$result[$key]) {New-AssistantLink $result.links[$key] $exe $flags[$key]}
            }
            $verified=Invoke-AssistantSetup $HomeDir $pythonPath 'Check' $MediaDir $BuildDir
            if ($verified.status -ne 'linked') {return $verified}
            $result=$verified
            $result.status='installed'
        } else {$result.status='linked'}
        if ($Mode -eq 'Check' -or ($Mode -eq 'Apply' -and $result.running)) {return $result}
        $requests=@{Apply='--tray';Open='--open';Today='--today';History='--history';Tasks='--tasks'}
        Start-AssistantProcess $exe $requests[$Mode]
        $result.running=Test-AssistantRunning $exe
        if (!$result.running) {throw 'not_running'}
    } catch {
        $why=$_.Exception.Message
        $result.status=if ($why -match '^(conflict_|unsafe_path|linked_path)') {'conflict'} else {'error'}
        $result.reason=if ($why -match '^[a-z0-9_]{1,96}$') {$why} else {'setup_failed'}
    }
    return $result
}
if ($MyInvocation.InvocationName -ne '.') {
    Invoke-AssistantSetup $Root $Python $Action $Vendor $SourceDir | ConvertTo-Json -Depth 6 -Compress
}
