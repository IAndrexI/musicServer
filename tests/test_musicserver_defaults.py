import json
from pathlib import Path
from core.settings import ConfigManager


def test_default_config_is_jellyfin_first(tmp_path):
    cfg = ConfigManager(config_path=str(tmp_path / "config.json"))
    cfg.database_path = tmp_path / "music.db"
    defaults = cfg._get_default_config()

    assert defaults["active_media_server"] == "jellyfin"
    assert defaults["soulseek"]["slskd_url"] == "http://127.0.0.1:5030"
    assert defaults["soulseek"]["embedded"]["enabled"] is True
    assert "$album ($year)" in defaults["file_organization"]["templates"]["album_path"]
    assert "soulseek.embedded.password" in ConfigManager._SENSITIVE_PATHS


def test_config_example_json_valid():
    data = json.loads(Path("config/config.example.json").read_text(encoding="utf-8"))
    assert data["active_media_server"] == "jellyfin"
    assert data["soulseek"]["embedded"]["enabled"] is True
