# pve-update agent for Windows. Runs as SYSTEM through the QEMU guest agent.
# Use ASCII only: PowerShell 5.1 reads a file without a BOM as ANSI.
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$AgentArgs)
$ErrorActionPreference = 'Stop'
# A 32-bit guest agent on a 64-bit Windows starts the 32-bit PowerShell: that one sees another registry, and DISM refuses it
if (-not [Environment]::Is64BitProcess -and [Environment]::Is64BitOperatingSystem) {
    & "$env:SystemRoot\sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $PSCommandPath @AgentArgs |
        ForEach-Object { [Console]::Out.WriteLine($_) }
    exit $LASTEXITCODE
}
$ProgressPreference = 'SilentlyContinue'
# Windows' own programs first: another one can put a folder in front of the PATH in which ordinary users may write
$env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$env:Path"

# Program Files, not ProgramData: ordinary users cannot write there
$BaseDir = Join-Path $env:ProgramFiles 'pve-update'
$WorkDir = Join-Path $BaseDir 'work'
$StatusFile = Join-Path $WorkDir 'status'
$WarnFile = Join-Path $WorkDir 'warn'
$LogFile = Join-Path $WorkDir 'log'
$PidFile = Join-Path $WorkDir 'pid'
$TaskName = 'pve-update'
$DefinitionId = 'e0789628-ce08-4437-be74-2495b842f43b'
$UpgradeId = '3689bdc8-b205-4af4-8d4a-a63924c5e9d5'
$SecurityIds = @('0fa1201d-4330-4fa8-8ae9-b877473b6441', 'e6cf1350-c01b-414d-a61f-263d14d133b4')  # security and critical
$MicrosoftUpdateId = '7971f918-a847-4430-9279-4a52d1efe18d'
$State = @{}
$Finished = $false
$AcceptEula = $false
$OnlyLook = $false
$FromMicrosoft = $false
$ServicingKey = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Servicing'
$Did = @{}           # repairs already done in this run
$ImageOk = $true
$Past = @()          # failed updates from before this run
$Healed = $false
$NoDrive = $false    # the VM has no CD drive, the host reports that itself
$ImageSource = ''    # Windows ISO that DISM can repair from
$DamagedParts = @()
$SfcParts = @()      # what sfc could not repair
$Blocked = $false    # Windows itself kept installing
$OnlySecurity = $false
$TrimDisk = $false
$OffList = @()       # switches that are off: only report
$HoldList = @()
$DropList = @()
$Agents = @()

# Straight to stdout, so PowerShell does not break long lines
function Write-Raw([string]$Text) { [Console]::Out.WriteLine($Text) }

# ---------- files (writer and reader may work at the same time) ----------
function Write-Shared([string]$Path, [string]$Text, [bool]$Append) {
    $openMode = [System.IO.FileMode]::Create
    if ($Append) { $openMode = [System.IO.FileMode]::Append }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Text)
    $stream = New-Object System.IO.FileStream($Path, $openMode, [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)
    try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
}
# A full disk must not break off an update: better one line less
function Write-Quiet([string]$Path, [string]$Text, [bool]$Append) {
    try { Write-Shared $Path $Text $Append } catch { Write-Verbose "$Path niet te schrijven" }
}
function Read-SharedBase64([string]$Path, [long]$Offset, [int]$Max) {
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $stream = New-Object System.IO.FileStream($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        if ($Offset -ge $stream.Length) { return '' }
        [void]$stream.Seek($Offset, [System.IO.SeekOrigin]::Begin)
        $buffer = New-Object byte[] $Max
        $count = $stream.Read($buffer, 0, $Max)
        return [Convert]::ToBase64String($buffer, 0, $count)
    } finally { $stream.Dispose() }
}
function Read-SharedText([string]$Path) {
    $encoded = Read-SharedBase64 $Path 0 1000000
    return [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))
}

# ---------- status ----------
function Save-State {
    $lines = @()
    foreach ($key in $State.Keys) { $lines += ('{0}={1}' -f $key, $State[$key]) }
    $lines += 'eof=1'
    # Over the old content, and always at least 8 kB: that room is there already then, even if the disk fills up
    $bytes = [System.Text.Encoding]::UTF8.GetBytes((($lines -join "`n") + "`n").PadRight(8192, "`n"))
    for ($try = 1; $try -le 5; $try++) {
        try {
            $stream = New-Object System.IO.FileStream($StatusFile, [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::Write, [System.IO.FileShare]::ReadWrite)
            try {
                $stream.Write($bytes, 0, $bytes.Length)
                $stream.SetLength($bytes.Length)
            } finally { $stream.Dispose() }
            return
        } catch { Start-Sleep -Milliseconds 200 }
    }
}
function Set-State([string]$Key, $Value) {
    $State[$Key] = ("$Value" -replace '[\r\n]+', ' ')
    Save-State
}
# The same everywhere: in some languages the time has dots, or the year is another one
function Format-Time([datetime]$Time, [string]$Format) { return $Time.ToString($Format, [cultureinfo]::InvariantCulture) }
function Write-Log([string]$Text) {
    Write-Quiet $LogFile ("[{0}] {1}`n" -f (Format-Time (Get-Date) 'HH:mm:ss'), $Text) $true
}
function Add-Warning([string]$Text) {
    $line = $Text -replace '[\r\n]+', ' '
    if ($line.Length -gt 300) { $line = $line.Substring(0, 300) }
    if ((Test-Path -LiteralPath $WarnFile) -and ((Read-SharedText $WarnFile) -split "`n") -contains $line) { return }
    Write-Quiet $WarnFile ($line + "`n") $true
    Write-Log "LET OP: $line"
}
function Set-Phase([string]$Name) {
    $State.Remove('pct')
    Set-State 'phase' $Name
    Write-Log "=== $Name"
}
# Stops the main task; the caller catches the exception
function Complete-Agent([string]$Result, [string]$Message) {
    Write-Log "klaar: $Message"
    $State['result'] = $Result
    $State['msg'] = ($Message -replace '[\r\n]+', ' ')
    $State.Remove('pct')
    Set-State 'state' 'done'
    $script:Finished = $true
    throw 'pve-update-klaar'
}
function Get-AgentPid {
    $agentPid = 0
    if (Test-Path -LiteralPath $PidFile) { [void][int]::TryParse((Read-SharedText $PidFile).Trim(), [ref]$agentPid) }
    return $agentPid
}
function Test-AgentAlive {
    $agentPid = Get-AgentPid
    if (-not $agentPid -or $agentPid -eq $PID) { return $false }     # Windows hands out old numbers again
    $running = Get-Process -Id $agentPid -ErrorAction SilentlyContinue
    if (-not $running) { return $false }
    try {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$agentPid" -ErrorAction Stop
        return [bool]($process -and "$($process.CommandLine)" -like '*agent.ps1* main*')
    } catch { return "$($running.ProcessName)" -match '^(powershell|pwsh)' }     # WMI falters: then the name counts
}

function Join-Names($Names) {
    $all = @($Names)
    if ($all.Count -lt 2) { return "$($all -join '')" }
    return (($all[0..($all.Count - 2)] -join ', ') + ' en ' + $all[-1])
}
function ConvertFrom-Packed([string]$Text) {
    $plain = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Text))
    return @($plain -split "`n" | Where-Object { $_ })
}

# ---------- Windows Update ----------
function Get-ErrorCode($ErrorItem) {
    $exception = $ErrorItem.Exception
    while ($exception.InnerException) { $exception = $exception.InnerException }
    return ('0x{0:X8}' -f $exception.HResult)
}
# What an error code is about. That decides which repair comes first.
function Get-ErrorGroup([string]$Code) {
    switch -Regex ($Code) {
        '^0x(80072EE2|80072EE7|80072EFD|80072EFE|80072F8F|80072F8A|80072EFF|80072F78|80072F7D|8024402C|8024402F|80240438|8024401[0-9A-F]|8024402[0-3]|80D02002|80200053)$' { return 'net' }
        '^0x(8024002E|8024002F|8024500C)$' { return 'policy' }
        '-WinRE$' { return 'winre' }
        '^0x(80240016|80070652)$' { return 'busy' }
        '^0x(80070070|80071AB1|C01A001D)$' { return 'space' }
        '^0x(80242014|80070BC2|80070BC7|80070BC9|800F082F)$' { return 'pending' }
        '^0x(80070422|80070424|80070641|800706BA|800706BE|80080005|8024001E|8024A10A)$' { return 'service' }
        '^0x(80073712|80073701|800736CC|800736B3|8007371B|8007370[ABD]|800705B9|80070246|80070490|80070570|80092003|800B010[01]|800F0805|800F080D|800F081F|800F0825|800F083[01]|800F090[04567]|800F0911|800F0915|800F0920|800F0821|800F0922|800F0954|800F098[2-9]|800F0991)$' { return 'store' }
        '^0x(8007000D|80070002|80070003|80242006|8024200D|80240034|80240439|80244007|8024000[BE]|80246\w{3}|80248\w{3})$' { return 'cache' }
        '^0x(80070005|80070020)$' { return 'access' }
        '^0x800F0823$' { return 'stack' }
        '^0x80070643$' { return 'msi' }
        default { return 'other' }
    }
}
# Only says that it went wrong, not why: then look further in the logs of Windows
function Test-VagueCode([string]$Code) { return $Code -match '^0x(80240022|80004005|80070643|8024200B|80242FFF|80240FFF|8000FFFF)$' }
function Get-ErrorText([string]$Code) {
    if ($Code -eq '0x80070422') { return "een service die Windows Update nodig heeft, is uitgeschakeld ($Code)" }
    if ($Code -eq '0x80072F8F') { return "Windows Update-server niet bereikbaar: beveiligde verbinding mislukt, klopt de klok? ($Code)" }
    switch (Get-ErrorGroup $Code) {
        'net' { return "Windows Update-server niet bereikbaar ($Code)" }
        'policy' { return "een beleid (GPO) op deze machine verbiedt deze updatebron, niet aangepast ($Code)" }
        'space' { return "schijf vol ($Code)" }
        'pending' { return "Windows moet eerst herstarten ($Code)" }
        'service' { return "een service van Windows Update start niet ($Code)" }
        'store' { return "Windows-onderdelen beschadigd ($Code)" }
        'cache' { return "gedownloade updategegevens beschadigd ($Code)" }
        'access' { return "bestand geblokkeerd of geen rechten ($Code)" }
        'busy' { return "Windows installeert zelf nog iets, probeer het later opnieuw ($Code)" }
        'winre' { return "de herstelpartitie van Windows is te klein of ontbreekt ($($Code -replace '-WinRE$', ''))" }
        'stack' { return "eerst een nieuwere servicing stack nodig ($Code)" }
        default { return "Windows Update-fout $Code" }
    }
}
function Test-NetworkError([string]$Code) { return (Get-ErrorGroup $Code) -eq 'net' }
function Test-PolicyError([string]$Code) { return (Get-ErrorGroup $Code) -eq 'policy' }

function Get-WsusServer {
    $key = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
    try {
        if ((Get-ItemProperty -Path "$key\AU" -ErrorAction Stop).UseWUServer -ne 1) { return '' }
        return "$((Get-ItemProperty -Path $key -ErrorAction Stop).WUServer)"
    } catch { return '' }
}
# Only applies to this search: the settings of Windows and WSUS stay as they are
function Select-Source($Searcher) {
    $wsus = Get-WsusServer
    if (-not $FromMicrosoft) {
        if ($wsus) { Write-Log "updatebron: WSUS-server $wsus" }
        return
    }
    if ($wsus) { Write-Log "WSUS-server $wsus wordt overgeslagen" }
    # If 'updates for other Microsoft products' is on, take those along too (SQL Server, Office)
    $registered = $false
    try {
        $services = (New-Object -ComObject Microsoft.Update.ServiceManager).Services
        for ($i = 0; $i -lt $services.Count; $i++) {
            if ("$($services.Item($i).ServiceID)" -eq $MicrosoftUpdateId) { $registered = $true }
        }
    } catch { Write-Log "lijst met updatebronnen niet leesbaar: $($_.Exception.Message)" }
    if ($registered) {
        $Searcher.ServerSelection = 3    # ssOthers, with the source in ServiceID
        $Searcher.ServiceID = $MicrosoftUpdateId
        Write-Log 'updatebron: Microsoft Update (Windows en andere Microsoft-producten)'
    } else {
        $Searcher.ServerSelection = 2    # ssWindowsUpdate
        Write-Log 'updatebron: Windows Update bij Microsoft'
    }
}

# Held: all words of the name are in the title, or it is the KB number
function Test-Held([string]$Title) {
    foreach ($name in $HoldList) {
        $words = @($name -split '[-\s]+' | Where-Object { $_ -and $_ -ne 'microsoft' })
        if (-not $words.Count) { continue }
        $missing = @($words | Where-Object { $Title -notmatch ('(^|[^A-Za-z0-9])' + [regex]::Escape($_) + '($|[^A-Za-z0-9])') })
        if (-not $missing.Count) { return $true }
    }
    return $false
}
function Find-Updates {
    $script:Later = 0
    $script:SecurityCount = 0
    $script:Session = New-Object -ComObject Microsoft.Update.Session
    $script:Session.ClientApplicationID = 'pve-update'
    $searcher = $script:Session.CreateUpdateSearcher()
    Select-Source $searcher
    # No drivers (Type) and no optional updates or previews (BrowseOnly)
    $found = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software' and BrowseOnly=0")
    if (@(2, 3) -notcontains [int]$found.ResultCode) { throw "zoeken eindigde met code $($found.ResultCode)" }
    if ([int]$found.ResultCode -eq 3) {       # succeeded with errors: what is missing is not in the list
        $code = 'code 3'
        try { if ($found.Warnings.Count) { $code = '0x{0:X8}' -f $found.Warnings.Item(0).HResult } } catch { Write-Verbose 'geen uitleg' }
        Add-Warning "zoeken naar updates ging maar half goed ($code), er kunnen er ontbreken"
    }
    $script:Todo = New-Object System.Collections.ArrayList
    $script:Definitions = New-Object System.Collections.ArrayList
    for ($i = 0; $i -lt $found.Updates.Count; $i++) {
        $update = $found.Updates.Item($i)
        $title = "$($update.Title)"
        $ids = @()
        for ($c = 0; $c -lt $update.Categories.Count; $c++) { $ids += "$($update.Categories.Item($c).CategoryID)".ToLower() }
        if (($ids -contains $UpgradeId) -or
            ($title -match '^(Feature update|Functie-update|Onderdelenupdate|Upgrade (to|naar)|Windows 1[01],? (version|versie))')) {
            Add-Warning "nieuwe Windows-versie niet geinstalleerd, dat is een bewuste keuze: $title"
            continue
        }
        if (Test-Held $title) {
            Add-Warning "vastgezet, dus niet bijgewerkt: $title"
            continue
        }
        $secure = @($ids | Where-Object { $SecurityIds -contains $_ }).Count -gt 0
        if ($OnlySecurity -and -not $secure -and $ids -notcontains $DefinitionId) {
            $script:Later++
            Write-Log "wacht, geen beveiliging: $title"
            continue
        }
        if ($update.InstallationBehavior.CanRequestUserInput) {
            Add-Warning "vraagt om invoer en is overgeslagen: $title"
            continue
        }
        if (-not $update.EulaAccepted) {
            if ($AcceptEula) {
                if (-not $OnlyLook) { $update.AcceptEula() }     # a check changes nothing
            } else {
                Add-Warning "vraagt akkoord met licentievoorwaarden en is overgeslagen (instelling windows_accept_eula): $title"
                continue
            }
        }
        if ($ids -contains $DefinitionId) { [void]$script:Definitions.Add($update) }
        elseif ($title -match 'Servicing Stack|Onderhoudsstack') {
            [void]$script:Todo.Insert(0, $update)     # the rest may need it
            if ($secure) { $script:SecurityCount++ }
        }
        else {
            [void]$script:Todo.Add($update)
            if ($secure) { $script:SecurityCount++ }
        }
        $what = 'beschikbaar'
        if ($secure) { $what = 'beschikbaar, beveiliging' }       # the title does not say so: 'Cumulative Update'
        Write-Log "${what}: $title"
    }
}
function Test-InstallerBusy {
    try { return [bool](New-Object -ComObject Microsoft.Update.Session).CreateUpdateInstaller().IsBusy } catch { return $false }
}
function Get-UpdateKey($Update) { return "$($Update.Identity.UpdateID)".ToLower() }
# Waits a minute and a half at most; Stop-Service itself waits for a stuck service without end
function Stop-Bounded([string]$Name) {
    try {
        $service = Get-Service -Name $Name -ErrorAction Stop
        if ("$($service.Status)" -eq 'Stopped') { return }
        $service.Stop()     # also stops what depends on it
        $service.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(90))
    } catch { Write-Log "service $Name stopt niet: $($_.Exception.Message)" }
}
function Get-CacheFolder { return @((Join-Path $env:SystemRoot 'SoftwareDistribution'), (Join-Path $env:SystemRoot 'System32\catroot2')) }
# The old cache may be gigabytes in size and is no longer needed for anything
function Remove-OldCache {
    foreach ($target in (Get-CacheFolder)) {
        foreach ($old in @(Get-Item -Path "$target.pve-update*" -Force -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })) {
            try {
                Remove-Item -LiteralPath $old -Recurse -Force
                Write-Log "$old opgeruimd"
            } catch { Write-Log "$old niet op te ruimen: $($_.Exception.Message)" }
        }
    }
}
# Returns whether the cache really starts afresh
function Reset-WindowsUpdate {
    Write-Log 'Windows Update-onderdelen opnieuw opbouwen'
    $fresh = $true
    Remove-OldCache
    # Services that depend on these three stop with them; start those again later
    $dependents = @(Get-Service -Name 'bits', 'wuauserv', 'cryptsvc' -DependentServices -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq 'Running' } | ForEach-Object { $_.Name })
    try {
        foreach ($name in 'bits', 'wuauserv', 'cryptsvc') { Stop-Bounded $name }
        foreach ($target in (Get-CacheFolder)) {
            try {
                $name = (Split-Path $target -Leaf) + '.pve-update'
                # A virus scanner may hold on to the previous one: that must not stop this one from making way
                if (Test-Path -LiteralPath "$target.pve-update") { $name += '-' + (Get-Date -Format 'yyyyMMddHHmmss') }
                if (Test-Path -LiteralPath $target) { Rename-Item -LiteralPath $target -NewName $name }
            } catch {
                Write-Log "$target niet hernoemd: $($_.Exception.Message)"
                if ($target -like '*SoftwareDistribution') { $fresh = $false }
            }
        }
    } finally {
        foreach ($name in @('cryptsvc', 'bits', 'wuauserv') + $dependents) { Start-Service $name -ErrorAction SilentlyContinue }
    }
    Set-State 'changed' 1
    Remove-OldCache
    return $fresh
}
function Invoke-Native([string]$File, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'   # stderr of a program is not an error here
    $output = & $File @Arguments 2>&1 | Out-String
    $code = $LASTEXITCODE
    $tail = @(($output -replace "`0", '') -split '[\r\n]+' | Where-Object { $_.Trim() }) | Select-Object -Last 4
    Write-Log ("{0} {1}: code {2}`n{3}" -f $File, ($Arguments -join ' '), $code, ($tail -join "`n"))
    return $code
}
# ---------- what Windows itself says about the error ----------
# Last part of CBS.log, the log of the Windows components, from a point in time
function Get-CbsLine([datetime]$Since) {
    $path = Join-Path $env:SystemRoot 'Logs\CBS\CBS.log'
    if (-not (Test-Path -LiteralPath $path)) { return @() }
    $from = Format-Time $Since 'yyyy-MM-dd HH:mm:ss'
    $lines = New-Object System.Collections.ArrayList
    try {
        $size = (Get-Item -LiteralPath $path).Length
        $text = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String((Read-SharedBase64 $path ([Math]::Max(0, $size - 6000000)) 6000000)))
        $recent = $false
        foreach ($line in ($text -split '\r?\n')) {
            # Lines without a time belong to the line above
            if ($line -match '^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d') { $recent = [string]::CompareOrdinal($Matches[0], $from) -ge 0 }
            if ($recent -and $line) { [void]$lines.Add($line) }
        }
    } catch { Write-Log "CBS.log niet leesbaar: $($_.Exception.Message)" }
    return $lines.ToArray()
}
# Which components are damaged? For an update the name holds the KB number or the build number
function Get-DamagedPart([datetime]$Since) {
    $names = @()
    foreach ($line in (Get-CbsLine $Since)) {
        $name = ''
        if ($line -match '\(p\)\s+(CSI|CBS) [\w ]+?\s+\(\w\)\s+(\S.*)$') {
            $name = $Matches[2]
            if ($name -like '(Fixed)*') { continue }
        }
        elseif ($line -match '\[SR\] Repair(ed|ing) .*"([^"]+)"') {     # repaired after all
            $good = $Matches[2]
            $names = @($names | Where-Object { $_ -ne $good })
            continue
        }
        elseif ($line -match '\[SR\] Cannot repair member file.*?"([^"]+)"') { $name = $Matches[1] }
        elseif ($line -match '(, Error |ERROR_SXS_|manifest missing|store corruption)' -and $line -match '(Package_for_[^\s,''"\]]+)') { $name = $Matches[1] }
        if (-not $name) { continue }
        $name = $name.Trim()
        if ($name -match '^Package_for_(\w+?)~.*~~([\d.]+)') {
            $name = $Matches[1]
            if ($name -eq 'RollupFix') { $name = "cumulatieve update $($Matches[2])" }
        } elseif ($name -match '([^\\]+\.\w{2,4})$') { $name = $Matches[1] }
        elseif ($name -match '^([^~]+)~') { $name = $Matches[1] }
        if ($name.Length -gt 60) { $name = $name.Substring(0, 60) }
        if ($names -notcontains $name) { $names += $name }
    }
    return $names
}
# Failed updates from the history and the event log, newest first; what succeeded later does not count
function Get-PastFailures {
    $found = @()
    $since = (Get-Date).AddDays(-60)
    $noise = 'KB2267602|Security Intelligence|beveiligingsupdate voor Microsoft Defender|Defender Antivirus'
    try {
        $searcher = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
        $total = $searcher.GetTotalHistoryCount()
        $good = @()
        if ($total -gt 0) {
            $history = $searcher.QueryHistory(0, [Math]::Min($total, 100))
            for ($i = 0; $i -lt $history.Count; $i++) {
                $item = $history.Item($i)
                $title = "$($item.Title)"
                if ([int]$item.ResultCode -eq 2) { $good += $title; continue }
                if (@(4, 5) -notcontains [int]$item.ResultCode -or $title -match $noise -or $good -contains $title -or $item.Date -lt $since) { continue }
                if (@($found | Where-Object { $_.Title -eq $title }).Count) { continue }
                $found += @{ Code = ('0x{0:X8}' -f [int]$item.HResult); Title = $title; When = (Format-Time $item.Date 'yyyy-MM-dd') }
            }
        }
    } catch { Write-Log "updategeschiedenis niet leesbaar: $($_.Exception.Message)" }
    foreach ($entry in @(Get-UpdateEvent $since | Select-Object -First 30)) {
        if ($entry.Text -match $noise -or @($found | Where-Object { $_.Code -eq $entry.Code -or $entry.Text.Contains($_.Title) }).Count) { continue }
        $found += @{ Code = $entry.Code; Title = '(gebeurtenislogboek)'; When = $entry.When }
    }
    return @($found | Select-Object -First 10)
}
# 20 = installing failed, 25 = searching failed, 31 = downloading failed
function Get-UpdateEvent([datetime]$Since) {
    try {
        $filter = @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WindowsUpdateClient'; Id = 20, 25, 31; StartTime = $Since }
        foreach ($entry in @(Get-WinEvent -FilterHashtable $filter -MaxEvents 100 -ErrorAction Stop)) {
            if ("$($entry.Message)" -match '0x([0-9A-Fa-f]{8})') {
                [pscustomobject]@{ Code = '0x' + $Matches[1].ToUpper(); Text = "$($entry.Message)"; When = (Format-Time $entry.TimeCreated 'yyyy-MM-dd') }
            }
        }
    } catch { Write-Verbose 'geen gebeurtenissen' }
}
# The real cause behind a meaningless code
function Get-RealCode([string]$Code, [datetime]$Since) {
    if (-not (Test-VagueCode $Code)) { return $Code }
    $lines = @(Get-CbsLine $Since)
    for ($i = $lines.Count - 1; $i -ge 0; $i--) {
        if ($lines[$i] -match ', Error ' -and $lines[$i] -match '0x([89][0-9A-Fa-f]{7})') {
            $deep = '0x' + $Matches[1].ToUpper()
            if ((Get-ErrorGroup $deep) -ne 'other' -and -not (Test-VagueCode $deep)) { return $deep }
        }
    }
    foreach ($entry in @(Get-UpdateEvent $Since)) {
        if ((Get-ErrorGroup $entry.Code) -ne 'other' -and -not (Test-VagueCode $entry.Code)) { return $entry.Code }
    }
    return $Code
}
function Get-ProxyServer {
    try {
        $output = & netsh.exe winhttp show proxy 2>&1 | Out-String
        if ($output -match ':\s+((?:https?=)?[\w.-]+:\d{2,5})') { return $Matches[1] }
    } catch { Write-Verbose 'geen proxy' }
    return ''
}

# ---------- one way out for the whole Windows ----------
# Searching listens to netsh, downloading to the settings of whoever is signed in. So it is set for the machine as a whole, and what was there is
# written down first: Restore-WayOut puts back exactly that, and takes away what was not there. Used for a copy, see rehearse.py; there it never has to go back.
$WayFile = Join-Path $BaseDir 'way.json'
$WayNet = 'Microsoft\Windows\CurrentVersion\Internet Settings'
function Get-WayValue([string]$Address) {
    return @(
        @{ Key = "SOFTWARE\Policies\$WayNet"; Name = 'ProxySettingsPerUser'; Kind = 'DWord'; Value = 0 },
        @{ Key = "SOFTWARE\$WayNet"; Name = 'ProxyEnable'; Kind = 'DWord'; Value = 1 },
        @{ Key = "SOFTWARE\$WayNet"; Name = 'ProxyServer'; Kind = 'String'; Value = $Address },
        @{ Key = "SOFTWARE\$WayNet"; Name = 'ProxyOverride'; Kind = 'String'; Value = '<local>' },
        @{ Key = 'SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization'; Name = 'DODownloadMode'; Kind = 'DWord'; Value = 99 },
        @{ Key = "SOFTWARE\$WayNet\Connections"; Name = 'WinHttpSettings'; Kind = '' },          # netsh writes these two itself
        @{ Key = "SOFTWARE\Wow6432Node\$WayNet\Connections"; Name = 'WinHttpSettings'; Kind = '' },
        @{ Key = "SOFTWARE\$WayNet"; Name = 'MigrateProxy'; Kind = '' },                          # and these Windows, as soon as one of its programs goes out
        @{ Key = "SOFTWARE\$WayNet\Connections"; Name = 'DefaultConnectionSettings'; Kind = '' },
        @{ Key = "SOFTWARE\$WayNet\Connections"; Name = 'SavedLegacySettings'; Kind = '' },
        @{ Key = "SOFTWARE\Wow6432Node\$WayNet\Connections"; Name = 'DefaultConnectionSettings'; Kind = '' },
        @{ Key = "SOFTWARE\Wow6432Node\$WayNet\Connections"; Name = 'SavedLegacySettings'; Kind = '' })
}
function Save-WayOut {
    if (Test-Path -LiteralPath $WayFile) { return }       # set twice: what was there before the first time counts
    $was = foreach ($item in (Get-WayValue '')) {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($item.Key)
        $row = @{ Key = $item.Key; Name = $item.Name; HadKey = [bool]$key; Had = $false; Kind = ''; Value = '' }
        if ($key) {
            if ($key.GetValueNames() -contains $item.Name) {
                $value = $key.GetValue($item.Name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                $row.Had = $true
                $row.Kind = "$($key.GetValueKind($item.Name))"
                if ($row.Kind -eq 'Binary') { $value = [Convert]::ToBase64String($value) }
                $row.Value = $value
            }
            $key.Dispose()
        }
        $row
    }
    Write-Shared $WayFile (ConvertTo-Json @{ Was = @($was) } -Depth 4) $false
}
function Restart-WayService {
    foreach ($name in 'wuauserv', 'DoSvc', 'BITS') {
        $on = "$((Get-Service -Name $name -ErrorAction SilentlyContinue).Status)" -eq 'Running'
        Stop-Bounded $name
        if ($on) { try { Start-Service $name } catch { Write-Log "service $name start niet: $($_.Exception.Message)" } }
    }
}
function Set-WayOut([string]$Address) {
    if ($Address -notmatch '^[\w.-]+:\d{2,5}$') { throw 'way: geef adres:poort' }
    Save-WayOut
    try {
        foreach ($item in (Get-WayValue $Address)) {
            if (-not $item.Kind) { continue }
            $key = [Microsoft.Win32.Registry]::LocalMachine.CreateSubKey($item.Key)
            $key.SetValue($item.Name, $item.Value, [Microsoft.Win32.RegistryValueKind]$item.Kind)
            $key.Dispose()
        }
        if (Invoke-Native 'netsh.exe' @('winhttp', 'set', 'proxy', $Address, '<local>')) { throw 'netsh weigert de proxy' }
    } catch {
        Restore-WayOut
        throw
    }
    Restart-WayService
}
function Restore-WayOut {
    if (-not (Test-Path -LiteralPath $WayFile)) { return }
    foreach ($row in (Read-SharedText $WayFile | ConvertFrom-Json).Was) {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($row.Key, $true)
        if ($row.Had) {
            if (-not $key) { $key = [Microsoft.Win32.Registry]::LocalMachine.CreateSubKey($row.Key) }
            $value = $row.Value
            if ($row.Kind -eq 'Binary') { $value = [Convert]::FromBase64String($value) }
            $key.SetValue($row.Name, $value, [Microsoft.Win32.RegistryValueKind]$row.Kind)
        } elseif ($key) { $key.DeleteValue($row.Name, $false) }
        if ($key) {
            $empty = -not $key.ValueCount -and -not $key.SubKeyCount
            $key.Dispose()
            if ($empty -and -not $row.HadKey) { [Microsoft.Win32.Registry]::LocalMachine.DeleteSubKey($row.Key, $false) }
        }
    }
    Remove-Item -LiteralPath $WayFile -Force
    Restart-WayService
}

# ---------- DISM and its source ----------
# A Windows ISO in a CD drive or on a disk, of the same version as this Windows
function Find-ImageSource {
    $now = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue
    $build = "$($now.CurrentBuild)"
    if (-not $build) { return '' }
    # These versions are a small addition to an older one: their ISO carries the number of that older one
    $base = @{ '18363' = '18362'; '19042' = '19041'; '19043' = '19041'; '19044' = '19041'; '19045' = '19041'; '22631' = '22621'; '26200' = '26100' }
    if ($base[$build]) { $build = "($build|$($base[$build]))" }
    $best = ''
    $score = 0
    foreach ($volume in @(Get-Volume -ErrorAction SilentlyContinue | Where-Object { $_.DriveLetter })) {
        foreach ($kind in 'wim', 'esd') {
            $path = "$($volume.DriveLetter):\sources\install.$kind"
            if (-not (Test-Path -LiteralPath $path)) { continue }
            try {
                foreach ($image in @(Get-WindowsImage -ImagePath $path -ErrorAction Stop)) {
                    $detail = Get-WindowsImage -ImagePath $path -Index $image.ImageIndex -ErrorAction Stop
                    if ("$($detail.Version)" -notmatch "^\d+\.\d+\.$build(\.|$)") { continue }
                    $points = 1
                    if ("$($detail.InstallationType)" -eq "$($now.InstallationType)") { $points += 2 }
                    if (("$($detail.EditionId)" -replace 'Eval$', '') -eq ("$($now.EditionID)" -replace 'Eval$', '')) { $points += 1 }
                    if ($points -gt $score) {
                        $score = $points
                        $best = '{0}:{1}:{2}' -f $kind.ToUpperInvariant(), $path, $image.ImageIndex
                    }
                }
            } catch { Write-Verbose "$path is niet leesbaar" }
        }
    }
    return $best
}
# Nothing found: the host looks for an ISO in the storage and puts it in the CD drive
function Wait-ImageSource {
    $answer = Join-Path $WorkDir 'answer'
    if (Test-Path -LiteralPath $answer) { Remove-Item -LiteralPath $answer -Force }
    Write-Log 'vraagt de Proxmox-host om een Windows-ISO van dezelfde versie'
    Set-State 'need' 'source'
    for ($wait = 0; $wait -lt 180; $wait++) {
        if ((Test-Path -LiteralPath $answer) -and (Read-SharedText $answer)) {
            $script:NoDrive = (Read-SharedText $answer) -eq 'geencd'
            break
        }
        Start-Sleep -Seconds 5
    }
    $State.Remove('need')
    Save-State
    return (Find-ImageSource)
}
# With a WSUS server DISM gets its files there, and it usually does not have them. Only if Microsoft
# is the chosen source, and only while DISM runs; a policy of your own stays in place.
function Set-ServicingPolicy {
    if (-not $FromMicrosoft -or -not (Get-WsusServer)) { return }
    $current = Get-ItemProperty -Path $ServicingKey -ErrorAction SilentlyContinue
    if ($current -and "$($current.RepairContentServerSource)") { return }
    try {
        Write-Shared (Join-Path $BaseDir 'servicing.temp') '1' $false
        if (-not (Test-Path $ServicingKey)) { [void](New-Item -Path $ServicingKey -Force) }
        Set-ItemProperty -Path $ServicingKey -Name 'RepairContentServerSource' -Value 2 -Type DWord
        Write-Log 'DISM haalt herstelbestanden tijdelijk bij Microsoft in plaats van WSUS'
    } catch { Write-Log "herstelbron niet te wijzigen: $($_.Exception.Message)" }
}
function Restore-ServicingPolicy {
    $marker = Join-Path $BaseDir 'servicing.temp'
    if (-not (Test-Path -LiteralPath $marker)) { return }
    Remove-ItemProperty -Path $ServicingKey -Name 'RepairContentServerSource' -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $marker -Force
}
function Invoke-RestoreHealth([string]$Source) {
    $arguments = @('/Online', '/Cleanup-Image', '/RestoreHealth', '/NoRestart')
    if ($Source) { $arguments += "/Source:$Source" }
    Set-ServicingPolicy
    try { $code = Invoke-Native 'dism.exe' $arguments } finally { Restore-ServicingPolicy }
    if ($code -eq 3010) { Set-State 'reboot' 1 }
    return $code
}
# DISM returns an ordinary Windows error as a bare number, for example 14098 for 0x80073712
function Get-DismCode($Code) {
    if ($Code -gt 0 -and $Code -le 65535) { return ('0x8007{0:X4}' -f [int]$Code) }
    return ('0x{0:X8}' -f $Code)
}
function Repair-Image {
    $begin = Get-Date
    $code = Invoke-RestoreHealth ''
    $hex = Get-DismCode $code
    # Files to repair with are missing or cannot be fetched, whatever code this Windows has for that: then from a Windows ISO
    if (@(0, 3010) -notcontains $code -and @('space', 'pending', 'busy', 'access') -notcontains (Get-ErrorGroup $hex)) {
        $script:ImageSource = Find-ImageSource
        if (-not $script:ImageSource) { $script:ImageSource = Wait-ImageSource }
        if ($script:ImageSource) {
            Write-Log "Windows herstellen met $($script:ImageSource)"
            $begin = Get-Date
            $code = Invoke-RestoreHealth $script:ImageSource
        }
    }
    $script:ImageOk = @(0, 3010) -contains $code
    if (-not $script:ImageOk) {
        $script:DamagedParts = @(Get-DamagedPart $begin)
        Add-Warning "DISM kon het Windows-onderdelenarchief niet herstellen ($(Get-DismCode $code))"
    }
}

# ---------- repairs ----------
# Services an update needs. Disabled means nothing works; disabling Windows Update itself is a choice.
function Repair-Service {
    $changed = $false
    foreach ($pair in 'bits=demand', 'cryptsvc=auto', 'msiserver=demand', 'TrustedInstaller=demand') {
        $name, $start = $pair -split '='
        $service = Get-CimInstance Win32_Service -Filter "Name='$name'" -ErrorAction SilentlyContinue
        if (-not $service -or "$($service.StartMode)" -ne 'Disabled') { continue }
        if ((Invoke-Native 'sc.exe' @('config', $name, 'start=', $start)) -eq 0) {
            $changed = $true
            Set-State 'changed' 1
            Add-Warning "service $name was uitgeschakeld en is weer aangezet, updates hebben hem nodig"
        } else { Add-Warning "service $name is uitgeschakeld en niet aan te zetten, waarschijnlijk door een beleid (GPO)" }
    }
    return $changed
}
function Get-FreeSpace { return (Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'").FreeSpace }
# Does a repair once per run. Returns whether something happened, so whether trying again makes sense.
function Invoke-RepairStep([string]$Step) {
    if ($Did.ContainsKey($Step)) { return $false }
    $Did[$Step] = $false
    switch ($Step) {
        'services' {
            Set-Phase 'services nakijken'
            $Did[$Step] = [bool](Repair-Service)
        }
        'reset' {
            if (Test-InstallerBusy) { Write-Log 'Windows installeert zelf nog iets, cache blijft staan'; break }
            Set-Phase 'Windows Update repareren'
            $Did[$Step] = [bool](Reset-WindowsUpdate)
        }
        'room' {
            if ((Get-FreeSpace) -ge 6GB) { break }
            Set-Phase 'ruimte maken'
            Set-State 'changed' 1
            [void](Invoke-Native 'dism.exe' @('/Online', '/Cleanup-Image', '/StartComponentCleanup', '/NoRestart'))
            $Did[$Step] = $true
        }
        'image' {
            Set-Phase 'Windows repareren'
            Set-State 'changed' 1
            Repair-Image
            $Did[$Step] = $true
        }
        'sfc' {
            Set-Phase 'systeembestanden nalopen'
            Set-State 'changed' 1
            $begin = Get-Date
            [void](Invoke-Native 'sfc.exe' @('/scannow'))
            $script:SfcParts = @(Get-DamagedPart $begin | Where-Object { $_ })
            $script:DamagedParts = @(@($script:DamagedParts) + $script:SfcParts | Where-Object { $_ } | Select-Object -Unique)
            $Did[$Step] = $true
        }
        'again' {
            Start-Sleep -Seconds 60
            $Did[$Step] = $true
        }
    }
    return $Did[$Step]
}
# Order per kind of error: first what fits best, then the rest
function Get-NextStep($Codes) {
    foreach ($code in $Codes) {
        $plan = switch (Get-ErrorGroup $code) {
            'net' { 'again' }
            'policy' { }
            'winre' { }
            'busy' { 'again' }
            'pending' { 'services' }
            'space' { 'room', 'reset' }
            'service' { 'services', 'reset', 'image', 'sfc' }
            'store' { 'image', 'sfc', 'reset' }
            'stack' { 'again', 'reset' }
            'msi' { 'services', 'again', 'image', 'sfc', 'reset' }
            default { 'services', 'reset', 'image', 'sfc' }
        }
        foreach ($step in @($plan)) { if ($step -and -not $Did.ContainsKey($step)) { return $step } }
    }
    return ''
}
function Get-DoneText {
    $names = @{ services = 'services aangezet'; reset = 'updatecache opnieuw opgebouwd'; room = 'ruimte gemaakt'; image = 'DISM'; sfc = 'sfc' }
    if ($script:ImageSource) { $names['image'] = 'DISM met Windows-ISO' }
    $done = @('services', 'room', 'reset', 'image', 'sfc' | Where-Object { $Did[$_] } | ForEach-Object { $names[$_] })
    if (-not $done.Count) { return 'opnieuw geprobeerd' }
    return ($done -join ', ')
}
function Get-RealFailures([string[]]$Skip) { return @($script:Failures | Where-Object { $Skip -notcontains $_.Title }) }

# If repairing did not help, do not repeat it every night: only after a week, or if someone chooses Repair
function Get-TriedFile { return (Join-Path $BaseDir 'repair.last') }
function Save-Tried([string]$What) { Write-Quiet (Get-TriedFile) ((Format-Time (Get-Date) 'yyyy-MM-dd') + "`n" + $What) $false }
function Clear-Tried { if (Test-Path -LiteralPath (Get-TriedFile)) { Remove-Item -LiteralPath (Get-TriedFile) -Force } }
function Test-TriedBefore([string]$What) {
    if (-not (Test-Path -LiteralPath (Get-TriedFile))) { return $false }
    $day, $old = (Read-SharedText (Get-TriedFile)) -split "`n", 2
    # A day that is still to come: the clock was wrong then, and that would hold for years
    if ([string]::CompareOrdinal($day, (Format-Time (Get-Date) 'yyyy-MM-dd')) -gt 0) { return $false }
    return $old -eq $What -and [string]::CompareOrdinal($day, (Format-Time (Get-Date).AddDays(-7) 'yyyy-MM-dd')) -gt 0
}
# Failed updates: repair what fits the error, try again, and so on until it works or everything has been done
function Repair-Failures([string]$Mode, [string[]]$Skip) {
    $left = @(Get-RealFailures $Skip)
    if (-not $left.Count -or $script:RestartFirst -or $script:Blocked) { return }
    $about = (@($left | ForEach-Object { "$($_.Code) $($_.Key)" }) | Sort-Object) -join ';'
    if ($Mode -ne 'repair' -and (Test-TriedBefore $about)) {
        Add-Warning 'repareren hielp deze week al niet en is niet herhaald, kies Repareren om het toch opnieuw te proberen'
        return
    }
    $first = @($left | ForEach-Object { $_.Code } | Select-Object -Unique) -join ', '
    $before = $script:Installed
    while ($left.Count -and -not $script:RestartFirst -and -not $script:Blocked) {
        $step = Get-NextStep @($left | ForEach-Object { $_.Code })
        if (-not $step) { break }
        if (-not (Invoke-RepairStep $step)) { continue }
        $old = $script:Failures
        if ($step -eq 'reset') {
            # The cache is empty, so the old search results can no longer be used
            Set-Phase 'updates zoeken'
            try { Find-Updates } catch {
                Write-Log "zoeken mislukt: $(Get-ErrorCode $_) $($_.Exception.Message)"
                break
            }
        }
        $retry = @($left | ForEach-Object { $_.Update })
        if ($step -eq 'reset') {
            $retry = @(@($script:Todo) | Where-Object { $script:DoneIds -notcontains (Get-UpdateKey $_) })
        }
        Set-Phase 'updaten'
        Install-Updates $retry
        foreach ($item in @($old | Where-Object { $Skip -contains $_.Title })) { [void]$script:Failures.Add($item) }
        $left = @(Get-RealFailures $Skip)
    }
    if ($script:RestartFirst -or $script:Blocked) { return }     # continue after the restart
    $solved = $script:Installed - $before
    if ($solved -gt 0) { Add-Warning "Windows Update hersteld na fout ${first}, $solved alsnog bijgewerkt: $(Get-DoneText)" }
    elseif (-not $left.Count) { Add-Warning "Windows Update hersteld na fout ${first}, de update is niet meer nodig: $(Get-DoneText)" }
    $script:Healed = $solved -gt 0 -or -not $left.Count
    if (-not $left.Count) { Clear-Tried; return }
    if (@($left | Where-Object { (Get-ErrorGroup $_.Code) -eq 'pending' }).Count) { Set-State 'reboot' 1; return }
    if ((Get-DoneText) -eq 'opnieuw geprobeerd') { return }
    Save-Tried ((@($left | ForEach-Object { "$($_.Code) $($_.Key)" }) | Sort-Object) -join ';')
    Add-Warning "al geprobeerd: $(Get-DoneText)"
}
# What remains if the script cannot solve it
function Write-Damage {
    $parts = @($script:DamagedParts)
    if (-not $parts.Count) { return }
    $text = @($parts | Select-Object -First 3) -join ', '
    if ($parts.Count -gt 3) { $text += " en nog $($parts.Count - 3)" }
    Add-Warning "beschadigd in Windows: $text"
}
function Write-Advice([string]$Code) {
    Write-Damage
    if ($Code -eq '0x800F0922') {
        foreach ($volume in @(Get-CimInstance Win32_Volume -Filter 'SystemVolume=True' -ErrorAction SilentlyContinue)) {
            if ($volume.Capacity -and $volume.FreeSpace -lt 30MB) {
                Add-Warning "de opstartpartitie heeft nog maar $([int]($volume.FreeSpace / 1MB)) MB vrij, dat kan updates tegenhouden"
            }
        }
    }
    $group = Get-ErrorGroup $Code
    if ($group -eq 'access') { Add-Warning 'vervolg: sluit C:\Windows\SoftwareDistribution en WinSxS uit in de virusscanner en probeer het opnieuw' }
    elseif ($group -eq 'stack') { Add-Warning 'vervolg: installeer eerst de nieuwste servicing stack uit de Microsoft Update-catalogus' }
    elseif ($group -eq 'winre') { Add-Warning 'vervolg: maak de herstelpartitie 250 MB groter, Microsoft legt uit hoe in KB5028997' }
    elseif ($group -eq 'busy') { return }
    elseif ($group -eq 'pending') { Add-Warning 'vervolg: herstart deze Windows en kies daarna Repareren' }
    elseif (-not $script:ImageOk -or ($group -eq 'store' -and $Did['image'])) {
        $os = Get-CimInstance Win32_OperatingSystem
        $name = "$($os.Caption) (build $($os.BuildNumber))" -replace '^Microsoft ', ''
        if (-not $script:ImageOk -and -not $script:ImageSource) {
            if ($script:NoDrive) { return }
            Add-Warning "vervolg: zet de ISO van $name bij de ISO-images in Proxmox en kies Repareren"
            return
        }
        $care = 'maak eerst een backup'
        if ($os.ProductType -eq 2) { $care = 'dit is een domeincontroller, volg daarvoor de aanpak van Microsoft' }
        Add-Warning "vervolg: reparatie-upgrade met de ISO van $name, $care"
    }
}
function Install-Updates($List) {
    $script:Failures = New-Object System.Collections.ArrayList
    $script:RestartFirst = $false
    $done = 0
    $number = 0
    foreach ($update in $List) {
        $title = "$($update.Title)"
        Set-State 'pct' ([int](100 * $number / $List.Count))
        $number++
        $code = ''
        $begin = Get-Date
        try {
            $single = New-Object -ComObject Microsoft.Update.UpdateColl
            [void]$single.Add($update)
            if (-not $update.IsDownloaded) {
                Write-Log "downloaden: $title"
                $downloader = $script:Session.CreateUpdateDownloader()
                $downloader.Updates = $single
                $answer = $downloader.Download()
                if (@(2, 3) -notcontains [int]$answer.ResultCode) {
                    $code = '0x{0:X8}' -f $answer.HResult       # often only 'all updates failed'; the update itself says why
                    try { if ($answer.GetUpdateResult(0).HResult) { $code = '0x{0:X8}' -f $answer.GetUpdateResult(0).HResult } } catch { Write-Verbose 'geen uitleg' }
                }
            }
            if (-not $code) {
                $installer = $script:Session.CreateUpdateInstaller()
                try { $installer.ForceQuiet = $true } catch { Write-Log 'ForceQuiet niet beschikbaar' }
                for ($wait = 0; $installer.IsBusy -and $wait -lt 120; $wait++) { Start-Sleep -Seconds 15 }
                $script:Blocked = [bool]$installer.IsBusy
            }
            if ($script:Blocked) { $code = '0x80240016' }
            if (-not $code) {
                if ($installer.RebootRequiredBeforeInstallation) {
                    $script:RestartFirst = $true
                    Write-Log 'Windows wil eerst herstarten voordat er meer bij kan'
                    break
                }
                Write-Log "installeren: $title"
                Set-State 'changed' 1
                $installer.Updates = $single
                $answer = $installer.Install()
                if (@(2, 3) -contains [int]$answer.ResultCode) {
                    $done++
                    if ($script:Todo -contains $update) { $script:DoneIds += Get-UpdateKey $update }
                }
                else { $code = '0x{0:X8}' -f $answer.GetUpdateResult(0).HResult }
            }
        } catch { $code = Get-ErrorCode $_ }
        # 80240017: no longer applicable because of an earlier update
        if ($code -eq '0x80240017') { Write-Log "niet meer nodig: $title" }
        if ($code -and $code -ne '0x80240017') {
            Write-Log "mislukt ($code): $title"
            $real = Get-RealCode $code $begin
            # The update of the recovery environment only says 'failed'. Then the recovery partition is too small, and repairing does not help
            if ($real -eq '0x80070643' -and $title -match 'Recovery Environment|KB(5034439|5034440|5034441|5042320|5042321|5048239|5057589)') { $real = "$real-WinRE" }
            if ($real -ne $code) { Write-Log "volgens de logboeken van Windows is de oorzaak $real" }
            [void]$script:Failures.Add(@{ Update = $update; Code = $real; Title = $title; Key = Get-UpdateKey $update })
        }
        if ($script:Blocked) { break }     # the next one would wait another half hour
    }
    $script:Installed += $done
}

# ---------- health ----------
function Test-RebootPending {
    try { if ((New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired) { return $true } } catch { Write-Verbose 'geen SystemInfo' }
    $root = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion'
    return (Test-Path "$root\Component Based Servicing\RebootPending") -or (Test-Path "$root\WindowsUpdate\Auto Update\RebootRequired")
}
function Test-OnDemand([string]$Name) { return Test-Path "HKLM:\SYSTEM\CurrentControlSet\Services\$Name\TriggerInfo" }
function Get-RunningServices {
    # Services that Windows itself starts and stops on demand say nothing
    $noise = '^(edgeupdate|gupdate|GoogleUpdater|sppsvc|TrustedInstaller|wuauserv|BITS|UsoSvc|MapsBroker|WaaSMedicSvc|RemoteRegistry|clr_optimization)|_[0-9a-f]{4,8}$'
    Get-CimInstance Win32_Service -Filter "StartMode='Auto' and State='Running'" |
        Where-Object { $_.Name -notmatch $noise -and -not (Test-OnDemand $_.Name) } |
        ForEach-Object { $_.Name } | Sort-Object -Unique
}
function Get-OpenPorts {
    # 7680 is the download service of Windows Update itself, which comes and goes on demand
    Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPort -lt 32768 -and $_.LocalPort -ne 7680 } | ForEach-Object { "$($_.LocalPort)" } | Sort-Object -Unique
}
function Save-Baseline {
    Write-Quiet (Join-Path $BaseDir 'services.base') (@(Get-RunningServices) -join "`n") $false
    Write-Quiet (Join-Path $BaseDir 'ports.base') (@(Get-OpenPorts) -join "`n") $false
}
function Get-HealthProblems {
    $problems = @()
    # Everything that runs, whatever its way of starting: an update may change that while the service is fine
    $nowServices = @(Get-CimInstance Win32_Service -Filter "State='Running'" | ForEach-Object { $_.Name })
    $nowPorts = @(Get-OpenPorts)
    $lost = @((Read-SharedText (Join-Path $BaseDir 'services.base')) -split "`n" | Where-Object {
            $_ -and $nowServices -notcontains $_ -and -not (Test-OnDemand $_) })
    $closed = @((Read-SharedText (Join-Path $BaseDir 'ports.base')) -split "`n" | Where-Object { $_ -and $nowPorts -notcontains $_ })
    if ($lost.Count) { $problems += "service draait niet meer: $($lost -join ' ')" }
    if ($closed.Count) { $problems += "poort luistert niet meer: $($closed -join ' ')" }
    return $problems
}

# ---------- what must work according to the owner ----------
# The code a web address answers with, or nothing. Its own certificate is fine, and it is not followed to another address
function Get-WebCode([string]$Address) {
    try {
        $allowed = [Net.ServicePointManager]::SecurityProtocol       # 0: Windows itself chooses, that is better still
        if ([int]$allowed) { [Net.ServicePointManager]::SecurityProtocol = $allowed -bor [Net.SecurityProtocolType]::Tls12 }
    } catch { Write-Verbose 'geen TLS 1.2' }
    $response = $null
    try {
        # A script block as the check of a certificate has no runspace on the thread that asks for it, compiled code has no need for one
        if (-not ('NightshiftTrust' -as [type])) {
            $callback = 'System.Net.Security.RemoteCertificateValidationCallback'
            Add-Type -TypeDefinition "public static class NightshiftTrust { public static $callback Any() { return delegate { return true; }; } }"
        }
        $request = [Net.WebRequest]::Create($Address)
        $request.ServerCertificateValidationCallback = [NightshiftTrust]::Any()
        $request.AllowAutoRedirect = $false
        $request.Proxy = $null
        $request.Timeout = 10000
        $request.ReadWriteTimeout = 10000
        $request.UserAgent = 'nightshift'
        $response = $request.GetResponse()
        return "$([int]$response.StatusCode)"
    } catch {
        $problem = $_.Exception
        while ($problem -and $problem -isnot [Net.WebException]) { $problem = $problem.InnerException }
        if ($problem -and $problem.Response) { return "$([int]$problem.Response.StatusCode)" }
        return ''
    } finally { if ($response) { $response.Close() } }
}
function Get-WorkAnswer([string]$Item) {
    $kind, $value = $Item -split ':', 2
    if ($kind -eq 'http' -or $kind -eq 'https') { return Get-WebCode $Item }
    $found = @()
    if ($kind -eq 'tcp') { $found = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { "$($_.LocalPort)" -eq $value }) }
    elseif ($kind -eq 'service') {      # by its short name or the one on the screen
        $found = @(Get-CimInstance Win32_Service -Filter "State='Running'" | Where-Object { $_.Name -eq $value -or $_.DisplayName -eq $value })
    } else { return '?' }
    if ($found.Count) { return 'yes' }
    return 'no'
}

# ---------- removing software (only what was chosen for it) ----------
function Get-InstalledApp([string]$Pattern) {
    $roots = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'
    foreach ($root in $roots) {
        foreach ($key in @(Get-ChildItem -Path $root -ErrorAction SilentlyContinue)) {
            $name = "$($key.GetValue('DisplayName'))".Trim()
            if (-not $name -or $name -notmatch $Pattern) { continue }
            # Parts and separate updates of another program are not in the list of Windows itself
            $part = ("$($key.GetValue('SystemComponent'))" -eq '1') -or [bool]$key.GetValue('ParentKeyName')
            [pscustomobject]@{ Id = "$($key.PSChildName)"; Name = $name; Part = $part
                Command = "$($key.GetValue('UninstallString'))"; Quiet = "$($key.GetValue('QuietUninstallString'))" }
        }
    }
}
function Start-Uninstall($App) {
    $file = Join-Path $env:SystemRoot 'System32\msiexec.exe'
    $options = "/x $($App.Id) /qn /norestart"
    if ($App.Command -match '^\s*"?([^"]*\\)?msiexec(\.exe)?"?\s.*(\{[0-9A-Fa-f-]{36}\})') { $options = "/x $($Matches[3]) /qn /norestart" }
    elseif ($App.Id -notmatch '^\{[0-9A-Fa-f-]{36}\}$' -or $App.Command -match '\.exe') {
        $file = ''
        $own = ''     # what the program itself already passes, sometimes that says what has to go
        if ($App.Command -match '^\s*"([^"]+\.exe)"(.*)$' -or $App.Command -match '^\s*(.+?\.exe)(.*)$') {
            $file = $Matches[1]
            $own = $Matches[2].Trim()
        }
        if (-not $file -or ($file -match '(^|\\)rundll32\.exe$' -and -not $App.Quiet)) { return 'geen verwijderprogramma gevonden' }
        $options = '/S'
        if ($App.Id -like '*_is1') { $options = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' }   # Inno Setup
        if ($own -cmatch '(^|\s)/(S|VERYSILENT)(\s|$)') { $options = $own } elseif ($own) { $options = "$options $own" }
        # Inno Setup itself only says /SILENT there, and then it may still ask whether to restart
        if ($App.Id -notlike '*_is1' -and ($App.Quiet -match '^\s*"([^"]+\.exe)"\s*(.*)$' -or $App.Quiet -match '^\s*(.+?\.exe)\s*(.*)$')) {
            $file = $Matches[1]
            $options = $Matches[2]
            if (-not $options) { $options = '/S' }
        }
        $file = [Environment]::ExpandEnvironmentVariables($file)
    }
    try {
        $process = Start-Process -FilePath $file -ArgumentList $options -PassThru -WindowStyle Hidden
        [void]$process.Handle     # without this PowerShell 5.1 gives no exit code
        if (-not $process.WaitForExit(900000)) {
            try { $process.Kill() } catch { Write-Log 'verwijderprogramma niet te stoppen' }
            return 'duurt langer dan 15 minuten'
        }
    } catch { return $_.Exception.Message }
    Write-Log "$file ${options}: code $($process.ExitCode)"
    if ($process.ExitCode -eq 3010) { Set-State 'reboot' 1 }
    return "code $($process.ExitCode)"
}
# Software chosen by hand: exactly these names, as they are in the list of Windows
function Remove-Chosen([string]$Mode) {
    $stay = '^(QEMU|Virtio|SPICE|Red Hat|Microsoft SQL Server|Microsoft Visual C\+\+|Microsoft \.NET|Microsoft ASP\.NET|Microsoft Windows Desktop Runtime|Windows )'
    foreach ($group in @($DropList | Group-Object { $_.Id })) {
        $names = @($group.Group | ForEach-Object { [regex]::Escape($_.Name) })
        $pattern = '^(' + ($names -join '|') + ')$'
        $apps = @(Get-InstalledApp $pattern)
        if (-not $apps.Count) { continue }
        $name = $group.Name
        if (@($apps | Where-Object { $_.Name -match $stay }).Count) {
            Add-Warning "$name is beschermd en niet verwijderd"
            continue
        }
        if ($Mode -eq 'check') { $script:Agents += $name; continue }
        Set-Phase "$name verwijderen"
        Set-State 'changed' 1
        $answer = ''
        foreach ($app in $apps) { $answer = Start-Uninstall $app }
        for ($wait = 0; $wait -lt 36 -and @(Get-InstalledApp $pattern).Count; $wait++) { Start-Sleep -Seconds 5 }
        if (@(Get-InstalledApp $pattern).Count) {
            Add-Warning "$name kon niet worden verwijderd: $answer"
            continue
        }
        $script:Agents += $name
    }
}
function Remove-Agent([string]$Mode) {
    Remove-Chosen $Mode
    if ($script:Agents.Count) { Set-State 'agents' ($script:Agents -join ' ') }
}

# ---------- main task ----------
function Invoke-Main([string]$Mode) {
    if ($Mode -eq 'repair') { $script:OffList = @() }     # chosen by hand: then everything
    if ($Mode -eq 'remove') {     # only remove software, nothing else
        Remove-Agent 'check'
        $found = @($script:Agents)
        $script:Agents = @()
        Set-State 'agents' ''
        if (-not $found.Count) { Complete-Agent 'uptodate' 'staat hier niet op' }
        Remove-Agent $Mode
        if ($script:Agents.Count -lt $found.Count) { Complete-Agent 'failed' 'niet alles kon worden verwijderd, zie LET OP' }
        Complete-Agent 'ok' "$(Join-Names $script:Agents) verwijderd"
    }
    if ($Mode -ne 'repair' -and $DropList.Count) { Remove-Agent $Mode }
    if ((Get-CimInstance Win32_Service -Filter "Name='wuauserv'").StartMode -eq 'Disabled') {
        $State['fatal'] = 1
        Complete-Agent 'failed' 'Windows Update is op deze machine bewust uitgeschakeld, niet aangepast. Weer aanzetten: sc.exe config wuauserv start= demand'
    }
    if ($Mode -eq 'check') { Set-Phase 'controleren' }
    else {
        Save-Baseline
        Remove-OldCache             # from an earlier version or a run that was broken off
        Restore-ServicingPolicy     # in case an earlier run was broken off halfway
        if ($Mode -eq 'repair') {
            Set-Phase 'fouten van Windows nalezen'
            $script:Past = @(Get-PastFailures)
            foreach ($item in $script:Past) { Write-Log "eerder mislukt op $($item.When): $($item.Code) $($item.Title)" }
            [void](Invoke-RepairStep 'services')
        }
        Set-Phase 'updates zoeken'
    }

    $code = ''
    for ($try = 1; $try -le 3; $try++) {
        $code = ''
        try { Find-Updates } catch {
            $code = Get-ErrorCode $_
            Write-Log "zoeken mislukt: $code $($_.Exception.Message)"
        }
        # A server that does not answer for a moment is no reason to repair Windows Update
        if (-not $code -or -not (Test-NetworkError $code) -or $try -eq 3) { break }
        if ($code -eq '0x80072F8F' -and $Mode -eq 'repair') { [void](Invoke-Native 'w32tm.exe' @('/resync', '/force')) }
        Start-Sleep -Seconds (15 * $try)
    }
    if ($code) {
        if (Test-NetworkError $code) {
            $State['fatal'] = 1
            $State['net'] = 1
            $proxy = Get-ProxyServer
            if ($proxy) { Add-Warning "Windows Update gaat via proxy $proxy, controleer of die werkt" }
            $wsus = Get-WsusServer
            if ($wsus -and -not $FromMicrosoft) {
                Complete-Agent 'failed' "WSUS-server $wsus niet bereikbaar ($code). Rechtstreeks bij Microsoft kan met --windows-source microsoft"
            }
            Complete-Agent 'failed' (Get-ErrorText $code)
        }
        if (Test-PolicyError $code) {
            $State['fatal'] = 1
            Complete-Agent 'failed' (Get-ErrorText $code)
        }
        if ($OffList -contains 'wu') {
            Add-Warning "$(Get-ErrorText $code), vanzelf repareren staat uit"
            Complete-Agent 'failed' "$(Get-ErrorText $code). Vanzelf repareren staat uit: kies Repareren"
        }
        if ($Mode -eq 'check') {
            Add-Warning "$(Get-ErrorText $code): 'run' of 'repair' probeert dit te herstellen"
            Complete-Agent 'failed' (Get-ErrorText $code)
        }
        if (Test-InstallerBusy) { Complete-Agent 'failed' "Windows installeert zelf nog iets, probeer het later opnieuw ($code)" }
        if ($Mode -ne 'repair' -and (Test-TriedBefore 'zoeken')) {
            Complete-Agent 'failed' "$(Get-ErrorText $code), repareren hielp deze week al niet. Kies Repareren om het toch opnieuw te proberen"
        }
        $first = $code
        while ($code) {
            $step = Get-NextStep @($code)
            if (-not $step) { break }
            if (-not (Invoke-RepairStep $step)) { continue }
            Set-Phase 'updates zoeken'
            $code = ''
            try { Find-Updates } catch {
                $code = Get-ErrorCode $_
                Write-Log "zoeken mislukt: $code $($_.Exception.Message)"
            }
        }
        if ($code) {
            Save-Tried 'zoeken'
            Write-Advice $code
            Complete-Agent 'failed' "$(Get-ErrorText $code), ook na reparatie ($(Get-DoneText))"
        }
        Clear-Tried
        Add-Warning "Windows Update was defect en is gerepareerd ($first): $(Get-DoneText)"
    }
    if ($Mode -eq 'repair') {
        # This was asked for: always go through Windows completely
        if (Test-RebootPending) { Add-Warning 'er staat nog een herstart open: herstart deze Windows en kies daarna nog eens Repareren' }
        [void](Invoke-RepairStep 'room')
        [void](Invoke-RepairStep 'image')
        [void](Invoke-RepairStep 'sfc')
        if ($script:Past.Count -and (Invoke-RepairStep 'reset')) {
            Set-Phase 'updates zoeken'
            try { Find-Updates } catch { Complete-Agent 'failed' "$(Get-ErrorText (Get-ErrorCode $_)), ook na reparatie ($(Get-DoneText))" }
        }
    }

    $pending = Test-RebootPending
    if ($pending) { Set-State 'reboot' 1 }
    if ($Mode -eq 'check') {
        Set-State 'inst' $script:Todo.Count
        Set-State 'sec' $script:SecurityCount
        if ($script:Later) { Set-State 'later' $script:Later }
        $free = (Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'").FreeSpace
        if ($free -lt 6GB) {
            $what = "'run' maakt eerst ruimte"
            if ($OffList -contains 'room') { $what = 'vanzelf ruimte maken staat uit' }
            Add-Warning ("nog maar {0:N1} GB vrij op {1}, {2}" -f ($free / 1GB), $env:SystemDrive, $what)
        }
        Set-State 'todoids' (@($script:Todo | ForEach-Object { Get-UpdateKey $_ }) -join ' ')
        Set-State 'defs' $script:Definitions.Count
        $first = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateInstaller().RebootRequiredBeforeInstallation
        if ($first) { Set-State 'prereboot' 1 }
        if ($OnlySecurity) { Complete-Agent 'ok' "$($script:Todo.Count) beveiligingsupdates beschikbaar" }
        Complete-Agent 'ok' "$($script:Todo.Count) updates beschikbaar"
    }
    if ($script:Later) { Add-Warning "$($script:Later) gewone updates wachten, alleen beveiliging is bijgewerkt" }
    $all = @($script:Todo) + @($script:Definitions)
    if ($all.Count -eq 0) {
        if ($Mode -ne 'repair') { Complete-Agent 'uptodate' 'al bijgewerkt' }
        if (-not $script:ImageOk) {
            Write-Advice '0x80073712'
            Complete-Agent 'failed' 'Windows heeft beschadigde onderdelen die niet te herstellen zijn, zie LET OP'
        }
        if ($script:SfcParts.Count) {
            Write-Damage
            Set-State 'health' 'bad'
            Complete-Agent 'ok' 'Windows nagelopen, maar niet elk systeembestand was te herstellen'
        }
        Complete-Agent 'ok' 'Windows nagelopen en in orde, geen updates meer'
    }

    if ($script:Todo.Count) {
        $disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'"
        if ($disk.FreeSpace -lt 6GB -and $OffList -contains 'room') {
            Add-Warning ('nog maar {0:N1} GB vrij op {1}, vanzelf ruimte maken staat uit' -f ($disk.FreeSpace / 1GB), $env:SystemDrive)
            if ($disk.FreeSpace -lt 3GB) {
                Complete-Agent 'failed' ('schijf bijna vol ({0:N1} GB vrij), niets bijgewerkt' -f ($disk.FreeSpace / 1GB))
            }
        } elseif ($disk.FreeSpace -lt 6GB) {
            [void](Invoke-RepairStep 'room')
            $disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'"
            if ($disk.FreeSpace -lt 3GB) {
                Complete-Agent 'failed' ('schijf bijna vol ({0:N1} GB vrij), niets bijgewerkt' -f ($disk.FreeSpace / 1GB))
            }
        }
    }

    Set-Phase 'updaten'
    $script:Installed = 0
    $script:DoneIds = @()
    Install-Updates $all
    # Virus definitions are often updated in between by Defender itself
    $definitionTitles = @($script:Definitions | ForEach-Object { "$($_.Title)" })
    if ($OffList -contains 'wu') {
        if (@(Get-RealFailures $definitionTitles | Where-Object { (Get-ErrorGroup $_.Code) -eq 'store' }).Count) {
            Add-Warning 'onderdelen van Windows zijn beschadigd, vanzelf repareren staat uit'
        }
    } else { Repair-Failures $Mode $definitionTitles }
    Set-State 'updated' $script:Installed
    Set-State 'doneids' ($script:DoneIds -join ' ')
    if ($TrimDisk) {
        Write-Log 'vrije ruimte teruggeven aan de opslag'
        foreach ($volume in @(Get-Volume -ErrorAction SilentlyContinue | Where-Object { $_.DriveLetter -and "$($_.DriveType)" -eq 'Fixed' })) {
            try { Optimize-Volume -DriveLetter $volume.DriveLetter -ReTrim } catch { Write-Log "schijf $($volume.DriveLetter) lukt niet, dat is niet erg: $($_.Exception.Message)" }
        }
    }

    Set-Phase 'nacontrole'
    if (Test-RebootPending) { Set-State 'reboot' 1 }
    if ($script:RestartFirst) {
        Set-State 'reboot' 1
        Add-Warning 'niet alles kon erbij: Windows moet eerst herstarten'
    }
    $real = @(Get-RealFailures $definitionTitles)
    foreach ($item in $real) { Add-Warning "niet geinstalleerd ($(Get-ErrorText $item.Code)): $($item.Title)" }
    $stale = @($script:Failures | Where-Object { $definitionTitles -contains $_.Title })
    if ($stale.Count) {
        $age = 99     # unknown, then report
        try { $age = [int](Get-MpComputerStatus -ErrorAction Stop).AntivirusSignatureAge } catch { Write-Verbose 'geen Defender' }
        if ($age -gt 1) { Add-Warning "virusdefinities niet bijgewerkt: $(Get-ErrorText $stale[0].Code)" }
    }
    $problems = @()
    for ($try = 0; $try -lt 6; $try++) {
        $problems = @(Get-HealthProblems)
        if (-not $problems.Count) { break }
        Start-Sleep -Seconds 10
    }
    foreach ($problem in $problems) { Add-Warning $problem }
    if ($problems.Count -or $real.Count) { Set-State 'health' 'bad' }
    # Windows stops services of its own until the restart that finishes an update: only after that it shows whether they are really gone
    if ($problems.Count -and -not $real.Count -and $script:Installed -and $script:ImageOk -and -not $script:SfcParts.Count -and (Test-RebootPending)) { Set-State 'afterboot' 1 }
    if ($real.Count -and -not $problems.Count -and $script:ImageOk -and -not $script:SfcParts.Count) { Set-State 'only' 1 }     # Windows itself runs fine
    if ($real.Count) { Write-Advice $real[0].Code }
    else {
        if ($script:Past.Count -and $script:Installed -and -not $script:Healed) {
            $codes = @($script:Past | ForEach-Object { $_.Code } | Select-Object -Unique -First 3) -join ', '
            Add-Warning "Windows Update hersteld na fout ${codes}, $($script:Installed) alsnog bijgewerkt: $(Get-DoneText)"
        }
        if (-not $script:ImageOk) {
            Write-Advice '0x80073712'
            if ($Mode -eq 'repair') { Set-State 'health' 'bad' }
        }
        elseif ($script:SfcParts.Count) {
            Write-Damage
            Set-State 'health' 'bad'
        }
    }
    if ($real.Count -and $script:Installed -eq 0) { Complete-Agent 'failed' "geen enkele update lukte: $(Get-ErrorText $real[0].Code)" }
    Complete-Agent 'ok' "$($script:Installed) updates"
}

function Start-Agent([string[]]$Rest) {
    if (Test-AgentAlive) { Write-Raw 'busy'; exit 75 }
    if (Test-Path -LiteralPath $WorkDir) { Remove-Item -LiteralPath $WorkDir -Recurse -Force }
    [void](New-Item -ItemType Directory -Force -Path $WorkDir)
    Write-Shared $LogFile '' $false
    Write-Shared $StatusFile "state=start`neof=1`n" $false     # if this fails, report it now already
    foreach ($word in $Rest) { if ($word -like 'id=*') { Set-State 'id' $word.Substring(3) } }
    Set-State 'state' 'start'
    # Scheduled task: goes on when the guest agent stops or contact is lost
    $command = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" main {1}' -f $PSCommandPath, ($Rest -join ' ')
    $action = New-ScheduledTaskAction -Execute (Join-Path $PSHOME 'powershell.exe') -Argument $command
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 4 -ExecutionTimeLimit (New-TimeSpan -Hours 24)
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    # Ordinary users may make tasks too. One of them with this name would stay theirs, and they could stop it halfway: so it goes first
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    [void](Register-ScheduledTask -TaskName $TaskName -Action $action -Settings $settings -Principal $principal -Force)
    Start-ScheduledTask -TaskName $TaskName
    Write-Raw 'started'
}

# CPU time of everything that processes updates: if that goes up Windows does not hang, even if the log is silent
function Get-Beat {
    $total = 0.0
    try {
        $service = Get-CimInstance Win32_Service -Filter "Name='wuauserv'" -ErrorAction Stop
        $processes = @(Get-Process -Name TiWorker, TrustedInstaller, msiexec, dism, DismHost, sfc, MoUsoCoreWorker, wuauclt -ErrorAction SilentlyContinue)
        if ($service.ProcessId) { $processes += @(Get-Process -Id $service.ProcessId -ErrorAction SilentlyContinue) }
        foreach ($process in $processes) { if ($process.TotalProcessorTime) { $total += $process.TotalProcessorTime.TotalSeconds } }
    } catch { Write-Verbose 'geen rekentijd' }
    return [int][Math]::Floor($total / 5)
}
function Get-Poll([long]$Offset) {
    if (-not (Test-Path -LiteralPath $StatusFile)) { return "state=none`nlog=" }
    $status = ''
    for ($try = 0; $try -lt 20; $try++) {
        $status = Read-SharedText $StatusFile
        if ($status -match '(?m)^eof=1') { break }
        Start-Sleep -Milliseconds 100
    }
    $status = $status -replace '(?s)(^|\n)eof=1\n.*$', "`$1eof=1`n"
    # An empty pid file means it is still starting, which can take a while on a slow machine
    if ($status -notmatch '(?m)^state=done' -and (Get-AgentPid) -and -not (Test-AgentAlive)) {
        Start-Sleep -Seconds 1
        $alive = Test-AgentAlive
        $status = Read-SharedText $StatusFile
        if (-not $alive -and $status -notmatch '(?m)^state=done') { $status = $status -replace '(?m)^state=.*$', 'state=dead' }
    }
    $lines = @($status.Trim() -split "`n")
    if (Test-Path -LiteralPath $WarnFile) {
        $lines += @((Read-SharedText $WarnFile) -split "`n" | Where-Object { $_ } | ForEach-Object { "warn=$_" })
    }
    if ($status -notmatch '(?m)^state=(done|dead)') { $lines += "beat=$(Get-Beat)" }
    $lines += 'log=' + (Read-SharedBase64 $LogFile $Offset 48000)
    return ($lines -join "`n")
}

$verb = 'geen'
if ($AgentArgs) { $verb = $AgentArgs[0] }
switch ($verb) {
    'probe' {
        $os = Get-CimInstance Win32_OperatingSystem
        $family = 'windows'
        if ([Environment]::OSVersion.Version -lt [Version]'6.2') { $family = 'oud' }
        $kind = 'server'
        if ($os.ProductType -eq 1) {
            $kind = 'client'
            # By number, because the name is translated and Pro Education is not Education
            if (@(4, 27, 72, 84, 121, 122, 175, 188) -contains [int]$os.OperatingSystemSKU) { $kind = 'enterprise' }
        }
        if ("$($os.Caption)" -match 'LTS[BC]') { $kind = 'ltsc' }
        Write-Raw "os=mswindows`nfamily=$family`npretty=$($os.Caption)`nver=$($os.BuildNumber)`nkind=$kind`ndc=$([int]($os.ProductType -eq 2))"
    }
    'software' {
        $names = @(Get-InstalledApp '.' | Where-Object { -not $_.Part } | ForEach-Object { '+' + $_.Name } | Sort-Object -Unique)
        Write-Raw ('b64=' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes(($names -join "`n"))))
    }
    # The host asks whether the ISO in the CD drive fits this Windows, and answers afterwards
    'source' { Write-Raw ('source=' + (Find-ImageSource)) }
    'answer' { Write-Shared (Join-Path $WorkDir 'answer') "$($AgentArgs[1])" $false }
    'start' { Start-Agent @($AgentArgs | Select-Object -Skip 1) }
    'main' {
        $AcceptEula = $AgentArgs -contains 'eula=1'
        $OnlyLook = $AgentArgs[1] -eq 'check'
        $FromMicrosoft = $AgentArgs -contains 'source=microsoft'
        $OnlySecurity = $AgentArgs -contains 'sec=1'
        $TrimDisk = $AgentArgs -contains 'trim=1'
        foreach ($word in $AgentArgs) {
            if ($word -like 'id=*') { $State['id'] = $word.Substring(3) }     # this is another process than the one that started it
            if ($word -like 'off=*') { $OffList = @($word.Substring(4).Split(',') | Where-Object { $_ }) }
            if ($word -like 'hold=*') { $HoldList = @(ConvertFrom-Packed $word.Substring(5)) }
            if ($word -like 'drop=*') {
                $DropList = @(ConvertFrom-Packed $word.Substring(5) | ForEach-Object {
                        $id, $name = $_ -split '\|', 2
                        [pscustomobject]@{ Id = $id; Name = $name }
                    })
            }
        }
        Write-Shared $PidFile "$PID" $false
        Set-State 'state' 'running'
        try { Invoke-Main $AgentArgs[1] }
        catch {
            if (-not $Finished) {
                Write-Log "interne fout: $($_ | Out-String) $($_.ScriptStackTrace)"
                try { Complete-Agent 'failed' "interne fout: $($_.Exception.Message)" } catch { Write-Verbose 'klaar' }
            }
        } finally { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue }
    }
    'poll' {
        # Everything in base64: update titles may hold characters that do not survive the trip
        Write-Raw ('b64=' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes((Get-Poll ([long]$AgentArgs[1])))))
    }
    'users' {
        # Who is signed in and did something in the past hour? A disconnected session does not count, it has no session name
        $count = 0
        $quser = Join-Path $env:SystemRoot 'System32\quser.exe'
        if (Test-Path $quser) {
            $ErrorActionPreference = 'Continue'
            $lines = @(& $quser 2>$null | Select-Object -Skip 1)
            foreach ($line in $lines) {
                $part = @(($line -replace '^[ >]', '').Trim() -split '\s{2,}')
                if ($part.Count -lt 5 -or $part[1] -match '^\d+$') { continue }
                $idle = $part[4]
                if ($part[2] -match '^\d+\s') { $idle = $part[3] }
                if ($idle -notmatch '\+|^\d+:\d\d') { $count++ }
            }
        } elseif (@(Get-Process explorer -ErrorAction SilentlyContinue).Count -and
            -not @(Get-Process LogonUI -ErrorAction SilentlyContinue).Count) { $count = 1 }
        Write-Raw "users=$count"
    }
    'bootid' {
        $init = Get-CimInstance Win32_Process -Filter "Name='wininit.exe'" | Select-Object -First 1
        Write-Raw "$($init.ProcessId)-$($init.CreationDate.Ticks)"
    }
    'prereboot' {
        # Baseline, and is a restart needed and safe?
        $installing = $false
        try { $installing = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateInstaller().IsBusy } catch { Write-Verbose 'geen installer' }
        if ($installing -or (Test-AgentAlive)) { Write-Raw 'busy=1'; exit 0 }
        Save-Baseline
        if (Test-RebootPending) { Write-Raw 'reboot=1' }
        Write-Raw 'ready=1'
    }
    'pulse' {
        Get-OpenPorts | ForEach-Object { Write-Raw "port=$_" }
        Get-RunningServices | ForEach-Object { Write-Raw "unit=$($_ -replace '\s', '_')" }
        Write-Raw 'pulse=1'
    }
    'way' {             # set ADDRESS:PORT, or back
        if ($AgentArgs[1] -eq 'set') { Set-WayOut $AgentArgs[2] } else { Restore-WayOut }
        Write-Raw 'way=1'
    }
    # One line for every thing: a code, yes, no, or ? when there is no way to tell
    'works' {
        foreach ($item in @(ConvertFrom-Packed $AgentArgs[1])) {
            $answer = '?'
            try { $answer = Get-WorkAnswer $item } catch { Write-Verbose "$item niet te zien" }
            Write-Raw "w=$answer"
        }
    }
    'health' {
        $problems = @(Get-HealthProblems)
        if ($problems.Count) { Write-Raw 'health=bad'; $problems | ForEach-Object { Write-Raw "warn=$_" } }
        else { Write-Raw 'health=ok' }
    }
    'reboot' {
        $shutdown = Join-Path $env:SystemRoot 'System32\shutdown.exe'
        $code = Invoke-Native $shutdown @('/r', '/t', '5')
        if ($code -eq 1190) {     # a restart was already planned, maybe not until tonight
            [void](Invoke-Native $shutdown @('/a'))
            $code = Invoke-Native $shutdown @('/r', '/t', '5')
        }
        if ($code -and $code -ne 1115) {     # 1115: it is already shutting down
            Write-Raw "shutdown.exe gaf code $code"
            exit 1
        }
    }
    default { Write-Raw 'gebruik: agent.ps1 probe|start|poll|users|prereboot|pulse|way|works|health|reboot'; exit 2 }
}
exit 0
