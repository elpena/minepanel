#!/usr/bin/env bash
# Run on a Linux systemd Docker host (or via nsenter from the manager).
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo 'Run as root on the Docker host.' >&2; exit 1; fi
slot=${1:-}
gib=${2:-}
root=${3:-${PANEL_DATA:-/srv/minepanel}}
if [[ ! $slot =~ ^[a-z0-9][a-z0-9-]{0,63}$ || ! $gib =~ ^[0-9]+$ ]] || (( gib < 2 || gib > 10000 )); then
  echo 'Usage: deploy/fixed-volume.sh SLOT CAPACITY_GiB [ROOT]' >&2; exit 1
fi
if [[ $root != /* || $root == *[$'\n\r\t ']* ]]; then echo 'PANEL_DATA must be an absolute path without whitespace.' >&2; exit 1; fi
for tool in fallocate mkfs.ext4 systemd-escape systemctl; do command -v "$tool" >/dev/null; done
mkdir -p "$root/disks" "$root/fixed/$slot"
image="$root/disks/$slot.ext4"
mountpoint="$root/fixed/$slot"
unit=$(systemd-escape --path --suffix=mount "$mountpoint")
if [[ -e $image || -e /etc/systemd/system/$unit ]] || mountpoint -q "$mountpoint"; then
  echo 'Slot already exists; refusing to overwrite it.' >&2; exit 1
fi
if [[ -n $(ls -A "$mountpoint") ]]; then echo 'Mount directory is not empty.' >&2; exit 1; fi
fallocate -l "${gib}G" "$image"
chmod 600 "$image"
mkfs.ext4 -q -m 0 "$image"
cat > "/etc/systemd/system/$unit" <<UNIT
[Unit]
Description=MinePanel fixed storage $slot
Before=docker.service
[Mount]
What=$image
Where=$mountpoint
Type=ext4
Options=loop,nodev,nosuid
[Install]
WantedBy=multi-user.target
UNIT
mkdir -p /etc/systemd/system/docker.service.d
cat > "/etc/systemd/system/docker.service.d/minepanel-$slot.conf" <<UNIT
[Unit]
Wants=$unit
After=$unit
UNIT
systemctl daemon-reload
systemctl enable --now "$unit"
mkdir -p "$mountpoint/data"
chown 1000:1000 "$mountpoint/data"
echo "Provisioned $slot: ${gib} GiB."
