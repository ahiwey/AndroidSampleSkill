# Offline regression tests. No package manager, network, login, or real Apply.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$dependencyScript = [IO.Path]::GetFullPath("$PSScriptRoot\..\scripts\dependencies.ps1")
$manifest = [IO.Path]::GetFullPath("$PSScriptRoot\..\assets\runtime\System\packages\qwen3-8b.json")
$testBase = [IO.Path]::GetFullPath("$PSScriptRoot\..\..\..\testdocs\$(Get-Date -Format yyyy-MM-dd)-knowledge-dependencies")
$work = "$testBase\$([guid]::NewGuid().ToString('N'))"

function Assert-Condition($Value, [string]$Message) {
    if (!$Value) { throw $Message }
}
function Check-Inventory {
    $lines = @(& $dependencyScript -Root $work -Action Check -Knowledge -Media -Backup)
    Assert-Condition ($lines.Count -eq 1) 'Expected one JSON object'
    $lines[0] | ConvertFrom-Json
}

try {
    $first = Check-Inventory
    Assert-Condition (!(Test-Path -LiteralPath $work)) 'Check created a directory'
    Assert-Condition ($first.knowledge -eq 'missing' -and $first.backup -eq 'missing') 'Unexpected empty inventory'
    Assert-Condition ($first.manual -contains 'qwen_missing' -and !$first.ok) 'Missing manual status'
    Assert-Condition ($first.login -eq 'unchecked') 'Login must be left alone'

    [void][IO.Directory]::CreateDirectory($work)
    $empty = Check-Inventory
    Assert-Condition (@(Get-ChildItem -LiteralPath $work -Force).Count -eq 0) 'Check wrote to an empty root'
    Assert-Condition ($empty.python -eq $first.python -and $empty.vendor -eq $first.vendor) 'Unstable linkage'
    $invalid = & $dependencyScript -Root '..\relative' -Action Check | ConvertFrom-Json
    Assert-Condition ($invalid.manual -contains 'root_invalid_or_unprepared') 'Invalid root accepted'
    $unavailable = & $dependencyScript -Root $work -Action Check -Python "$work\missing.exe" | ConvertFrom-Json
    Assert-Condition (!$unavailable.python -and $unavailable.media -eq 'skipped' -and $unavailable.manual -contains 'python314_x64_required') 'Explicit Python was ignored'

    $sys = "$work\System"
    [void][IO.Directory]::CreateDirectory("$sys\packages")
    [IO.File]::Copy($manifest, "$sys\packages\qwen3-8b.json")
    $staged = Check-Inventory
    Assert-Condition ($staged.qwen -eq 'missing' -and !(Test-Path -LiteralPath "$sys\models")) 'Uninstalled manifest reported ready or Check wrote to models'
    [void][IO.Directory]::CreateDirectory("$sys\backup-tools")
    [void][IO.Directory]::CreateDirectory("$sys\ollama")
    foreach ($name in 'backup-tools\restic.exe','ollama\ollama.exe','packages\qwen3-8b.json') {
        [IO.File]::WriteAllText("$sys\$name", 'preserve')
    }
    $collision = Check-Inventory
    Assert-Condition ($collision.ollama -eq 'conflict' -and $collision.qwen -eq 'conflict' -and $collision.restic -eq 'conflict' -and $collision.gitleaks -eq 'missing') 'Conflict not detected'
    foreach ($name in 'backup-tools\restic.exe','ollama\ollama.exe','packages\qwen3-8b.json') {
        Assert-Condition ([IO.File]::ReadAllText("$sys\$name") -eq 'preserve') 'Overwrote a conflicting file'
    }

    # Load helper functions only via an ordinary Check, then replace downloads
    # with a synthetic ZIP. The only staged payload is a plain text marker.
    $null = . $dependencyScript -Root $work -Action Check
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [void][IO.Directory]::CreateDirectory("$work\fixture")
    [IO.File]::WriteAllText("$work\fixture\gitleaks.exe", 'fixture')
    $digest = (Get-FileHash -LiteralPath "$work\fixture\gitleaks.exe").Hash
    [IO.Compression.ZipFile]::CreateFromDirectory("$work\fixture", "$work\fixture.zip")
    function Save-VerifiedFile([string]$Url, [string]$Digest, [string]$To) {
        if ($To -notlike "$work\System\backup-tools\gitleaks.exe.*.zip") { throw 'Unexpected download' }
        [IO.File]::Copy("$work\fixture.zip", $To)
    }
    $apply = $true
    $failed = $false
    try { $null = Get-ToolState 'gitleaks' '0' 'test' 'bad-hash' } catch { $failed = $_.Exception.Message -eq 'invalid_tool' }
    Assert-Condition ($failed -and !(Test-Path -LiteralPath "$sys\backup-tools\gitleaks.exe")) 'Accepted or retained a bad payload'
    $fresh = Get-ToolState 'gitleaks' '0' 'test' $digest
    Assert-Condition ($fresh -eq 'ready') 'Could not stage synthetic payload'
    function Save-VerifiedFile { throw 'Unexpected second download' }
    Assert-Condition ((Get-ToolState 'gitleaks' '0' 'test' $digest) -eq 'ready') 'Did not reuse existing file'
    Assert-Condition ((Get-ToolState 'restic' '0' 'test' $digest) -eq 'conflict') 'Ignored a conflicting tool'
    Assert-Condition ((Get-OllamaState) -eq 'conflict' -and (Get-QwenState) -eq 'conflict') 'Ignored a knowledge conflict'
    Assert-Condition (@(Get-ChildItem -LiteralPath "$sys\backup-tools" -Force).Count -eq 2) 'Retained staging files'
    Write-Output 'PASS dependencies (Check, linkage, manifest, conflicts, synthetic ZIP validation and reuse)'
} finally {
    if ([IO.Path]::GetDirectoryName($work) -eq $testBase -and [IO.Path]::GetFileName($work) -match '^[a-f0-9]{32}$' -and [IO.Directory]::Exists($work)) {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
