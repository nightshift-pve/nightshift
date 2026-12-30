# Runs the real agent.ps1 on a real Windows with Windows PowerShell 5.1: looks for updates, and with -Install puts them on as well.
# Usage, as administrator on a throwaway machine: powershell -File src\test\real_windows.ps1 [-Install]
param([switch]$Install)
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
if (-not ($probe -match '^dc=0$')) { throw 'probe calls this Windows a domain controller' }
$apps = @((ConvertFrom-Answer (Invoke-Agent software)) -split "`n" | Where-Object { $_ })
"software: $($apps.Count) programs"
if (-not $apps.Count) { throw 'no software found' }
# A 32-bit guest agent starts the 32-bit PowerShell: the answer has to be the same
$small = Join-Path $env:SystemRoot 'SysWOW64\WindowsPowerShell\v1.0\powershell.exe'
if (Test-Path $small) {
    $same = @((ConvertFrom-Answer (& $small -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $agent software)) -split "`n" | Where-Object { $_ })
    if (Compare-Object $apps $same) { throw "32-bit sees $($same.Count) programs instead of $($apps.Count)" }
}

# What must work: a service by both of its names, a port, and web addresses
$items = 'service:EventLog', 'service:Windows Event Log', 'service:Nope', 'tcp:135', 'tcp:1', 'http://127.0.0.1:1/', 'https://github.com/'
$answers = @(Invoke-Agent works ([Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($items -join "`n")))) -join ' '
"works: $answers"
if ($answers -notmatch '^w=yes w=yes w=no w=yes w=no w= w=[23]\d\d$') { throw 'what must work is not seen right' }

# One way out for the whole Windows, and back: exactly what was there, also what was not
$places = 'SOFTWARE\Policies\Microsoft\Windows\CurrentVersion\Internet Settings', 'SOFTWARE\Microsoft\Windows\CurrentVersion\Internet Settings', 'SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization',
          'SOFTWARE\Microsoft\Windows\CurrentVersion\Internet Settings\Connections', 'SOFTWARE\Wow6432Node\Microsoft\Windows\CurrentVersion\Internet Settings\Connections'
function Get-Way {
    foreach ($place in $places) {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($place)
        if (-not $key) { "$place is not there"; continue }
        foreach ($name in ($key.GetValueNames() | Sort-Object)) { "$place $name $($key.GetValueKind($name)) $(@($key.GetValue($name)) -join ',')" }
        $key.Dispose()
    }
}
$was = @(Get-Way)
foreach ($round in 1, 2) { if ((Invoke-Agent way set "127.0.0.1:314$round") -ne 'way=1') { throw 'the way out is not set' } }     # twice: the first time counts
$now = (@(Get-Way) -join "`n") + (netsh.exe winhttp show proxy | Out-String)
if ($now -notmatch 'ProxyServer String 127\.0\.0\.1:3142' -or $now -notmatch 'ProxySettingsPerUser DWord 0' -or $now -notmatch 'DODownloadMode DWord 99' -or $now -notmatch ':\s+127\.0\.0\.1:3142') { throw "the way out is not set right: $now" }
foreach ($row in @($places[1], 'MigrateProxy'), @($places[3], 'DefaultConnectionSettings'), @($places[4], 'SavedLegacySettings')) {       # Windows writes these itself, sometimes
    $key = [Microsoft.Win32.Registry]::LocalMachine.CreateSubKey($row[0]); if ($null -eq $key.GetValue($row[1])) { $key.SetValue($row[1], 1) }; $key.Dispose()
}
if ((Invoke-Agent way back) -ne 'way=1') { throw 'the way out does not go back' }
$odd = Compare-Object $was @(Get-Way)
if ($odd) { throw "not everything went back: $($odd | Out-String)" }
'way out: set, and back exactly as it was'

function Invoke-Round([string]$Mode, [int]$Minutes) {
    $began = Invoke-Agent start $Mode role=vm maxrem=20 autoremove=1 eula=0 source=microsoft
    Write-Information "start ${Mode}: $began" -InformationAction Continue
    if ($began -ne 'started') { throw 'the scheduled task did not start' }
    $state = ''; $end = (Get-Date).AddMinutes($Minutes)
    while ((Get-Date) -lt $end) {
        Start-Sleep -Seconds 5
        $answer = ConvertFrom-Answer (Invoke-Agent poll 0)
        $state = [regex]::Match($answer, '(?m)^state=(\w+)').Groups[1].Value
        if ($state -in 'done', 'dead') { break }
    }
    $log = [regex]::Match($answer, '(?m)^log=(.*)$').Groups[1].Value.Trim()
    Write-Information ([System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($log))) -InformationAction Continue
    Write-Information ($answer -replace '(?m)^log=.*$', '') -InformationAction Continue
    if ($state -ne 'done' -or $answer -notmatch '(?m)^result=(ok|uptodate)') { throw "$Mode ended with state '$state'" }
    return $answer
}
function Get-Number([string]$Answer, [string]$Name) { return [int]('0' + [regex]::Match($Answer, "(?m)^$Name=(\d+)").Groups[1].Value) }

$first = Invoke-Round check 10
if ($Install) {
    $ready = (Get-Number $first 'inst') + (Get-Number $first 'defs')
    if (-not $ready) {      # nothing to do: take the definitions of Defender away, so Windows Update has something to offer
        Set-MpPreference -SignatureScheduleDay Never -ErrorAction SilentlyContinue
        & "$env:ProgramFiles\Windows Defender\MpCmdRun.exe" -RemoveDefinitions -All
        $first = Invoke-Round check 10
        $ready = (Get-Number $first 'inst') + (Get-Number $first 'defs')
    }
    if (-not $ready) { throw 'nothing to install, so nothing was tried' }
    "ready: $ready"
    $before = @(Get-HotFix).Count
    $done = Invoke-Round update 75
    "installed: $(Get-Number $done 'updated'), hotfixes $before -> $(@(Get-HotFix).Count)"
    if (-not (Get-Number $done 'updated')) { throw 'there were updates, and none was installed' }
    $again = Invoke-Round check 10
    $left = (Get-Number $again 'inst') + (Get-Number $again 'defs')
    "left: $left"
    # Windows keeps offering the platform of Defender for a while after it was installed: only real updates count here
    if ($left -ge $ready -and (Get-Number $again 'inst')) { throw 'the same updates are still waiting' }
}
'all good'
