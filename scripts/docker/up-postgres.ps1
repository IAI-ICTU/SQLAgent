param(
    [switch]$Reset
)

$ErrorActionPreference = "Stop"

function Get-EnvFileValue {
    param(
        [string]$Name,
        [string]$DefaultValue
    )

    if (-not (Test-Path ".env")) {
        return $DefaultValue
    }

    $line = Get-Content ".env" | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) {
        return $DefaultValue
    }

    $value = $line.Substring($Name.Length + 1).Trim()
    return $value.Trim('"')
}

function Assert-DockerAvailable {
    try {
        docker version | Out-Null
    }
    catch {
        throw "Docker engine is not available. Start Docker Desktop first, then rerun this script."
    }
}

Assert-DockerAvailable

if ($Reset) {
    Write-Host "Removing existing Postgres container and volume..."
    docker compose down -v
}

$port = Get-EnvFileValue -Name "POSTGRES_PORT" -DefaultValue "5433"

Write-Host "Starting postgres service with Docker Compose..."
docker compose up -d postgres | Out-Host

Write-Host "Waiting for postgres to become healthy..."
$maxAttempts = 30
for ($i = 1; $i -le $maxAttempts; $i++) {
    try {
        $status = docker inspect -f "{{.State.Health.Status}}" sql-agents-db 2>$null
        if ($status -eq "healthy") {
            Write-Host "Postgres is healthy on localhost:$port"
            exit 0
        }
    }
    catch {
    }
    Start-Sleep -Seconds 2
}

throw "Postgres container did not become healthy in time. Check 'docker compose logs postgres'."
