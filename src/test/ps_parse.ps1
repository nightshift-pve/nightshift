param($File)
$tokens = $null; $errs = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($File, [ref]$tokens, [ref]$errs)
"syntaxfouten: $($errs.Count)"; $errs | ForEach-Object { "  regel $($_.Extent.StartLineNumber): $($_.Message)" }
# Constructs that Windows PowerShell 5.1 does not know
$new = $tokens | Where-Object { "$($_.Kind)" -in 'QuestionMark','QuestionQuestion','QuestionQuestionEquals','QuestionDot','QuestionLBracket','AndAnd','OrOr' }
"nieuwer dan 5.1: $(@($new).Count)"; $new | ForEach-Object { "  regel $($_.Extent.StartLineNumber): $($_.Text)" }
