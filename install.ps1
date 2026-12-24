<#
.SYNOPSIS
    MinePanel Windows Installer / Launcher (supports Docker or Bare-Metal Native Python).
    Prompts for custom/auto-allocated port and HTTP/HTTPS certificate setup.
.EXAMPLE
    .\install.ps1 -Mode docker
    .\install.ps1 -Mode native
#>
param(
    [ValidateSet("docker", "native")]
    [string]$Mode = "",
    [int]$PanelPort = 0,
    [string]$DataDir = "$PSScriptRoot\minepanel-data"
)

$ErrorActionPreference = "Stop"

function Test-PortInUse([int]$Port) {
    try {
        $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $Port)
        $l.Start()
        $l.Stop()
        return $false
    } catch {
        return $true
    }
}

function Find-FreePort([int]$StartPort = 8080) {
    $p = $StartPort
    while (Test-PortInUse $p) { $p++ }
    return $p
}

if (-not $Mode) {
    Write-Host "MinePanel Windows Setup" -ForegroundColor Cyan
    Write-Host "  [1] Docker Desktop (recommended — isolated containers)"
    Write-Host "  [2] Native / Bare-Metal (runs Python FastAPI directly on Windows)"
    $choice = Read-Host "Select mode [1/2]"
    $Mode = if ($choice -eq "2") { "native" } else { "docker" }
}

if ($PanelPort -le 0) {
    $portInput = Read-Host "Dashboard port [8080, or 'auto' to pick next free port]"
    if ($portInput -eq "auto" -or [string]::IsNullOrWhiteSpace($portInput)) {
        $PanelPort = Find-FreePort 8080
        Write-Host "Auto-selected free port: $PanelPort" -ForegroundColor Green
    } else {
        $desired = [int]$portInput
        if (Test-PortInUse $desired) {
            $PanelPort = Find-FreePort ($desired + 1)
            Write-Host "Port $desired is already in use — auto-allocated free port: $PanelPort" -ForegroundColor Yellow
        } else {
            $PanelPort = $desired
        }
    }
}

$scheme = "http"
$cookieSecure = "false"
$sslCert = ""
$sslKey = ""
$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    Write-Host "`nProtocol setup:" -ForegroundColor Cyan
    Write-Host "  [1] HTTP (local / behind Cloudflare Tunnel or reverse proxy)"
    Write-Host "  [2] HTTPS — self-signed certificate"
    Write-Host "  [3] HTTPS — custom certificate / reverse proxy cert path"
    $tlsChoice = Read-Host "Select protocol [1/2/3] (default 1)"
    if ($tlsChoice -eq "2") {
        $scheme = "https"
        $cookieSecure = "true"
        $certDir = Join-Path $DataDir "certs"
        New-Item -ItemType Directory -Force -Path $certDir | Out-Null
        $sslCert = Join-Path $certDir "cert.pem"
        $sslKey = Join-Path $certDir "key.pem"
        if (Get-Command openssl -ErrorAction SilentlyContinue) {
            openssl req -x509 -newkey rsa:2048 -nodes -keyout $sslKey -out $sslCert -days 365 -subj "/CN=minepanel.local"
            Write-Host "Generated self-signed cert in $certDir" -ForegroundColor Green
        } else {
            Write-Host "Note: openssl not found in PATH — provide cert.pem/key.pem in $certDir or use HTTP." -ForegroundColor Yellow
        }
    } elseif ($tlsChoice -eq "3") {
        $scheme = "https"
        $cookieSecure = "true"
        $sslCert = Read-Host "Path to TLS certificate (fullchain.pem / cert.pem)"
        $sslKey = Read-Host "Path to TLS private key (privkey.pem / key.pem)"
    }
    $demoChoice = Read-Host "`nInstall the demo server (Fabric 1.21.1 survival + voice chat)? [y/N]"
    $installDemo = if ($demoChoice -match '^[yY]') { "true" } else { "false" }
    $specChoice = Read-Host "Would you like to install the spectator bot? This will appear on the management UI of the server, it can be installed later anyways [y/N]"
    $installSpectator = if ($specChoice -match '^[yY]') { "true" } else { "false" }
    $secret = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 48 | ForEach-Object { [char]$_ })
    $adminPw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
    @"
PANEL_PORT=$PanelPort
PANEL_PUBLIC_URL=${scheme}://127.0.0.1:$PanelPort
COOKIE_SECURE=$cookieSecure
SSL_CERTFILE=$sslCert
SSL_KEYFILE=$sslKey
INSTALL_DEMO=$installDemo
PUBLIC_GAME_HOST=127.0.0.1
PANEL_SESSION_SECRET=$secret
ADMIN_PASSWORD=$adminPw
DATA_DIR=$DataDir
"@ | Set-Content -Path $envFile -Encoding UTF8
}

function Show-Summary {
    Write-Host @"

 __  __ ___ _   _ _____ ____   _    _   _ _____ _     
|  \/  |_ _| \ | | ____|  _ \ / \  | \ | | ____| |    
| |\/| || ||  \| |  _| | |_) / _ \ |  \| |  _| | |    
| |  | || || |\  | |___|  __/ ___ \| |\  | |___| |___ 
|_|  |_|___|_| \_|_____|_| /_/   \_\_| \_|_____|_____|

"@ -ForegroundColor Green
    Write-Host "  Mode        : $Mode"
    Write-Host "  Dashboard   : ${scheme}://127.0.0.1:$PanelPort"
    Write-Host "  Protocol    : $($scheme.ToUpper()) (COOKIE_SECURE=$cookieSecure)"
    Write-Host "  Demo Server : $installDemo"
    Write-Host "  Data Dir    : $DataDir"
    Write-Host "  Env File    : $envFile (admin password stored inside)"
    Write-Host "  Uninstall   : .\uninstall.ps1`n"
}

if ($Mode -eq "docker") {
    Write-Host "==> Starting MinePanel in Docker Desktop..." -ForegroundColor Cyan
    $env:PANEL_PORT = "$PanelPort"
    docker compose -f (Join-Path $PSScriptRoot "docker-compose.windows.yml") up -d --build
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed. Ensure Docker Desktop (WSL2) is running."
    }
    if ($installSpectator -eq "true") {
        Write-Host "==> Building optional CCTV spectator bot image..." -ForegroundColor Cyan
        docker compose -f (Join-Path $PSScriptRoot "docker-compose.spectator.yml") build
    }
    Show-Summary
} else {
    Write-Host "==> Setting up MinePanel natively (bare-metal Python)..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    $venv = Join-Path $PSScriptRoot ".venv"
    if (-not (Test-Path $venv)) {
        python -m venv $venv
    }
    & "$venv\Scripts\pip.exe" install --upgrade pip
    & "$venv\Scripts\pip.exe" install -r (Join-Path $PSScriptRoot "requirements.txt")
    $env:DATA_DIR = $DataDir
    $env:PANEL_PORT = "$PanelPort"
    Show-Summary
    & "$venv\Scripts\uvicorn.exe" manager.app:create_app --factory --host 0.0.0.0 --port $PanelPort
}
