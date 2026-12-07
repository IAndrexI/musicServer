from core.preference_sync import PreferenceSyncEngine, normalize_key


class DummyCfg:
    def __init__(self, db_path):
        self.database_path = db_path
        self.data = {
            "listenbrainz": {"username": "lb_user", "token": ""},
            "lastfm": {"username": "lfm_user", "api_key": "lfm_key"},
            "preference_sync": {
                "auto_download": False,
                "max_downloads_per_run": 10,
                "youtube": {"playlist_urls": []},
                "spotify": {"playlist_urls": []},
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


def test_normalize_and_aggregate_multi_source(tmp_path):
    assert normalize_key("Daft Punk", "One More Time (Official Video)") == "daft punk::one more time"

    engine = PreferenceSyncEngine(cfg_manager=DummyCfg(tmp_path / "pref.db"), db_path=str(tmp_path / "pref.db"))
    ranked = engine.aggregate_preferences([
        {"artist": "Daft Punk", "title": "One More Time", "source": "listenbrainz", "weight": 2.0},
        {"artist": "Daft Punk", "title": "One More Time (Remastered)", "source": "lastfm", "weight": 3.0},
        {"artist": "Justice", "title": "D.A.N.C.E.", "source": "spotify", "weight": 1.0},
    ])

    assert len(ranked) == 2
    assert ranked[0].artist == "Daft Punk"
    assert set(ranked[0].sources) == {"listenbrainz", "lastfm"}
    assert ranked[0].score > ranked[1].score
