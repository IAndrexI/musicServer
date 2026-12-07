<p align="center">
  <img src="./assets/protusound-logo.png" alt="ProtuSound" width="180">
</p>

<h1 align="center">ProtuSound</h1>

<p align="center">
  A <strong>2-service self-hosted music automation &amp; streaming stack</strong> built on
  <a href="https://github.com/Nezreka/SoulSync">Nezreka/SoulSync</a> (MIT License):
</p>

1. **Jellyfin** (`:8096`) — your media server.
2. **ProtuSound** (`:8008`) — SoulSync with **integrated embedded Soulseek (`slskd`)**, **4-source taste sync** (ListenBrainz, Last.fm, YouTube, Spotify), **Jellyfin auto-formatted paths**, and **Symfonium + Samsung Galaxy Watch (Wear OS) auto-link**.

No separate `slskd` container or extra *arr stack required.

## 1-Step Proxmox LXC Install

Run this single command in your **Proxmox VE host shell** — it auto-picks the next CTID, detects storage, downloads the Debian 12 template if needed, creates the LXC, and installs Jellyfin + ProtuSound:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/IAndrexI/musicServer/main/deploy/proxmox/create-lxc.sh)"
```

## Quick Start (2-Service Docker Compose)

```bash
cp .env.example .env
docker compose up -d --build
```

- **ProtuSound WebUI & Hub**: `http://localhost:8008` (visit `/music-hub`)
- **Jellyfin**: `http://localhost:8096`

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
