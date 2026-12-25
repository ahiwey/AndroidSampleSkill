# Source lives in a separate private project. Check and open never contact GitHub.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Root,
    [Parameter(Mandatory=$true)][string]$Python,
    [ValidateSet('Check','Apply','Open','Today','History','Tasks')][string]$Action='Check',
    [string]$Vendor='',
    [string]$SourceDir=''
)
$ErrorActionPreference='Stop'
$setup=Join-Path $PSScriptRoot 'assistant-setup.ps1'
$lock=Join-Path $PSScriptRoot 'assistant-release.json'
$release=Get-Content -LiteralPath $lock -Raw -Encoding UTF8 | ConvertFrom-Json
$options=@{Root=$Root;Python=$Python;Action=$Action;Vendor=$Vendor}
function Test-SourceHashes($Files) {
    $expected=@($release.files.PSObject.Properties)
    if (@($Files.PSObject.Properties).Count -ne $expected.Count -or $expected.Count -lt 1) {return $false}
    foreach ($file in $expected) {
        $value=$Files.PSObject.Properties[$file.Name]
        if (!$value -or $file.Value -notmatch '^[a-f0-9]{64}$' -or $file.Value -ne $value.Value) {return $false}
    }
    return $true
}
function Test-ReleaseFolder([string]$Dir) {
    $list=[ordered]@{}
    foreach ($file in (Get-ChildItem -LiteralPath $Dir -Force -File)) {
        if ($file.Name -notlike '*.cs' -and $file.Name -notin 'app.ico','app.manifest') {continue}
        if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) {return $false}
        $list[$file.Name]=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
    }
    return (Test-SourceHashes ([pscustomobject]$list))
}
function Read-AssistantPackage {
    $exe=Join-Path $Root 'Assistant\PersonalAI.exe'
    if (Test-Path -LiteralPath $exe -PathType Leaf) {
        $hash=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
        $record=Join-Path $Root "Assistant\install-$hash.json"
        if (!(Test-Path -LiteralPath $record -PathType Leaf)) {throw 'conflict_binary'}
        $installed=Get-Content -LiteralPath $record -Raw -Encoding UTF8|ConvertFrom-Json
        if (!(Test-SourceHashes $installed.sources)) {throw 'conflict_version'}
    } elseif ($Action -eq 'Apply') {
        $bundled=Join-Path (Split-Path -Parent $PSScriptRoot) 'assets\assistant'
        if ($SourceDir) {$build=$SourceDir}
        elseif (Test-Path -LiteralPath $bundled -PathType Container) {$build=$bundled}
        else {
            $probe=& $setup -Root $Root -Python $Python -Vendor $Vendor -Action Check|ConvertFrom-Json
            if ($probe.reason -ne 'sources_missing') {return $probe}
            $sourceResult=& $Python -I -B -X utf8 "$PSScriptRoot\fetch_assistant.py" $Root
            if ($LASTEXITCODE -ne 0) {throw 'assistant_source_unavailable'}
            $build=($sourceResult|ConvertFrom-Json).directory
        }
        if (!$build -or !(Test-ReleaseFolder $build)) {throw 'conflict_source_hash'}
        $options.SourceDir=$build
    }
    return (& $setup @options | ConvertFrom-Json)
}
try {$answer=Read-AssistantPackage}
catch {
    $reason=if ($_.Exception.Message -match '^[a-z_]+$') {$_.Exception.Message} else {'assistant_check_failed'}
    $answer=[pscustomobject]@{status=if ($reason -like 'conflict*') {'conflict'} else {'attention'};reason=$reason;running=$false}
}
$answer | Add-Member -NotePropertyName release -NotePropertyValue $release.version
$answer | ConvertTo-Json -Compress -Depth 7
