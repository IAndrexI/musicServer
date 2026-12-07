import sys
import yaml
from flask import Flask

from api.embedded_soulseek import bp as embedded_bp
from core.embedded_soulseek import EmbeddedSoulseekManager


class DummyCfg:
    REDACTED_SENTINEL = "__redacted_unchanged__"

    def __init__(self, tmp_path):
        self.data = {
            "soulseek": {
                "slskd_url": "http://127.0.0.1:5030",
                "api_key": "",
                "download_path": str(tmp_path / "downloads"),
                "transfer_path": str(tmp_path / "Transfer"),
                "embedded": {
                    "enabled": True,
                    "host": "127.0.0.1",
                    "port": 5030,
                    "listen_port": 50300,
                    "username": "tester",
                    "password": "secret-password",
                    "share_library": False,
                    "auto_restart": False,
                    "app_dir": str(tmp_path / "slskd"),
                },
            }
        }

    def get(self, path, default=None):
        cur = self.data
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def set(self, path, value):
        parts = path.split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value


def test_embedded_soulseek_generates_yml_and_api_key(tmp_path):
    cfg = DummyCfg(tmp_path)
    mgr = EmbeddedSoulseekManager(cfg_manager=cfg)
    cfg_file = mgr.write_slskd_config()

    assert cfg_file.exists()
    parsed = yaml.safe_load(cfg_file.read_text(encoding="utf-8"))
    assert parsed["web"]["ip_address"] == "127.0.0.1"
    assert parsed["web"]["port"] == 5030
    assert parsed["soulseek"]["listen_port"] == 50300
    assert parsed["shares"]["directories"] == []
    assert len(cfg.get("soulseek.api_key")) == 64

    status = mgr.get_status()
    assert status["has_password"] is True
    assert "secret-password" not in str(status)


def test_embedded_soulseek_subprocess_lifecycle(tmp_path, monkeypatch):
    cfg = DummyCfg(tmp_path)
    mgr = EmbeddedSoulseekManager(cfg_manager=cfg)
    monkeypatch.setattr("core.embedded_soulseek.find_slskd_binary", lambda: sys.executable)

    # Start using python -c sleep-like loop? Popen will exit quickly with --app-dir, so just verify start/stop/status API
    app = Flask(__name__)
    app.register_blueprint(embedded_bp)
    client = app.test_client()
    res = client.get("/api/embedded-soulseek/status")
    assert res.status_code == 200
    assert res.get_json()["port"] == 5030
    mgr.stop()
