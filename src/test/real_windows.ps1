# Runs the real agent.ps1 on a real Windows with Windows PowerShell 5.1. It only looks: nothing is installed.
# Usage, as administrator on a throwaway machine: powershell -File src\test\real_windows.ps1
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -ne 5) { throw "this is PowerShell $($PSVersionTable.PSVersion), use powershell.exe" }
$dir = Join-Path $env:ProgramFiles 'pve-update'
$agent = Join-Path $dir 'agent.ps1'
[void](New-Item -ItemType Directory -Force -Path $dir)
Copy-Item (Join-Path $PSScriptRoot '..\agent.ps1') $agent -Force
function Invoke-Agent { & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $agent @args }
function ConvertFrom-Answer([string[]]$Lines) {
    $text = ($Lines -join '') -replace '^b64=', ''
    return [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($text))
}
$probe = Invoke-Agent probe
$probe
if (-not ($probe -match '^family=windows$')) { throw 'probe does not recognise this Windows' }
$apps = @((ConvertFrom-Answer (Invoke-Agent software)) -split "`n" | Where-Object { $_ })
"software: $($apps.Count) programs"
if (-not $apps.Count) { throw 'no software found' }

$began = Invoke-Agent start check role=vm maxrem=20 autoremove=1 eula=0 source=microsoft
"start: $began"
if ($began -ne 'started') { throw 'the scheduled task did not start' }
$state = ''
for ($i = 0; $i -lt 150; $i++) {
    Start-Sleep -Seconds 4
    $answer = ConvertFrom-Answer (Invoke-Agent poll 0)
    $state = [regex]::Match($answer, '(?m)^state=(\w+)').Groups[1].Value
    if ($state -in 'done', 'dead') { break }
}
$log = [regex]::Match($answer, '(?m)^log=(.*)$').Groups[1].Value.Trim()
[System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($log))
$answer -replace '(?m)^log=.*$', ''
if ($state -ne 'done' -or $answer -notmatch '(?m)^result=ok') { throw "check ended with state '$state'" }
'all good'
