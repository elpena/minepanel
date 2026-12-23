#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/minepanel}"
DATA_DIR="${DATA_DIR:-/srv/minepanel}"

cat <<'EOF'
 __  __ ___ _   _ _____ ____   _    _   _ _____ _     
|  \/  |_ _| \ | | ____|  _ \ / \  | \ | | ____| |    
| |\/| || ||  \| |  _| | |_) / _ \ |  \| |  _| | |    
| |  | || || |\  | |___|  __/ ___ \| |\  | |___| |___ 
|_|  |_|___|_| \_|_____|_| /_/   \_\_| \_|_____|_____|
                    UNINSTALLER
EOF

echo
echo "Select what to remove:"
echo "  [1] MinePanel containers only (keep game servers, volumes & data)"
echo "  [2] MinePanel + game server containers (keep world data/volumes)"
echo "  [3] Remove ALL (containers, images, volumes, app & data dirs)"
echo "  [4] Custom (choose each component)"
read -r -p "Choice [1/2/3/4]: " choice

RM_PANEL=1
RM_GAMES=0
RM_VOLUMES=0
RM_IMAGES=0
RM_DATA=0
RM_DOCKER=0

case "${choice:-1}" in
  2) RM_GAMES=1 ;;
  3) RM_GAMES=1; RM_VOLUMES=1; RM_IMAGES=1; RM_DATA=1 ;;
  4)
    read -r -p "Remove Minecraft game server & CCTV containers? [y/N]: " a; [[ "$a" =~ ^[yY] ]] && RM_GAMES=1
    read -r -p "Remove Docker volumes (minepanel_data)? [y/N]: " a; [[ "$a" =~ ^[yY] ]] && RM_VOLUMES=1
    read -r -p "Remove MinePanel Docker images? [y/N]: " a; [[ "$a" =~ ^[yY] ]] && RM_IMAGES=1
    read -r -p "Delete $APP_DIR and $DATA_DIR? [y/N]: " a; [[ "$a" =~ ^[yY] ]] && RM_DATA=1
    read -r -p "Uninstall Docker Engine itself? [y/N]: " a; [[ "$a" =~ ^[yY] ]] && RM_DOCKER=1
    ;;
esac

echo
echo "==> Removing selected components..."

if [[ $RM_PANEL -eq 1 ]]; then
  docker rm -f minepanel minepanel-tunnel >/dev/null 2>&1 || true
  echo "  [OK] Removed MinePanel panel containers"
fi
if [[ $RM_GAMES -eq 1 ]]; then
  ids=$(docker ps -a --filter "name=mp-" -q 2>/dev/null || true)
  [[ -n "$ids" ]] && docker rm -f $ids >/dev/null 2>&1 || true
  echo "  [OK] Removed Minecraft / CCTV containers"
fi
if [[ $RM_VOLUMES -eq 1 ]]; then
  docker volume rm minepanel_data >/dev/null 2>&1 || true
  echo "  [OK] Removed Docker volume minepanel_data"
fi
if [[ $RM_IMAGES -eq 1 ]]; then
  docker rmi -f minepanel-manager:local minepanel-gateway:local minepanel-spectator:local >/dev/null 2>&1 || true
  echo "  [OK] Removed MinePanel Docker images"
fi
if [[ $RM_DATA -eq 1 ]]; then
  rm -rf "$APP_DIR" "$DATA_DIR" /usr/local/bin/minepanel
  echo "  [OK] Deleted $APP_DIR, $DATA_DIR, and /usr/local/bin/minepanel"
fi
if [[ $RM_DOCKER -eq 1 ]]; then
  systemctl stop docker >/dev/null 2>&1 || true
  apt-get purge -y docker-ce docker-ce-cli containerd.io docker-compose-plugin >/dev/null 2>&1 || true
  echo "  [OK] Uninstalled Docker Engine"
fi

echo
echo "Uninstall complete."
