from pathlib import Path
from core.symfonium_watch import SymfoniumWatchManager, generate_qr_svg


class DummyCfg:
    def __init__(self, tmp_path):
        self.data = {
            "jellyfin": {"base_url": "http://127.0.0.1:8096", "api_key": ""},
            "soulseek": {"transfer_path": str(tmp_path / "Transfer")},
            "playlists": {"path": str(tmp_path / "Playlists")},
            "symfonium_watch": {
                "playlist_name": "Samsung Watch Sync",
                "max_tracks": 50,
                "max_size_mb": 256,
                "target_bitrate_kbps": 160,
            },
        }

    def get(self, path, default=None):
        cur = self.data
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur


def test_qr_svg_and_watch_playlist(tmp_path):
    svg = generate_qr_svg("http://192.168.1.10:8096")
    assert "<svg" in svg

    transfer = tmp_path / "Transfer" / "Daft Punk" / "Discovery (2001)"
    transfer.mkdir(parents=True)
    (transfer / "01 - One More Time.flac").write_bytes(b"audio")

    mgr = SymfoniumWatchManager(cfg_manager=DummyCfg(tmp_path))
    result = mgr.build_watch_playlist(dry_run=False)
    assert result["track_count"] == 1
    assert Path(result["m3u8_path"]).exists()
