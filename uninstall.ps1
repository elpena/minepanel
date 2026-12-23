<#
.SYNOPSIS
    MinePanel Windows Uninstaller — choose which components to remove or keep.
#>
param(
    [string]$DataDir = "$PSScriptRoot\minepanel-data"
)

Write-Host @"
 __  __ ___ _   _ _____ ____   _    _   _ _____ _     
|  \/  |_ _| \ | | ____|  _ \ / \  | \ | | ____| |    
| |\/| || ||  \| |  _| | |_) / _ \ |  \| |  _| | |    
| |  | || || |\  | |___|  __/ ___ \| |\  | |___| |___ 
|_|  |_|___|_| \_|_____|_| /_/   \_\_| \_|_____|_____|
                    UNINSTALLER
"@ -ForegroundColor Red

Write-Host "Select what to remove:"
Write-Host "  [1] MinePanel containers only (keep game servers, volumes & data)"
Write-Host "  [2] MinePanel + game server containers (keep world data/volumes)"
Write-Host "  [3] Remove ALL (containers, images, volumes & data directory)"
Write-Host "  [4] Custom (choose each component)"
$choice = Read-Host "Choice [1/2/3/4]"

$rmPanel = $true
$rmGames = $false
$rmVolumes = $false
$rmImages = $false
$rmData = $false

switch ($choice) {
    "2" { $rmGames = $true }
    "3" { $rmGames = $true; $rmVolumes = $true; $rmImages = $true; $rmData = $true }
    "4" {
        $rmGames = (Read-Host "Remove Minecraft game server & CCTV containers? [y/N]") -match '^[yY]'
        $rmVolumes = (Read-Host "Remove Docker volumes (minepanel_data)? [y/N]") -match '^[yY]'
        $rmImages = (Read-Host "Remove MinePanel Docker images? [y/N]") -match '^[yY]'
        $rmData = (Read-Host "Delete local data dir ($DataDir) and .env? [y/N]") -match '^[yY]'
    }
}

Write-Host "`n==> Removing selected components..." -ForegroundColor Yellow

if ($rmPanel) {
    docker rm -f minepanel minepanel-tunnel 2>$null | Out-Null
    Write-Host "  [OK] Removed MinePanel panel containers" -ForegroundColor Green
}
if ($rmGames) {
    $ids = docker ps -a --filter "name=mp-" --format "{{.ID}}" 2>$null
    if ($ids) { docker rm -f $ids | Out-Null }
    Write-Host "  [OK] Removed Minecraft / CCTV containers" -ForegroundColor Green
}
if ($rmVolumes) {
    docker volume rm minepanel_data 2>$null | Out-Null
    Write-Host "  [OK] Removed Docker volume minepanel_data" -ForegroundColor Green
}
if ($rmImages) {
    docker rmi -f minepanel-manager:local minepanel-gateway:local minepanel-spectator:local 2>$null | Out-Null
    Write-Host "  [OK] Removed MinePanel Docker images" -ForegroundColor Green
}
if ($rmData) {
    if (Test-Path $DataDir) { Remove-Item -Recurse -Force $DataDir }
    $envFile = Join-Path $PSScriptRoot ".env"
    if (Test-Path $envFile) { Remove-Item -Force $envFile }
    Write-Host "  [OK] Deleted $DataDir and .env" -ForegroundColor Green
}

Write-Host "`nUninstall complete. (Docker Desktop itself is left installed.)" -ForegroundColor Cyan
