# musicServer

A **2-service self-hosted music automation & streaming stack** built on [Nezreka/SoulSync](https://github.com/Nezreka/SoulSync) (MIT License):

1. **Jellyfin** (`:8096`) — your media server.
2. **musicServer** (`:8008`) — SoulSync with **integrated embedded Soulseek (`slskd`)**, **4-source taste sync** (ListenBrainz, Last.fm, YouTube, Spotify), **Jellyfin auto-formatted paths**, and **Symfonium + Samsung Galaxy Watch (Wear OS) auto-link**.

No separate `slskd` container or extra *arr stack required.

## Quick Start (2-Service Docker Compose)

```bash
cp .env.example .env
docker compose up -d --build
```

- **musicServer WebUI & MusicServer Hub**: `http://localhost:8008` (visit `/music-hub`)
- **Jellyfin**: `http://localhost:8096`

## Quick Start (Proxmox Debian 12 LXC)

On your Proxmox VE host:

```bash
curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/deploy/proxmox/create-lxc.sh | bash
```

Or inside an existing Debian 12/13 LXC:

```bash
curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/scripts/install-proxmox-lxc.sh | bash
```

## Key Features

- **Integrated Embedded Soulseek**: `slskd` runs as a managed subprocess bound to `127.0.0.1:5030` with auto-generated API keys and encrypted credentials at rest.
- **Jellyfin Auto-Formatted Paths**: Automatically organizes downloads and existing libraries into `Album Artist/Album (Year)/[Disc N/]01 - Title.ext`, extracts `cover.jpg`, and triggers Jellyfin library scans.
- **4-Source Taste Sync**: Pulls loved/top/recent/playlist tracks from **ListenBrainz**, **Last.fm**, **YouTube / YT Music**, and **Spotify**, deduplicates and ranks them, and auto-queues missing tracks to Soulseek.
- **Symfonium & Samsung Galaxy Watch**: Generates QR pairing codes, Jellyfin Quick Connect codes, and a storage-budgeted `Samsung Watch Sync.m3u8` + Jellyfin playlist for offline Wear OS playback.

## Documentation

- [Proxmox LXC Deployment Guide](docs/PROXMOX_DEPLOYMENT.md)
- [Symfonium & Samsung Galaxy Watch Setup](docs/SYMFONIUM_SAMSUNG_WATCH.md)

## License

MIT License — see [license.txt](license.txt). Based on [Nezreka/SoulSync](https://github.com/Nezreka/SoulSync).
