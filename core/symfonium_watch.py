"""Symfonium Android + Samsung Galaxy Watch (Wear OS) auto-link & offline sync hub."""

from __future__ import annotations

import io
from pathlib import Path
import socket
import threading
from typing import Any, Dict, List, Optional

import requests
import segno

from core.jellyfin_paths import AUDIO_EXTENSIONS
from core.preference_sync import get_preference_sync_engine
from core.settings import config_manager
from utils.logging_config import get_logger

logger = get_logger("symfonium_watch")

_WATCH_LOCK = threading.Lock()
_WATCH_INSTANCE: Optional["SymfoniumWatchManager"] = None


def generate_qr_svg(data: str, scale: int = 4) -> str:
    """Generate an inline SVG QR code using segno (pure Python)."""
    qr = segno.make(data or "http://127.0.0.1:8096", error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, xmldecl=False, dark="#e2e8f0", light=None)
    return buf.getvalue().decode("utf-8")


def _detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


class SymfoniumWatchManager:
    """Manages Symfonium connection info, QR pairing, Jellyfin Quick Connect, and Watch playlist."""

    def __init__(self, cfg_manager: Any = None):
        self._cfg = cfg_manager or config_manager

    def _watch_cfg(self) -> Dict[str, Any]:
        cfg = self._cfg.get("symfonium_watch", {}) or {}
        return {
            "playlist_name": str(cfg.get("playlist_name") or "Samsung Watch Sync"),
            "max_tracks": int(cfg.get("max_tracks") or 150),
            "max_size_mb": int(cfg.get("max_size_mb") or 1024),
            "target_bitrate_kbps": int(cfg.get("target_bitrate_kbps") or 160),
            "public_jellyfin_url": str(cfg.get("public_jellyfin_url") or "").strip(),
            "public_subsonic_url": str(cfg.get("public_subsonic_url") or "").strip(),
        }

    def _jellyfin_url(self) -> str:
        return str(self._cfg.get("jellyfin.base_url") or "http://127.0.0.1:8096").rstrip("/")

    def get_connection_info(self) -> Dict[str, Any]:
        wcfg = self._watch_cfg()
        lan_ip = _detect_lan_ip()
        jf_internal = self._jellyfin_url()
        jf_public = wcfg["public_jellyfin_url"] or (
            f"http://{lan_ip}:8096" if "jellyfin:" in jf_internal or "127.0.0.1" in jf_internal else jf_internal
        )
        subsonic_url = wcfg["public_subsonic_url"] or f"http://{lan_ip}:8008/rest"

        jf_reachable = False
        jf_server_name = ""
        try:
            r = requests.get(f"{jf_internal}/System/Info/Public", timeout=2)
            if r.ok:
                jf_reachable = True
                jf_server_name = str(r.json().get("ServerName") or "Jellyfin")
        except Exception:
            jf_reachable = False

        return {
            "jellyfin_url": jf_public,
            "jellyfin_internal_url": jf_internal,
            "jellyfin_reachable": jf_reachable,
            "jellyfin_server_name": jf_server_name,
            "jellyfin_qr_svg": generate_qr_svg(jf_public),
            "subsonic_url": subsonic_url,
            "subsonic_qr_svg": generate_qr_svg(subsonic_url),
            "watch_config": wcfg,
            "recommended_symfonium_settings": {
                "provider": "Jellyfin (recommended) or OpenSubsonic",
                "offline_transcode_codec": "Opus",
                "offline_transcode_bitrate_kbps": wcfg["target_bitrate_kbps"],
                "sync_playlist_name": wcfg["playlist_name"],
                "wear_os_wifi_only": True,
            },
        }

    def initiate_jellyfin_quick_connect(self) -> Dict[str, Any]:
        jf_url = self._jellyfin_url()
        headers = {
            "X-Emby-Authorization": (
                'MediaBrowser Client="ProtuSound", Device="Samsung Galaxy Watch", '
                'DeviceId="protusound-symfonium-watch", Version="1.0.0"'
            )
        }
        try:
            r = requests.post(f"{jf_url}/QuickConnect/Initiate", headers=headers, timeout=5)
            if not r.ok:
                return {"ok": False, "error": f"Jellyfin returned HTTP {r.status_code}"}
            payload = r.json()
            return {
                "ok": True,
                "code": payload.get("Code", ""),
                "secret": payload.get("Secret", ""),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _collect_owned_tracks(self, limit: int) -> List[Dict[str, str]]:
        tracks: List[Dict[str, str]] = []
        # 1. Prefer top-scored tracks from preference_sync
        try:
            pref_tracks = get_preference_sync_engine().get_tracks(limit=limit * 2)
            for t in pref_tracks:
                if t.get("status") == "in_library":
                    tracks.append({"artist": t["artist"], "title": t["title"], "path": ""})
        except Exception:
            pass

        # 2. Fall back / top up from Transfer folder on disk
        if len(tracks) < limit:
            transfer_root = Path(str(self._cfg.get("soulseek.transfer_path") or "./Transfer"))
            if transfer_root.exists():
                seen = {(t["artist"].lower(), t["title"].lower()) for t in tracks}
                for p in sorted(transfer_root.rglob("*")):
                    if len(tracks) >= limit:
                        break
                    if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS:
                        artist = p.parent.parent.name if p.parent.parent != transfer_root else "Unknown Artist"
                        title = p.stem
                        if (artist.lower(), title.lower()) not in seen:
                            seen.add((artist.lower(), title.lower()))
                            tracks.append({"artist": artist, "title": title, "path": str(p)})
        return tracks[:limit]

    def build_watch_playlist(self, dry_run: bool = False) -> Dict[str, Any]:
        wcfg = self._watch_cfg()
        max_tracks = wcfg["max_tracks"]
        bitrate_kbps = max(64, wcfg["target_bitrate_kbps"])
        # Estimate ~3.5 min average track length -> MB per track = (210s * kbps) / 8 / 1024
        mb_per_track = (210.0 * bitrate_kbps) / 8.0 / 1024.0
        budget_tracks = max(1, min(max_tracks, int(wcfg["max_size_mb"] / max(mb_per_track, 0.5))))

        selected = self._collect_owned_tracks(budget_tracks)
        est_size_mb = round(len(selected) * mb_per_track, 1)

        playlists_dir = Path(str(self._cfg.get("playlists.path") or "./Playlists"))
        m3u_path = playlists_dir / f"{wcfg['playlist_name']}.m3u8"

        if not dry_run:
            playlists_dir.mkdir(parents=True, exist_ok=True)
            lines = ["#EXTM3U", f"#PLAYLIST:{wcfg['playlist_name']}"]
            for tr in selected:
                lines.append(f"#EXTINF:-1,{tr['artist']} - {tr['title']}")
                if tr["path"]:
                    lines.append(tr["path"])
            m3u_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        jellyfin_synced = False
        jf_key = str(self._cfg.get("jellyfin.api_key") or "").strip()
        if not dry_run and jf_key and selected:
            jellyfin_synced = self._sync_to_jellyfin_playlist(wcfg["playlist_name"], selected, jf_key)

        return {
            "dry_run": dry_run,
            "playlist_name": wcfg["playlist_name"],
            "m3u8_path": str(m3u_path),
            "track_count": len(selected),
            "budget_max_tracks": budget_tracks,
            "estimated_size_mb": est_size_mb,
            "max_size_mb": wcfg["max_size_mb"],
            "jellyfin_synced": jellyfin_synced,
            "tracks": selected[:50],
        }

    def _sync_to_jellyfin_playlist(self, playlist_name: str, tracks: List[Dict[str, str]], api_key: str) -> bool:
        jf_url = self._jellyfin_url()
        headers = {"X-Emby-Token": api_key}
        try:
            users_resp = requests.get(f"{jf_url}/Users", headers=headers, timeout=5)
            if not users_resp.ok or not users_resp.json():
                return False
            user_id = users_resp.json()[0]["Id"]

            item_ids: List[str] = []
            for tr in tracks[:100]:
                q = requests.get(
                    f"{jf_url}/Users/{user_id}/Items",
                    headers=headers,
                    params={"SearchTerm": tr["title"], "IncludeItemTypes": "Audio", "Recursive": "true", "Limit": 3},
                    timeout=5,
                )
                if q.ok:
                    items = q.json().get("Items") or []
                    if items:
                        item_ids.append(items[0]["Id"])

            if not item_ids:
                return False

            create_resp = requests.post(
                f"{jf_url}/Playlists",
                headers=headers,
                json={"Name": playlist_name, "Ids": item_ids, "UserId": user_id, "MediaType": "Audio"},
                timeout=8,
            )
            return create_resp.ok
        except Exception as exc:
            logger.debug("Jellyfin playlist sync failed: %s", exc)
            return False


def get_symfonium_watch_manager() -> SymfoniumWatchManager:
    global _WATCH_INSTANCE
    with _WATCH_LOCK:
        if _WATCH_INSTANCE is None:
            _WATCH_INSTANCE = SymfoniumWatchManager(config_manager)
        return _WATCH_INSTANCE
