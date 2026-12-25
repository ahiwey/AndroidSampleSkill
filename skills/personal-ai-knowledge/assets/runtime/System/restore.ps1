[CmdletBinding()]
param(
 [Parameter(Mandatory=$true)][string]$Repo,
 [Parameter(Mandatory=$true)][string]$Target,
 [string]$Python="python.exe",
 [string]$Snapshot="",
 [switch]$DataOnly
)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Target){throw 'Restore requires a new folder.'}
if(!(Test-Path -LiteralPath $Python)){$Python=(Get-Command python.exe -ErrorAction Stop).Source}
$restoreArgs=@('-B','-E','-s','-X','utf8',(Join-Path $PSScriptRoot 'restore_personal.py'),'--repo',$Repo,'--target',$Target)
if($Snapshot){$restoreArgs+=@('--snapshot',$Snapshot)}
if($DataOnly){$restoreArgs+='--data-only'}
& $Python @restoreArgs
if ($LASTEXITCODE -ne 0){throw 'Restore stopped. Keep the original repository. Use a new folder for retry.'}
