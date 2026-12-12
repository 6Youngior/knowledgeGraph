param(
    [string]$Python = '',
    [int]$Port = 0
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

if (-not $Python) {
    $knownPython = 'D:\anaconda3\envs\agent\python.exe'
    if (Test-Path -LiteralPath $knownPython) { $Python = $knownPython }
    else { $Python = (Get-Command python -ErrorAction Stop).Source }
}

if ($Port -gt 0) {
    $portValue = [string]$Port
} elseif ($env:FINGRAPH_PORT) {
    $portValue = $env:FINGRAPH_PORT
} else {
    $portValue = '8000'
    if (Test-Path -LiteralPath '.env') {
        $line = Get-Content -LiteralPath '.env' |
            Where-Object { $_ -match '^\s*FINGRAPH_PORT\s*=' } |
            Select-Object -Last 1
        if ($line) {
            $portValue = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'")
        }
    }
}
$env:FINGRAPH_PORT = $portValue

Write-Host "FinGragh Agent showcase: http://127.0.0.1:$portValue/"
Write-Host "Ask FinGragh Agent:       http://127.0.0.1:$portValue/#agent"
Write-Host "Research workbench:      http://127.0.0.1:$portValue/app?view=forecast"
Write-Host '(Ctrl+C to stop)'
& $Python (Join-Path $PSScriptRoot 'code\app.py')
exit $LASTEXITCODE
