#!/usr/bin/env bash
set -euo pipefail

# ProtuSound 1-Step Proxmox VE LXC Creator
# Run directly on your Proxmox VE host shell:
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/deploy/proxmox/create-lxc.sh)"

if ! command -v pct >/dev/null 2>&1; then
  echo "Error: 'pct' not found. Run this command on your Proxmox VE host shell."
  exit 1
fi

CTID="${CTID:-$(pvesh get /cluster/nextid)}"
HOSTNAME="${HOSTNAME:-protusound}"
CORES="${CORES:-4}"
MEMORY="${MEMORY:-4096}"
SWAP="${SWAP:-1024}"
DISK="${DISK:-32}"
BRIDGE="${BRIDGE:-vmbr0}"
IP_CIDR="${IP_CIDR:-dhcp}"

# Auto-detect rootfs storage (prefer local-lvm, then local-zfs, then first rootdir storage)
if [[ -z "${STORAGE:-}" ]]; then
  if pvesm status -content rootdir | awk 'NR>1 {print $1}' | grep -qx "local-lvm"; then
    STORAGE="local-lvm"
  elif pvesm status -content rootdir | awk 'NR>1 {print $1}' | grep -qx "local-zfs"; then
    STORAGE="local-zfs"
  else
    STORAGE="$(pvesm status -content rootdir | awk 'NR>1 {print $1; exit}')"
  fi
fi

# Auto-detect template storage & ensure Debian 12 template is present
TPL_STORAGE="${TPL_STORAGE:-$(pvesm status -content vztmpl | awk 'NR>1 {print $1; exit}')}"
TEMPLATE="${TEMPLATE:-$(pveam list "$TPL_STORAGE" 2>/dev/null | awk '/debian-12-standard/ {print $1; exit}')}"

if [[ -z "$TEMPLATE" ]]; then
  echo "Updating Proxmox appliance list and downloading Debian 12 template..."
  pveam update
  REMOTE_TPL="$(pveam available -section system | awk '/debian-12-standard/ {print $2; exit}')"
  pveam download "$TPL_STORAGE" "$REMOTE_TPL"
  TEMPLATE="${TPL_STORAGE}:vztmpl/${REMOTE_TPL}"
fi

echo "Creating ProtuSound Debian 12 LXC (CTID=$CTID, Storage=$STORAGE, Bridge=$BRIDGE)..."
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
echo "Waiting for LXC $CTID network..."
for _ in $(seq 1 20); do
  LXC_IP="$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}' || true)"
  if [[ -n "$LXC_IP" ]]; then
    break
  fi
  sleep 2
done

pct exec "$CTID" -- bash -c "apt-get update && apt-get install -y curl git ca-certificates"
pct exec "$CTID" -- bash -c "curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/scripts/install-proxmox-lxc.sh | bash"

LXC_IP="$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}' || echo '<LXC-IP>')"
echo ""
echo "=================================================="
echo "  ProtuSound LXC $CTID is ready!"
echo "  ProtuSound WebUI : http://${LXC_IP}:8008"
echo "  ProtuSound Hub   : http://${LXC_IP}:8008/music-hub"
echo "  Jellyfin         : http://${LXC_IP}:8096"
echo "=================================================="
