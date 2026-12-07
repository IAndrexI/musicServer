# Proxmox Debian LXC Deployment

`musicServer` is designed to run natively inside a single unprivileged **Debian 12 (Bookworm)** LXC on Proxmox VE with **only 2 systemd services**:

1. `jellyfin.service` (`:8096`)
2. `musicserver.service` (`:8008`, with embedded `slskd` on `127.0.0.1:5030` and P2P on `:50300`)

## Option A: Provision from Proxmox VE Host

```bash
CTID=120 HOSTNAME=musicserver IP_CIDR=dhcp \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/deploy/proxmox/create-lxc.sh)"
```

## Option B: Install Inside an Existing Debian 12/13 LXC

```bash
curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/scripts/install-proxmox-lxc.sh | bash
```

## Shared Music Storage

Both `jellyfin` and `musicserver` belong to the `media` group and share `/srv/music` (`chmod 2775`).
`/opt/musicserver/Transfer` is symlinked to `/srv/music`, so every track downloaded and formatted by `musicServer` is immediately readable by Jellyfin.
