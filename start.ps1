param(
    [string]$Python = '',
    [ValidateRange(0, 65535)][int]$Port = 0,
    [switch]$Setup,
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

if (-not $Python) {
    $localPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $localPython)) {
        $localPython = Join-Path $PSScriptRoot '.venv/bin/python'
    }
    if (Test-Path -LiteralPath $localPython) {
        $Python = $localPython
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $Python = (Get-Command python -ErrorAction Stop).Source
    } else {
        throw 'Python 3.11+ was not found. Install Python, then rerun start.ps1.'
    }
}

& $Python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'FinGragh requires Python 3.11 or later.' }

if ($Setup) {
    & $Python -m pip install -r (Join-Path $PSScriptRoot 'code/requirements-lock.txt')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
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
[int]$resolvedPort = 0
if (-not [int]::TryParse($portValue, [ref]$resolvedPort) -or $resolvedPort -lt 1 -or $resolvedPort -gt 65535) {
    throw 'FINGRAPH_PORT must be an integer from 1 to 65535. Try .\start.ps1 -Port 8017.'
}
$env:FINGRAPH_PORT = [string]$resolvedPort

& $Python (Join-Path $PSScriptRoot 'code/check_demo_install.py') --port $resolvedPort
if ($LASTEXITCODE -ne 0 -or $Check) { exit $LASTEXITCODE }

Write-Host "Open the FinGragh research desk: http://127.0.0.1:$resolvedPort/"
Write-Host 'Ctrl+C to stop'
& $Python (Join-Path $PSScriptRoot 'code/app.py')
exit $LASTEXITCODE
