# Windows PowerShell 5.1 / pwsh. Check is offline. Apply runs only after the
# caller has provisioned the private Root and staged the runtime's manifest.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Root,
    [ValidateSet('Check','Apply')][string]$Action = 'Check',
    [string]$Python,
    [switch]$Knowledge,
    [switch]$Media,
    [switch]$Backup
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$apply = $Action -eq 'Apply'
$result = [ordered]@{
    python = ''; codex = ''; login = 'unchecked'; vendor = ''; git_exe = ''
    knowledge = 'skipped'; ollama = 'skipped'; qwen = 'skipped'; media = 'skipped'
    backup = 'skipped'; git = 'skipped'; gcm = 'skipped'; restic = 'skipped'; gitleaks = 'skipped'
    manual = @(); ok = $false
}

function Assert-RegularPath([string]$Path) {
    # Reject junctions, symlinks, and files blocking intermediate directories.
    $current = [IO.Path]::GetFullPath($Path)
    while ($current) {
        $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            ($current -ne $Path -and !$item.PSIsContainer))) { throw 'path_conflict' }
        $current = [IO.Path]::GetDirectoryName($current)
    }
}

function Test-Digest([string]$Path, [string]$Expected) {
    return ([IO.File]::Exists($Path) -and
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Expected)
}

function Get-ProgramPath([string]$Name) {
    $cmd = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($cmd) { return $cmd.Source }
}

function Find-Python314 {
    if ($Python) {
        if ($Python -notmatch '^[A-Za-z]:[\\/]') { return }
        $options = @($Python)
    } else {
        $options = @((Get-ProgramPath 'python.exe'),
            "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe",
            "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe",
            "$env:ProgramFiles\Python314\python.exe", "$env:SystemDrive\Python314\python.exe")
        foreach ($key in 'HKCU','HKLM') {
            $reg = Get-Item -LiteralPath ($key + ':\SOFTWARE\Python\PythonCore\3.14\InstallPath') -ErrorAction SilentlyContinue
            if ($reg) { $options += ($reg.GetValue('') + '\python.exe') }
        }
    }
    foreach ($exe in ($options | Select-Object -Unique)) {
        if (!$exe -or $exe -match '\\Microsoft\\WindowsApps\\' -or ![IO.File]::Exists($exe)) { continue }
        $exe = [IO.Path]::GetFullPath($exe)
        if (![IO.File]::Exists((Join-Path ([IO.Path]::GetDirectoryName($exe)) 'pythonw.exe'))) { continue }
        try {
            & $exe -I -B -c 'import sys,sqlite3,tkinter,compression.zstd,sysconfig; sys.exit(0 if sys.version_info[:2]==(3,14) and sysconfig.get_platform()==''win-amd64'' else 1)' *> $null
            if ($LASTEXITCODE -eq 0) { return $exe }
        } catch { continue }
    }
}

function Find-CodexDesktop {
    # Match reading_writer.desktop_cli. A global npm installation is not a Desktop package.
    $cli = Get-ProgramPath 'codex.exe'
    if ($cli -match '^[A-Za-z]:\\Program Files\\WindowsApps\\OpenAI\.Codex_[0-9.]+_(x64|arm64)__2p2nqsd0c76g0\\app\\resources\\codex\.exe$') { return $cli }
    $ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $query = '(Get-AppxPackage -Name OpenAI.Codex | Where-Object PackageFamilyName -eq ''OpenAI.Codex_2p2nqsd0c76g0'' | Select-Object -First 1).InstallLocation'
    try {
        $folder = & $ps -NoProfile -NonInteractive -Command $query 2>$null
        if ($folder -match '^[A-Za-z]:\\Program Files\\WindowsApps\\OpenAI\.Codex_[0-9.]+_(x64|arm64)__2p2nqsd0c76g0$' -and
            [IO.File]::Exists("$folder\app\resources\codex.exe")) { return "$folder\app\resources\codex.exe" }
    } catch { return }
}

function Install-WindowsPackage([ValidateSet('Python.Python.3.14','Git.Git')]$Id) {
    $winget = "$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe"
    if (!$apply -or ![IO.File]::Exists($winget)) { return }
    $opts = @('install','--exact','--id',$Id,'--source','winget','--architecture','x64',
        '--no-upgrade','--silent','--disable-interactivity','--accept-source-agreements','--accept-package-agreements')
    if ($Id -eq 'Python.Python.3.14') { $opts += @('--scope','user') }
    try { & $winget @opts *> $null } catch { return }
}

function Save-VerifiedFile([string]$Url, [string]$Digest, [string]$To) {
    if (!$apply -or !($Url -cmatch '^https://(github\.com/|registry\.ollama\.ai/|files\.pythonhosted\.org/)')) { throw 'blocked_download' }
    Assert-RegularPath $To
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($To))
    $tmp = $To + '.part-' + [guid]::NewGuid().ToString('N')
    try {
        & "$env:SystemRoot\System32\curl.exe" -q --fail --silent --location --proto '=https' --proto-redir '=https' --connect-timeout 20 --max-time 5400 --retry 2 --output $tmp --url $Url *> $null
        if ($LASTEXITCODE -ne 0 -or !(Test-Digest $tmp $Digest)) { throw 'download_verification_failed' }
        [IO.File]::Move($tmp, $To)
    } finally { [IO.File]::Delete($tmp) }
}

function Get-ToolState([string]$Name, [string]$Version, [string]$Archive, [string]$ExeDigest) {
    $exe = "$system\backup-tools\$Name.exe"
    Assert-RegularPath $exe
    if (Test-Path -LiteralPath $exe) {
        if (Test-Digest $exe $ExeDigest) { return 'ready' }
        return 'conflict'
    }
    if (!$apply) { return 'missing' }
    $platform = if ($Name -eq 'restic') { 'amd64' } else { 'x64' }
    $file = $Name + '_' + $Version + '_windows_' + $platform
    $url = "https://github.com/$Name/$Name/releases/download/v$Version/$file.zip"
    $temp = $exe + '.' + [guid]::NewGuid().ToString('N')
    try {
        Save-VerifiedFile $url $Archive "$temp.zip"
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead("$temp.zip")
        try {
            $entries = @($zip.Entries | Where-Object { $_.Name -in @("$file.exe","$Name.exe") })
            if ($entries.Count -ne 1) { throw 'unexpected_archive' }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entries[0], $temp)
        } finally { $zip.Dispose() }
        if (!(Test-Digest $temp $ExeDigest)) { throw 'invalid_tool' }
        [IO.File]::Move($temp, $exe)
        return 'ready'
    } finally {
        [IO.File]::Delete("$temp.zip")
        [IO.File]::Delete($temp)
    }
}

function Test-Ollama([string]$Dir) {
    foreach ($file in 'ollama.exe','lib\ollama\ggml-base.dll','lib\ollama\ggml.dll','lib\ollama\ggml-cpu-x64.dll') {
        Assert-RegularPath "$Dir\$file"
        if (![IO.File]::Exists("$Dir\$file") -or (Get-Item -LiteralPath "$Dir\$file").Length -eq 0) { return $false }
    }
    return $true
}

function Get-OllamaState {
    $dir = "$system\ollama"
    Assert-RegularPath $dir
    if (Test-Path -LiteralPath $dir) {
        if (Test-Ollama $dir) { return 'ready' }
        return 'conflict'
    }
    if (!$apply) { return 'missing' }
    $tmp = $dir + '.' + [guid]::NewGuid().ToString('N')
    try {
        Save-VerifiedFile 'https://github.com/ollama/ollama/releases/download/v0.40.25/ollama-windows-amd64.zip' '200af8fb0c11526e1f35fff6302edd18908e571da77d30a228eeed49a73b0ec1' "$tmp.zip"
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead("$tmp.zip")
        try {
            [void][IO.Directory]::CreateDirectory("$tmp\lib\ollama")
            # CPU runtime only, no GPU subdirectories or system-wide services.
            foreach ($entry in $zip.Entries) {
                $name = $entry.FullName.Replace('\','/')
                if ($name -cmatch '^(ollama\.exe|lib/ollama/[A-Za-z0-9_+.-]+)$' -and $entry.Name -notin @('.','..')) {
                    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, "$tmp\$name")
                }
            }
        } finally { $zip.Dispose() }
        if (!(Test-Ollama $tmp)) { throw 'unexpected_archive' }
        [IO.Directory]::Move($tmp, $dir)
        return 'ready'
    } finally {
        [IO.File]::Delete("$tmp.zip")
        Remove-Staging $tmp
    }
}

function Remove-Staging([string]$Temp) {
    $path = [IO.Path]::GetFullPath($Temp)
    if ([IO.Path]::GetDirectoryName($path) -eq $system -and [IO.Path]::GetFileName($path) -match '^(ollama|media-vendor)\.[a-f0-9]{32}$' -and [IO.Directory]::Exists($path)) {
        Assert-RegularPath $path
        Remove-Item -LiteralPath $path -Recurse -Force
    }
}

function Get-QwenState {
    $manifest = "$system\models\manifests\registry.ollama.ai\library\qwen3\8b"
    $package = "$system\packages\qwen3-8b.json"
    $expected = '500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41'
    Assert-RegularPath $manifest
    $installed = Test-Path -LiteralPath $manifest
    $source = if ($installed) { $manifest } else { $package }
    Assert-RegularPath $source
    if (!(Test-Path -LiteralPath $source)) { return 'missing' }
    if (!(Test-Digest $source $expected)) { return 'conflict' }
    $model = Get-Content -Raw -LiteralPath $source | ConvertFrom-Json
    $missing = @()
    foreach ($entry in @($model.config) + @($model.layers)) {
        $dst = "$system\models\blobs\" + $entry.digest.Replace(':','-')
        Assert-RegularPath $dst
        if (!(Test-Path -LiteralPath $dst)) {
            $missing += $entry
        } elseif (![IO.File]::Exists($dst) -or (Get-Item -LiteralPath $dst).Length -ne [long]$entry.size -or
                  !(Test-Digest $dst $entry.digest.Substring(7))) { return 'conflict' }
    }
    if (!$apply -and (!$installed -or $missing.Count)) { return 'missing' }
    foreach ($entry in $missing) {
        $dst = "$system\models\blobs\" + $entry.digest.Replace(':','-')
        Save-VerifiedFile ("https://registry.ollama.ai/v2/library/qwen3/blobs/" + $entry.digest) $entry.digest.Substring(7) $dst
    }
    if (!$installed) {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($manifest))
        [IO.File]::Copy($package, $manifest, $false)
    }
    return 'ready'
}

function Test-MediaVendor([string]$Dir) {
    if ($Dir -ne '-') {
        if (![IO.Directory]::Exists($Dir)) { return $false }
        Assert-RegularPath $Dir
    }
    $probe = @'
import sys, pathlib
if sys.argv[1] != '-':
    sys.path.insert(0, sys.argv[1])
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg
location = pathlib.Path(imageio_ffmpeg.__file__).parent / 'binaries'
sys.exit(0 if any(f.is_file() and f.stat().st_size for f in location.glob('ffmpeg*.exe')) else 1)
'@
    try {
        & $result.python -I -B -c $probe $Dir *> $null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Get-MediaState {
    if (!$result.python) { return 'missing' }
    $target = "$system\media-vendor"
    foreach ($vendor in "$env:USERPROFILE\.codex\skills\daily-blindspot\vendor",$target,'-') {
        if (Test-MediaVendor $vendor) {
            if ($vendor -ne '-') { $result.vendor = $vendor }
            return 'ready'
        }
    }
    Assert-RegularPath $target
    if (Test-Path -LiteralPath $target) { return 'conflict' }
    if (!$apply) { return 'missing' }
    $temp = $target + '.' + [guid]::NewGuid().ToString('N')
    try {
        [void][IO.Directory]::CreateDirectory($temp)
        $pillow = 'pillow-13.0.0-cp314-cp314-win_amd64.whl'
        $ffmpeg = 'imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl'
        Save-VerifiedFile "https://files.pythonhosted.org/packages/50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/$pillow" 'f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a' "$temp\$pillow"
        Save-VerifiedFile "https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/$ffmpeg" 'c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7' "$temp\$ffmpeg"
        & $result.python -I -B -m pip --isolated --disable-pip-version-check install --no-input --no-cache-dir --no-compile --no-index --no-deps --target "$temp\vendor" "$temp\$pillow" "$temp\$ffmpeg" *> $null
        if ($LASTEXITCODE -ne 0 -or !(Test-MediaVendor "$temp\vendor")) { throw 'media_validation_failed' }
        [IO.Directory]::Move("$temp\vendor", $target)
        $result.vendor = $target
        return 'ready'
    } finally { Remove-Staging $temp }
}

function Find-GitForWindows {
    foreach ($exe in @((Get-ProgramPath 'git.exe'), "$env:ProgramFiles\Git\cmd\git.exe","$env:LOCALAPPDATA\Programs\Git\cmd\git.exe")) {
        if ($exe -and [IO.File]::Exists($exe)) { return $exe }
    }
}

function Get-GroupState($Fields) {
    $states = foreach ($field in $Fields) {
        $value = $result[$field]
        if ($value -ne 'ready') { $result.manual += ($field + '_' + $value) }
        $value
    }
    if ($states -contains 'conflict') { return 'conflict' }
    if ($states -contains 'missing') { return 'missing' }
    return 'ready'
}

function Get-ComponentState([scriptblock]$Body) {
    try { & $Body } catch {
        if ($_.Exception.Message -eq 'path_conflict') { return 'conflict' }
        return 'missing'
    }
}

try {
    if ($Root -notmatch '^[A-Za-z]:[\\/]' -or $Root.Substring(2) -match ':') { throw 'invalid_root' }
    $Root = [IO.Path]::GetFullPath($Root).TrimEnd('\')
    if ($Root.Length -lt 4) { throw 'invalid_root' }
    $system = "$Root\System"
    Assert-RegularPath $system
    if (($apply -and ![IO.Directory]::Exists($Root)) -or
        ((Test-Path -LiteralPath $system) -and ![IO.Directory]::Exists($system))) { throw 'invalid_root' }
} catch {
    $result.manual += 'root_invalid_or_unprepared'
    $result | ConvertTo-Json -Compress
    return
}

$result.python = [string](Find-Python314)
if (!$result.python -and !$Python -and $apply) {
    Install-WindowsPackage 'Python.Python.3.14'
    $result.python = [string](Find-Python314)
}
if (!$result.python) { $result.manual += 'python314_x64_required' }
$result.codex = [string](Find-CodexDesktop)
if (!$result.codex) { $result.manual += 'install_codex_desktop_and_sign_in' }

if ($Knowledge) {
    $result.ollama = Get-ComponentState { Get-OllamaState }
    $result.qwen = Get-ComponentState { Get-QwenState }
    $result.knowledge = Get-GroupState @('ollama','qwen')
}
if ($Media) {
    $result.media = Get-ComponentState { Get-MediaState }
    if ($result.media -ne 'ready') { $result.manual += ('media_' + $result.media) }
}
if ($Backup) {
    $result.git_exe = [string](Find-GitForWindows)
    if (!$result.git_exe -and $apply) {
        Install-WindowsPackage 'Git.Git'
        $result.git_exe = [string](Find-GitForWindows)
    }
    $result.git = 'missing'
    $result.gcm = 'missing'
    if ($result.git_exe) {
        $result.git = 'ready'
        $bin = [IO.Path]::GetDirectoryName($result.git_exe)
        foreach ($candidate in "$bin\git-credential-manager.exe","$bin\..\mingw64\bin\git-credential-manager.exe","$bin\..\mingw64\libexec\git-core\git-credential-manager.exe") {
            if ([IO.File]::Exists($candidate)) { $result.gcm = 'ready'; break }
        }
    }
    $result.restic = Get-ComponentState {
        Get-ToolState 'restic' '0.20.0' 'bba9061c3dce081701ab353ec8cb73a78be73b71a538aad560f2d1067602b7fe' '2683eb2b061f11568b9132ac0242f183ba4b3a0ed7630f1186a57e889c82a0e2'
    }
    $result.gitleaks = Get-ComponentState {
        Get-ToolState 'gitleaks' '8.30.1' 'd29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e' '17157e2ee8b76fc8b1d8bee607a250e34b8a8023c8bc81822d4b5ee4d78fcb7c'
    }
    $result.backup = Get-GroupState @('git','gcm','restic','gitleaks')
}
$result.ok = $result.manual.Count -eq 0
$result | ConvertTo-Json -Compress
