#!/usr/bin/env bash
# Remove a fixed storage slot on a Linux systemd Docker host.
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo 'Run as root on the Docker host.' >&2; exit 1; fi
slot=${1:-}
root=${2:-${PANEL_DATA:-/srv/minepanel}}
force=${3:-}
if [[ ! $slot =~ ^[a-z0-9][a-z0-9-]{0,63}$ ]]; then
  echo 'Usage: deploy/fixed-volume-remove.sh SLOT [ROOT] [--force]' >&2; exit 1
fi
if [[ $root != /* || $root == *[$'\n\r\t ']* ]]; then echo 'ROOT must be an absolute path without whitespace.' >&2; exit 1; fi
mountpoint="$root/fixed/$slot"
image="$root/disks/$slot.ext4"
unit=$(systemd-escape --path --suffix=mount "$mountpoint")
if [[ "$force" != "--force" && -d "$mountpoint/data" && -n $(ls -A "$mountpoint/data" 2>/dev/null || true) ]]; then
  echo 'Slot data directory is not empty; pass --force to delete.' >&2; exit 1
fi
# Detach from docker.service BEFORE stopping the mount unit so systemd never stops Docker.
rm -f "/etc/systemd/system/docker.service.d/minepanel-$slot.conf"
systemctl daemon-reload
systemctl disable --now "$unit" 2>/dev/null || true
rm -f "/etc/systemd/system/$unit"
systemctl daemon-reload
rm -f "$image"
if [[ -d "$mountpoint" ]]; then
  rmdir "$mountpoint" 2>/dev/null || true
fi
echo "Removed fixed slot $slot."
