#!/usr/bin/env bash
set -euo pipefail

# Native Debian 12/13 (Proxmox LXC) Installer for musicServer (2-Service Stack)
# Installs ONLY:
#   1. jellyfin.service
#   2. musicserver.service (with integrated slskd at /usr/local/bin/slskd)

REPO_URL="${REPO_URL:-https://github.com/IAndrexI/musicServer.git}"
APP_DIR="${APP_DIR:-/opt/musicserver}"
MUSIC_DIR="${MUSIC_DIR:-/srv/music}"
SLSKD_VERSION="${SLSKD_VERSION:-0.26.2}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root inside the Debian LXC."
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  ca-certificates curl gnupg git python3 python3-venv python3-dev \
  build-essential ffmpeg flac libchromaprint-tools libarchive-tools \
  sqlite3 unzip nodejs npm

# 1. Shared media group & /srv/music
groupadd -f media
id -u musicserver >/dev/null 2>&1 || useradd -r -m -d /var/lib/musicserver -s /usr/sbin/nologin -G media musicserver
mkdir -p "$MUSIC_DIR"
chown -R root:media "$MUSIC_DIR"
chmod 2775 "$MUSIC_DIR"

# 2. Install Jellyfin (official Debian repo)
if ! command -v jellyfin >/dev/null 2>&1; then
  curl -fsSL https://repo.jellyfin.org/install-debuntu.sh | bash
fi
usermod -aG media jellyfin || true
systemctl enable --now jellyfin

# 3. Install embedded slskd binary
ARCH="$(dpkg --print-architecture)"
case "$ARCH" in
  amd64) SLSKD_ARCH="linux-x64" ;;
  arm64) SLSKD_ARCH="linux-arm64" ;;
  *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac
curl -fsSL "https://github.com/slskd/slskd/releases/download/${SLSKD_VERSION}/slskd-${SLSKD_VERSION}-${SLSKD_ARCH}.zip" -o /tmp/slskd.zip
unzip -qo /tmp/slskd.zip -d /tmp/slskd
install -m 0755 /tmp/slskd/slskd /usr/local/bin/slskd
rm -rf /tmp/slskd /tmp/slskd.zip

# 4. Clone & build musicServer
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" pull --ff-only
else
  git clone --depth 1 "$REPO_URL" "$APP_DIR"
fi

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [[ -d "$APP_DIR/webui" ]]; then
  (cd "$APP_DIR/webui" && npm ci && npm run build)
fi

mkdir -p "$APP_DIR/config" "$APP_DIR/data/slskd" "$APP_DIR/downloads" "$APP_DIR/logs" "$APP_DIR/Playlists"
ln -sfn "$MUSIC_DIR" "$APP_DIR/Transfer"
chown -R musicserver:media "$APP_DIR"

cp "$APP_DIR/deploy/systemd/musicserver.service" /etc/systemd/system/musicserver.service
systemctl daemon-reload
systemctl enable --now musicserver

echo "Installation complete!"
echo "  Jellyfin:    http://$(hostname -I | awk '{print $1}'):8096"
echo "  musicServer: http://$(hostname -I | awk '{print $1}'):8008"
