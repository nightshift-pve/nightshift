# Imitates Windows around the REAL agent.ps1. Usage: win_mock.ps1 ROOT verb...
param([string]$Root, [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest)
$env:ProgramFiles = "$Root/Program Files"; $env:SystemRoot = "$Root/Windows"; $env:SystemDrive = 'C:'
$global:MockRoot = $Root; $global:MockFile = "$Root/wu.json"; $global:MockSelf = $PSCommandPath
$global:M = Get-Content -Raw $global:MockFile | ConvertFrom-Json -AsHashtable
if ($global:M.culture) { [cultureinfo]::CurrentCulture = [cultureinfo]::new($global:M.culture) }
function global:MSave { $global:M | ConvertTo-Json -Depth 8 | Set-Content $global:MockFile }
function global:MBoots { if (Microsoft.PowerShell.Management\Test-Path "$global:MockRoot/boots") { [int](Get-Content "$global:MockRoot/boots") } else { 0 } }
function global:MCall([string]$t) { Add-Content "$global:MockRoot/wincalls" $t }
function global:MFail([string]$hex) { throw [System.Runtime.InteropServices.COMException]::new('nep', [Convert]::ToInt32($hex, 16)) }
function global:MCbs($lines) { [void](New-Item -ItemType Directory -Force -Path "$global:MockRoot/Windows/Logs/CBS")
    foreach ($l in $lines) { $p = ''; if ($l -notlike '(p)*') { $p = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ', ' }; Add-Content "$global:MockRoot/Windows/Logs/CBS/CBS.log" "$p$l" } }
function global:MCd { if (Microsoft.PowerShell.Management\Test-Path "$global:MockRoot/cdrom") { Get-Content -Raw "$global:MockRoot/cdrom" | ConvertFrom-Json } else { $global:M.iso } }
function global:MFixed($u) { ($u.fixedByDism -and $global:M.dism) -or ($u.fixedBy -and $global:M["fx_" + $u.fixedBy]) }
function global:MPending { $global:M.ContainsKey('pendingAt') -and $global:M.pendingAt -ge (MBoots) }
function global:MObj($h) { [pscustomobject]$h }
function global:MColl($items) {
    $c = MObj @{ L = [System.Collections.ArrayList]@($items) }
    $c | Add-Member ScriptProperty Count { $this.L.Count }
    $c | Add-Member ScriptMethod Item { param($i) $this.L[$i] }
    $c | Add-Member ScriptMethod Add { param($u) $this.L.Add($u) }
    $c
}
function global:New-Object {
    param([Parameter(Position = 0)]$TypeName, [Parameter(Position = 1)]$ArgumentList, [string]$ComObject)
    if (-not $ComObject) {
        if ($null -ne $ArgumentList) { $o = Microsoft.PowerShell.Utility\New-Object -TypeName $TypeName -ArgumentList $ArgumentList }
        else { $o = Microsoft.PowerShell.Utility\New-Object -TypeName $TypeName }
        return , $o
    }
    if ($ComObject -eq 'Microsoft.Update.UpdateColl') { return MColl @() }
    if ($ComObject -eq 'Microsoft.Update.SystemInfo') { return MObj @{ RebootRequired = (MPending) } }
    if ($ComObject -eq 'Microsoft.Update.ServiceManager') {
        return MObj @{ Services = (MColl @($global:M.wuServices | Where-Object { $_ } | ForEach-Object { MObj @{ ServiceID = $_ } })) }
    }
    $s = MObj @{ ClientApplicationID = '' }
    $s | Add-Member ScriptMethod CreateUpdateSearcher {
        $q = MObj @{ ServerSelection = 0; ServiceID = '' }
        $q | Add-Member ScriptMethod Search {
            param($criteria)
            MCall "search $criteria"
            MCall "bron $($this.ServerSelection) $($this.ServiceID)"
            if ($global:M.wsusErr -and $this.ServerSelection -eq 0) { MFail $global:M.wsusErr }
            if ($global:M.directErr -and $this.ServerSelection -ne 0) { MFail $global:M.directErr }
            if ($global:M.searchErr) { MFail $global:M.searchErr }
            $list = @(foreach ($u in $global:M.updates) {
                if ($u.done -or ($u.after -gt (MBoots))) { continue }
                $cats = MColl @($u.cats | Where-Object { $_ } | ForEach-Object { MObj @{ CategoryID = $_ } })
                $x = MObj @{ Title = $u.title; Raw = $u; Categories = $cats; EulaAccepted = -not $u.eula; IsDownloaded = [bool]$u.downloaded
                    InstallationBehavior = (MObj @{ CanRequestUserInput = [bool]$u.input }); Identity = (MObj @{ UpdateID = "ID-$($u.title)" }) }
                $x | Add-Member ScriptMethod AcceptEula { MCall "eula $($this.Title)"; $this.EulaAccepted = $true }
                $x
            })
            MObj @{ ResultCode = 2; Updates = (MColl $list) }
        }
        $q | Add-Member ScriptMethod GetTotalHistoryCount { @($global:M.history | Where-Object { $_ }).Count }
        $q | Add-Member ScriptMethod QueryHistory { param($a, $n) MColl @($global:M.history | Where-Object { $_ } | ForEach-Object {
                    $h = 0; if ($_.code) { $h = [Convert]::ToInt32($_.code, 16) }
                    MObj @{ Title = $_.title; ResultCode = $_.result; HResult = $h; Date = (Get-Date).AddDays(-2) } }) }
        $q
    }
    $s | Add-Member ScriptMethod CreateUpdateDownloader {
        $d = MObj @{ Updates = $null }
        $d | Add-Member ScriptMethod Download {
            $u = $this.Updates.Item(0).Raw; MCall "download $($u.title)"
            if ($u.dlErr -and -not (MFixed $u)) { return MObj @{ ResultCode = 4; HResult = [Convert]::ToInt32($u.dlErr, 16) } }
            MObj @{ ResultCode = 2; HResult = 0 }
        }
        $d
    }
    $s | Add-Member ScriptMethod CreateUpdateInstaller {
        $first = $global:M.rebootFirst -and (MBoots) -eq 0
        if ($global:M.rebootAfter -and (MPending)) { $first = $true }
        $n = MObj @{ Updates = $null; ForceQuiet = $false; IsBusy = [bool]$global:M.busy; RebootRequiredBeforeInstallation = [bool]$first }
        $n | Add-Member ScriptMethod Install {
            $u = $this.Updates.Item(0).Raw; MCall "install $($u.title) quiet=$($this.ForceQuiet)"
            if ($this.IsBusy) { MFail '80240016' }
            if ($u.throw) { MFail $u.throw }
            if ($u.err -and -not (MFixed $u)) {
                if ($u.cbs) { MCbs @($u.cbs) }
                $r = MObj @{ ResultCode = 4; HResult = [Convert]::ToInt32('80240022', 16); E = $u.err }
            } else {
                $u.done = $true
                if ($u.reboot) { $global:M.pendingAt = MBoots }
                foreach ($k in 'ondemand', 'manual') { if ($global:M."to_$k") { $global:M | Add-Member -Force NoteProperty $k $global:M."to_$k" } }
                if ($global:M.breaks) { $global:M.services = @($global:M.services | Where-Object { $_ -ne $global:M.breaks }); $global:M.ports = @(3389) }
                if ($global:M.portsAfter) { $global:M.ports = $global:M.portsAfter }
                MSave
                $r = MObj @{ ResultCode = 2; HResult = 0; E = '0' }
            }
            $r | Add-Member ScriptMethod GetUpdateResult { param($i) MObj @{ HResult = [Convert]::ToInt32($this.E, 16) } }
            $r
        }
        $n
    }
    $s
}
function global:Get-CimInstance {
    param([Parameter(Position = 0)]$ClassName, $Filter)
    switch ($ClassName) {
        'Win32_OperatingSystem' {
            if ($global:M.sku) { return MObj @{ Caption = $global:M.caption; BuildNumber = '26100'; ProductType = 1; OperatingSystemSKU = [uint32]$global:M.sku } }
            MObj @{ Caption = 'Windows Server 2022 Standard'; BuildNumber = '20348'; ProductType = 3; OperatingSystemSKU = [uint32]7 }
        }
        'Win32_LogicalDisk' { $f = $global:M.free; if ($global:M.cleaned) { $f = $global:M.freeAfter }; MObj @{ FreeSpace = [double]$f * 1GB } }
        'Win32_Process' {
            if ($global:M.wmiDown) { Write-Error 'WMI: Invalid class'; return }
            if ($Filter -like '*wininit*') { return MObj @{ ProcessId = 500; CreationDate = [datetime]::new(2026, 1, 1).AddMinutes((MBoots)) } }
            $id = [int]($Filter -replace '\D', '' -replace '^', ''); if ($Filter -match '=(\d+)') { $id = [int]$Matches[1] }
            if (Get-Process -Id $id -ErrorAction Ignore) { MObj @{ CommandLine = 'powershell.exe -File "C:\Program Files\pve-update\agent.ps1" main' } }
        }
        'Win32_Volume' { if ($global:M.bootFree) { MObj @{ Capacity = 500MB; FreeSpace = [double]$global:M.bootFree * 1MB } } }
        'Win32_Service' {
            if ($Filter -like '*wuauserv*') { $m = 'Manual'; if ($global:M.disabled) { $m = 'Disabled' }; return MObj @{ StartMode = $m } }
            if ($Filter -match "^Name='(\w+)'$") {
                $m = 'Manual'; if (@($global:M.off) -contains $Matches[1]) { $m = 'Disabled' }
                return MObj @{ Name = $Matches[1]; StartMode = $m }
            }
            foreach ($n in $global:M.services) { if ($n -eq $global:M.manual -and $Filter -like '*StartMode*') { continue }; MObj @{ Name = $n; DisplayName = "$n op het scherm" } }
        }
    }
}
function global:Get-NetTCPConnection { param($State, $ErrorAction) foreach ($p in $global:M.ports) { MObj @{ LocalPort = $p } } }
function global:Test-Path {
    param([Parameter(Position = 0)]$Path, $LiteralPath)
    if ("$Path" -like 'HKLM:*') { return "$Path" -like '*\TriggerService\TriggerInfo' -or ($global:M.ondemand -and "$Path" -like "*\$($global:M.ondemand)\TriggerInfo") }
    if ($LiteralPath -match '^D:\\sources\\install\.(wim|esd)$') { $c = MCd; return [bool]($c -and $c.kind -eq $Matches[1]) }
    if ($LiteralPath) { return Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath }
    Microsoft.PowerShell.Management\Test-Path $Path
}
function global:Get-ItemProperty { param($Path, $ErrorAction)
    if ($Path -like '*Windows NT\CurrentVersion') { return MObj @{ CurrentBuild = $(if ($global:M.build) { "$($global:M.build)" } else { '20348' }); EditionID = 'ServerStandard'; InstallationType = 'Server' } }
    if ($Path -like '*Policies\Servicing') { if ($global:M.servicing) { return MObj @{ RepairContentServerSource = $global:M.servicing } }; return }
    if (-not $global:M.wsus) { throw 'sleutel bestaat niet' }
    MObj @{ UseWUServer = 1; WUServer = $global:M.wsus } }
function global:Get-ChildItem { param($Path, $ErrorAction)
    if ("$Path" -notlike 'HKLM:*') { return }
    $wow = "$Path" -like '*WOW6432Node*'
    foreach ($a in $global:M.apps) {
        if (-not $a -or [bool]$a.wow -ne $wow) { continue }
        $k = MObj @{ PSChildName = $a.id; A = $a }
        $k | Add-Member ScriptMethod GetValue { param($n) switch ($n) { 'DisplayName' { $this.A.name } 'UninstallString' { $this.A.cmd } 'QuietUninstallString' { $this.A.quiet } 'SystemComponent' { $this.A.part } default { $null } } }
        $k
    } }
function global:Start-Process { param($FilePath, $ArgumentList, [switch]$PassThru, $WindowStyle)
    MCall "uninstall $FilePath $ArgumentList"
    if (-not $global:M.uninstErr) { $global:M.apps = @($global:M.apps | Where-Object { "$ArgumentList $FilePath" -notlike "*$($_.key)*" }); MSave }
    $code = 0; if ($global:M.uninstErr) { $code = $global:M.uninstErr }
    $p = MObj @{ ExitCode = $code; Handle = 1 }
    $p | Add-Member ScriptMethod WaitForExit { param($ms) $true }
    $p }
function global:Get-MpComputerStatus { param($ErrorAction) if ($null -eq $global:M.defAge) { throw 'geen Defender' }; MObj @{ AntivirusSignatureAge = $global:M.defAge } }
function global:Get-Service { param([Parameter(Position = 0)]$Name, [switch]$DependentServices)
    if (-not $DependentServices) {
        $s = MObj @{ Name = $Name; Status = 'Running' }
        $s | Add-Member ScriptMethod Stop { MCall "stop $($this.Name)" }
        $s | Add-Member ScriptMethod WaitForStatus { param($want, $time) MCall "wacht $($this.Name) $($time.TotalSeconds)"; if (@($global:M.stuck) -contains $this.Name) { throw 'Time out has expired and the operation has not been completed.' } }
        return $s
    }
    if ($DependentServices) { MObj @{ Name = 'appidsvc'; Status = 'Running' }; MObj @{ Name = 'uitservice'; Status = 'Stopped' } } }
function global:Stop-Service { param([Parameter(Position = 0)]$Name, [switch]$Force) MCall "stop $Name"; if (@($global:M.stuck) -contains $Name) { MCall "eindeloos $Name" } }
function global:Rename-Item { param($LiteralPath, $NewName) MCall "rename $NewName"; if ($global:M.locked) { throw 'Access to the path is denied.' }
    Microsoft.PowerShell.Management\Rename-Item -LiteralPath $LiteralPath -NewName $NewName }
function global:Start-Service { param([Parameter(Position = 0)]$Name) MCall "startsvc $Name"
    if ($Name -ne 'wuauserv') { return }
    if (-not $global:M.keepErr -and $global:M.searchFix -ne 'dism') { $global:M.searchErr = $null }
    $global:M.fx_reset = 1; MSave }
function global:Set-ItemProperty { param($Path, $Name, $Value, $Type) MCall "reg $Path $Name=$Value"; $global:M.servicing = $Value; MSave }
function global:Remove-ItemProperty { param($Path, $Name, $ErrorAction) MCall "regweg $Name"; $global:M.Remove('servicing'); MSave }
function global:New-Item { param($ItemType, [switch]$Force, $Path)
    if ("$Path" -like 'HKLM:*') { MCall "regkey $Path"; return }
    Microsoft.PowerShell.Management\New-Item -ItemType $ItemType -Force -Path $Path }
function global:Get-WinEvent { param($FilterHashtable, $MaxEvents, $ErrorAction)
    foreach ($e in $global:M.events) { if ($e) { MObj @{ Message = $e; TimeCreated = Get-Date } } } }
function global:Get-WindowsImage { param($ImagePath, $Index, $ErrorAction) $c = MCd
    $all = @((MObj @{ ImageIndex = 1; Version = "10.0.$($c.build).1"; InstallationType = 'Server Core'; EditionId = 'ServerStandard' }), (MObj @{ ImageIndex = 2; Version = "10.0.$($c.build).1"; InstallationType = 'Server'; EditionId = 'ServerStandardEval' }))
    if ($Index) { return $all[$Index - 1] }; $all }
function global:sc.exe { MCall "sc $args"; $global:LASTEXITCODE = [int]$global:M.scCode
    if (-not $global:M.scCode) { $n = $args[1]; $global:M.off = @($global:M.off | Where-Object { $_ -ne $n }); $global:M["fx_$n"] = 1; MSave } }
function global:netsh.exe { if ($global:M.proxy) { "Current WinHTTP proxy settings:`n`n    Proxy Server(s) :  $($global:M.proxy)`n    Bypass List     :  (none)" } else { "    Direct access (no proxy server)." } }
function global:w32tm.exe { MCall "w32tm $args"; $global:LASTEXITCODE = 0; if ($global:M.clock) { $global:M.searchErr = $null; MSave } }
function global:Start-Sleep { param($Seconds, $Milliseconds) $ms = 20
    if ($Seconds -eq 5 -and (Microsoft.PowerShell.Management\Test-Path "$global:MockRoot/host")) { $ms = 300 }   # there is a host that answers
    Microsoft.PowerShell.Utility\Start-Sleep -Milliseconds $ms }
function global:dism.exe { MCall "dism $args"; if ("$args" -like '*StartComponentCleanup*') { $global:M.cleaned = 1; MSave; $global:LASTEXITCODE = 0; return }
    $code = [int]$global:M.dismCode; if ("$args" -like '*/Source:*') { $code = [int]$global:M.dismSrc }
    if ($global:M.dismWsus -and $global:M.servicing -ne 2) { $code = -2146498298 }
    if ($code) { if ($global:M.dismCbs) { MCbs @($global:M.dismCbs) } }
    else { $global:M.dism = 1; if ($global:M.searchFix -eq 'dism') { $global:M.searchErr = $null } }
    MSave
    $global:LASTEXITCODE = $code; "Deployment tool`n100%`nThe operation completed" }
function global:Get-Volume { param($ErrorAction) MObj @{ DriveLetter = 'C'; DriveType = 'Fixed' }; if (MCd) { MObj @{ DriveLetter = 'D'; DriveType = 'CD-ROM' } } }
function global:Optimize-Volume { param($DriveLetter, [switch]$ReTrim) MCall "trim $DriveLetter" }
function global:sfc.exe { MCall "sfc $args"; if ($global:M.sfcCbs) { MCbs @($global:M.sfcCbs) } $global:M.fx_sfc = 1; MSave; $global:LASTEXITCODE = 0; "S`0c`0a`0n`0" }
function global:New-ScheduledTaskAction { param($Execute, $Argument) MObj @{ Argument = $Argument } }
function global:New-ScheduledTaskSettingsSet { param([switch]$AllowStartIfOnBatteries, [switch]$DontStopIfGoingOnBatteries, $Priority, $ExecutionTimeLimit) 1 }
function global:New-ScheduledTaskPrincipal { param($UserId, $LogonType, $RunLevel) 1 }
function global:Register-ScheduledTask { param($TaskName, $Action, $Settings, $Principal, [switch]$Force) $global:TaskArg = $Action.Argument; 'taak' }
function global:Unregister-ScheduledTask { param($TaskName, [switch]$Confirm, $ErrorAction) MCall 'unregister' }
function global:Start-ScheduledTask { param($TaskName)
    if ($global:TaskArg -notmatch '-File "([^"]+agent\.ps1)" (main .+)$') { throw "taakopdracht klopt niet: $global:TaskArg" }
    $exe = (Get-Process -Id $PID).Path
    & /bin/sh -c 'exe=$1; me=$2; root=$3; shift 3; nohup "$exe" -NoProfile -File "$me" "$root" "$@" >>"$root/main.out" 2>&1 </dev/null &' x $exe $global:MockSelf $global:MockRoot @($Matches[2] -split ' ')
}
& "$Root/Program Files/pve-update/agent.ps1" @Rest
exit $LASTEXITCODE
