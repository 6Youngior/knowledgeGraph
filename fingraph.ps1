param(
    [switch]$Setup,
    [switch]$Check,
    [switch]$RegisterCommand,
    [switch]$Offline,
    [switch]$Demo,
    [switch]$Local,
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
$modelProcess = $null
$offlineMode = $Offline -or $Demo
$isolatedWeb = $Demo -or $Local
$originalPort = $env:FINGRAPH_PORT
$originalOffline = $env:FINGRAPH_OFFLINE
$originalAsOf = $env:FINGRAPH_AS_OF
$originalModelEnvironment = @{}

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
    if ($Local -and $offlineMode) { throw '-Local 启用本地模型对话，请单独使用。' }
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
    if ($Local) {
        $modelDir = Join-Path $localState 'local-model'
        $modelServer = Join-Path $modelDir 'runtime\llama-server.exe'
        $localModel = 'qwen3-8b'
        $modelContext = '12288'
        $weights = Join-Path $modelDir 'Qwen3-8B-Q4_K_M.gguf'
        if (-not (Test-Path -LiteralPath $weights -PathType Leaf)) {
            $localModel = 'qwen3-4b'
            $modelContext = '16384'
            $weights = Join-Path $modelDir 'Qwen3-4B-Q4_K_M.gguf'
        }
        if (-not (Test-Path -LiteralPath $modelServer -PathType Leaf) -or
            -not (Test-Path -LiteralPath $weights -PathType Leaf)) {
            throw '请按 README 的「本地模型」一节准备 llama.cpp 和 Qwen3 模型文件。'
        }
        $modelPort = Get-LoopbackPort
        $modelUrl = "http://127.0.0.1:$modelPort"
        $localKey = [guid]::NewGuid().ToString('N')
        $modelEnv = @{
            LLM_PROVIDER = 'openai-compatible'
            LLM_BASE_URL = "$modelUrl/v1"
            LLM_MODEL = $localModel
            LLM_API_KEY = $localKey
            LLM_CONTEXT_WINDOW = $modelContext
        }
        foreach ($name in $modelEnv.Keys) {
            $originalModelEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $modelEnv[$name], 'Process')
        }
        if (-not $Check) {
            $modelArguments = @('--host', '127.0.0.1', '--port', "$modelPort", '--alias', $localModel,
                '--api-key', $localKey, '-m', ('"{0}"' -f $weights), '--split-mode', 'none',
                '-c', $modelContext, '-np', '1', '--fit-target', '512', '-fa', 'on', '-ctk', 'q8_0', '-ctv', 'q8_0',
                '--jinja', '--reasoning', 'off', '--temp', '0.1', '--seed', '43')
            $modelLog = Join-Path $modelDir "server-$modelPort"
            $modelProcess = Start-Process -FilePath $modelServer -ArgumentList $modelArguments -WorkingDirectory $modelDir `
                -WindowStyle Hidden -PassThru -RedirectStandardOutput "$modelLog.stdout.log" -RedirectStandardError "$modelLog.stderr.log"
            $modelReady = $false
            $readyBy = [datetime]::UtcNow.AddSeconds(40)
            while ([datetime]::UtcNow -lt $readyBy -and -not $modelProcess.HasExited) {
                try {
                    $modelReady = (Invoke-RestMethod "$modelUrl/health" -TimeoutSec 1).status -eq 'ok'
                    if ($modelReady) { break }
                } catch { }
                Start-Sleep -Milliseconds 250
            }
            if (-not $modelReady) { throw "本地模型启动失败，详见 $modelLog.stderr.log。" }
        }
    }
    if ($Check) {
        $checkArgs = @((Join-Path $agentRoot 'bin\fingraph.mjs'), '--check')
        if ($Demo) { $checkArgs += '--demo' }
        elseif ($Offline) { $checkArgs += '--offline' }
        Invoke-Checked 'node' $checkArgs
        exit 0
    }
    New-Item -ItemType Directory -Path $localState -Force | Out-Null
    if ($isolatedWeb) {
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
    if (-not $isolatedWeb) {
        try {
            $health = Invoke-RestMethod "$webUrl/api/health" -TimeoutSec 2
            $healthy = $health.status -eq 'ok' -and $health.engine -like '*NetworkX*'
        } catch { }
    }
    if (-not $healthy) {
        $appPath = Join-Path $projectRoot 'code\app.py'
        $logPrefix = if ($isolatedWeb) { "web-$port" } else { 'web' }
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
    $launchHint = if ($Demo) { '历史回放' } else { '输入 /web 打开研究页' }
    Write-Host "FinGragh Agent · $webUrl · $launchHint"
    $agentArguments = @((Join-Path $agentRoot 'bin\fingraph.mjs'))
    if ($Demo) { $agentArguments += '--demo' }
    elseif ($Offline) { $agentArguments += '--offline' }
    if ($Prompt) { $agentArguments += @('--print', '--no-session', $Prompt) }
    Invoke-Checked 'node' $agentArguments
} finally {
    if ($webProcess -and -not $webProcess.HasExited) { Stop-Process -Id $webProcess.Id -ErrorAction SilentlyContinue }
    if ($modelProcess -and -not $modelProcess.HasExited) { Stop-Process -Id $modelProcess.Id -ErrorAction SilentlyContinue }
    foreach ($name in $originalModelEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $originalModelEnvironment[$name], 'Process')
    }
    $env:FINGRAPH_AS_OF = $originalAsOf
    $env:FINGRAPH_PORT = $originalPort
    $env:FINGRAPH_OFFLINE = $originalOffline
    Pop-Location
}
