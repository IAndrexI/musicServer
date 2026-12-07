# Proxmox Debian LXC Deployment

**ProtuSound** runs natively inside a single unprivileged **Debian 12 (Bookworm)** LXC on Proxmox VE with **only 2 systemd services**:

1. `jellyfin.service` (`:8096`)
2. `protusound.service` (`:8008`, with embedded `slskd` on `127.0.0.1:5030` and P2P on `:50300`)

## 1-Step Proxmox VE Host Command

Paste this into your **Proxmox VE host shell**:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/deploy/proxmox/create-lxc.sh)"
```

It automatically:
- Picks the next free `CTID`
- Detects your `rootdir` storage (`local-lvm` / `local-zfs`) and `vztmpl` storage
- Downloads the Debian 12 template if not already cached
- Creates an unprivileged LXC (`protusound`, `nesting=1`, DHCP)
- Installs Jellyfin + ProtuSound (with integrated Soulseek) and prints your URLs

## Install Inside an Existing Debian 12/13 LXC

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/scripts/install-proxmox-lxc.sh)"
```

## Shared Music Storage

Both `jellyfin` and `protusound` belong to the `media` group and share `/srv/music` (`chmod 2775`).
`/opt/protusound/Transfer` is symlinked to `/srv/music`, so every track downloaded and formatted by **ProtuSound** is immediately readable by Jellyfin.
