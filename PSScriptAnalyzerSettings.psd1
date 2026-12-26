@{
    Severity     = @('Error', 'Warning')
    ExcludeRules = @(
        # Internal functions, not a module that others use
        'PSUseShouldProcessForStateChangingFunctions',
        'PSUseSingularNouns',
        # Write-Log is ours; only an old preview of PowerShell had a cmdlet with that name
        'PSAvoidOverwritingBuiltInCmdlets'
    )
    Rules        = @{
        PSUseCompatibleSyntax = @{
            Enable         = $true
            TargetVersions = @('5.1')
        }
    }
}
