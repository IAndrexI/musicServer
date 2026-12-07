#!/usr/bin/env bash
set -euo pipefail

# Proxmox VE Host Helper: Provision a Debian 12 LXC for musicServer + Jellyfin
CTID="${CTID:-120}"
HOSTNAME="${HOSTNAME:-musicserver}"
CORES="${CORES:-4}"
MEMORY="${MEMORY:-4096}"
SWAP="${SWAP:-1024}"
DISK="${DISK:-32G}"
STORAGE="${STORAGE:-local-lvm}"
BRIDGE="${BRIDGE:-vmbr0}"
IP_CIDR="${IP_CIDR:-dhcp}"
TEMPLATE="${TEMPLATE:-local:vztmpl/debian-12-standard_12.7-1_amd64.tar.zst}"

if ! command -v pct >/dev/null 2>&1; then
  echo "Error: pct not found. Run this script on your Proxmox VE host."
  exit 1
fi

echo "Creating Debian 12 LXC CTID=$CTID ($HOSTNAME)..."
pct create "$CTID" "$TEMPLATE" \
  --hostname "$HOSTNAME" \
  --cores "$CORES" \
  --memory "$MEMORY" \
  --swap "$SWAP" \
  --rootfs "${STORAGE}:${DISK}" \
  --net0 "name=eth0,bridge=${BRIDGE},ip=${IP_CIDR}" \
  --unprivileged 1 \
  --features nesting=1 \
  --onboot 1

pct start "$CTID"
echo "Waiting for LXC network..."
sleep 5

pct exec "$CTID" -- bash -c "apt-get update && apt-get install -y curl git ca-certificates"
pct exec "$CTID" -- bash -c "curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/scripts/install-proxmox-lxc.sh | bash"

echo "Done! LXC $CTID is running Jellyfin (:8096) and musicServer (:8008)."
