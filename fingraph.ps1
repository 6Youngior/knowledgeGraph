[CmdletBinding()]
param(
    [switch]$Setup,
    [switch]$Check,
    [switch]$RegisterCommand,
    [switch]$Offline,
    [switch]$Demo,
    [string]$AsOf,
    [string]$Python,
    [string]$Prompt
)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$agentRoot = Join-Path $projectRoot 'code\agent'
$localPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$localState = Join-Path $projectRoot '.fingraph'
$webProcess = $null
$offlineMode = $Offline -or $Demo
$originalPort = $env:FINGRAPH_PORT
$originalOffline = $env:FINGRAPH_OFFLINE
$originalAsOf = $env:FINGRAPH_AS_OF

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "命令未完成：$Executable（退出码 $LASTEXITCODE）" }
}

function Get-LoopbackPort {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
    try {
        $listener.Start()
        return $listener.LocalEndpoint.Port
    } finally {
        $listener.Stop()
    }
}

Push-Location $projectRoot
try {
    if ($AsOf) { $env:FINGRAPH_AS_OF = $AsOf }
    if ($offlineMode -and $Prompt) { throw '离线模式请在终端中使用 /forecast 和 /web。' }
    if ($RegisterCommand) {
        & (Join-Path $agentRoot 'install-command.ps1')
        exit 0
    }
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw '需要 Node.js 22.19 或更新版本。' }
    if ($Setup) {
        if (-not (Test-Path -LiteralPath $localPython)) {
            if (-not $Python) { $Python = (Get-Command python -ErrorAction Stop).Source }
            Invoke-Checked $Python @('-m', 'venv', (Join-Path $projectRoot '.venv'))
        }
        Invoke-Checked $localPython @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'code/requirements-lock.txt', '-r', 'code/requirements-agent.txt')
        $npmCommand = (Get-Command npm.cmd -ErrorAction Stop).Source
        Invoke-Checked $npmCommand @('ci', '--ignore-scripts', '--no-audit', '--no-fund', '--prefix', $agentRoot)
    }
    if (-not (Test-Path -LiteralPath $localPython)) { throw '请先运行 .\fingraph.ps1 -Setup。' }
    $env:FINGRAPH_PYTHON = $localPython
    if ($Check) {
        $checkArgs = @((Join-Path $agentRoot 'bin\fingraph.mjs'), '--check')
        if ($Demo) { $checkArgs += '--demo' }
        elseif ($Offline) { $checkArgs += '--offline' }
        Invoke-Checked 'node' $checkArgs
        exit 0
    }
    New-Item -ItemType Directory -Path $localState -Force | Out-Null
    if ($Demo) {
        $port = Get-LoopbackPort
    } else {
        $portText = $env:FINGRAPH_PORT
        if (-not $portText) {
            $portText = & $localPython -c "from dotenv import dotenv_values; v=dotenv_values('.env'); print(v.get('FINGRAPH_PORT') or '8017')"
            if ($LASTEXITCODE -ne 0) { throw '无法读取本地配置。' }
        }
        $port = [int]$portText
    }
    $env:FINGRAPH_PORT = [string]$port
    $env:FINGRAPH_OFFLINE = if ($offlineMode) { '1' } else { $null }
    $webUrl = "http://127.0.0.1:$port"
    $healthy = $false
    if (-not $Demo) {
        try {
            $health = Invoke-RestMethod "$webUrl/api/health" -TimeoutSec 2
            $healthy = $health.status -eq 'ok' -and $health.engine -like '*NetworkX*'
        } catch { }
    }
    if (-not $healthy) {
        $appPath = Join-Path $projectRoot 'code\app.py'
        $logPrefix = if ($Demo) { "demo-$port" } else { 'web' }
        $webProcess = Start-Process -FilePath $localPython -ArgumentList ('"{0}"' -f $appPath) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $localState "$logPrefix.stdout.log") -RedirectStandardError (Join-Path $localState "$logPrefix.stderr.log")
        for ($attempt = 0; $attempt -lt 40; $attempt++) {
            if ($webProcess.HasExited) { throw "Web 服务启动失败，详见 .fingraph\$logPrefix.stderr.log。" }
            try {
                $health = Invoke-RestMethod "$webUrl/api/health" -TimeoutSec 1
                if ($health.status -eq 'ok' -and (-not $Demo -or $health.llm_available -eq $false)) {
                    $healthy = $true
                    break
                }
            } catch { }
            Start-Sleep -Milliseconds 250
        }
        if (-not $healthy) { throw "Web 服务未能及时启动，详见 .fingraph\$logPrefix.stderr.log。" }
    }
    $launchHint = if ($Demo) { '网页展示与历史回放' } else { '输入 /web 打开研究页' }
    Write-Host "FinGragh Agent · $webUrl · $launchHint"
    if ($Demo -and -not $env:FINGRAPH_NO_BROWSER) {
        Start-Process $webUrl
    }
    $agentArguments = @((Join-Path $agentRoot 'bin\fingraph.mjs'))
    if ($Demo) { $agentArguments += '--demo' }
    elseif ($Offline) { $agentArguments += '--offline' }
    if ($Prompt) { $agentArguments += @('--print', '--no-session', $Prompt) }
    Invoke-Checked 'node' $agentArguments
} finally {
    if ($webProcess -and -not $webProcess.HasExited) { Stop-Process -Id $webProcess.Id -ErrorAction SilentlyContinue }
    $env:FINGRAPH_AS_OF = $originalAsOf
    $env:FINGRAPH_PORT = $originalPort
    $env:FINGRAPH_OFFLINE = $originalOffline
    Pop-Location
}
