# 日常使用启动脚本：沿用项目根目录和正式 .env，不初始化或删除数据卷。
Set-Location -LiteralPath $PSScriptRoot
$ErrorActionPreference = 'Stop'
try {
    if (-not (Test-Path -LiteralPath '.env' -PathType Leaf)) {
        throw '未找到正式环境 .env，请保留原有配置文件。'
    }
    # 隔离从 QA PowerShell 继承的变量；Compose 从正式 .env 重新读取配置。
    $names = @('COMPOSE_PROJECT_NAME','COMPOSE_FILE','COMPOSE_PROFILES','COMPOSE_ENV_FILES',
        'POSTGRES_USER','POSTGRES_PASSWORD','POSTGRES_DB','POSTGRES_PORT','WEB_PORT','JWT_SECRET',
        'LLM_API_URL','LLM_BASE_URL','LLM_API_KEY','LLM_MODEL','LLM_TIMEOUT_SECONDS',
        'CSU_API_KEY','CSU_MODEL','DEEPSEEK_API_KEY','DEEPSEEK_MODEL')
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $compose = @('--env-file','.env','-f','docker-compose.yml','-f','compose.deploy.yml')
    Get-Command docker -ErrorAction Stop | Out-Null

    # Docker 尚未启动时打开 Docker Desktop，并等待引擎可用。
    function Test-DockerReady {
        cmd.exe /d /c 'docker info --format "{{.ServerVersion}}" >nul 2>&1'
        return ($LASTEXITCODE -eq 0)
    }
    if (-not (Test-DockerReady)) {
        Write-Host '正在启动 Docker Desktop...'
        $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
            Start-Process -FilePath $desktop
        }
        $deadline = (Get-Date).AddMinutes(3)
        while (-not (Test-DockerReady)) {
            if ((Get-Date) -ge $deadline) { throw 'Docker 引擎未就绪，请检查 Docker Desktop。' }
            Start-Sleep -Seconds 2
        }
    }

    Write-Host '正在构建并启动 RetailOps 正式环境...'
    # 保留原 Compose 项目名和数据库卷；源码变化时由 Docker 自动更新镜像。
    & docker compose @compose up -d --build
    if ($LASTEXITCODE -ne 0) { throw '构建或启动失败，请查看上方 Docker 输出。' }

    # 根据实际映射端口打开网页，而非固定使用 QA 或开发服务器端口。
    $binding = & docker compose @compose port frontend 80
    if ($LASTEXITCODE -ne 0 -or -not $binding) { throw '无法获取前端网页端口。' }
    $port = ($binding | Select-Object -First 1).Trim().Split(':')[-1]
    $url = "http://127.0.0.1:$port"
    Write-Host '正在等待网页及后端就绪...'
    $deadline = (Get-Date).AddMinutes(2)
    while ($true) {
        try {
            # 仅等待实际服务可访问，不执行业务写入或测试套件。
            $response = Invoke-WebRequest -Uri "$url/api/stores" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
            if ($response.StatusCode -eq 200) { break }
        } catch {
            if ((Get-Date) -ge $deadline) { throw '服务未在限定时间内就绪，请查看 backend 和 frontend 日志。' }
        }
        if ((Get-Date) -ge $deadline) { throw '服务未在限定时间内就绪。' }
        Start-Sleep -Seconds 2
    }
    Write-Host "启动成功：$url" -ForegroundColor Green
    Start-Process $url
    exit 0
} catch {
    Write-Host "启动失败：$($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
