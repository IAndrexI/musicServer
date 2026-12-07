"""Flask API blueprint for 4-source music preference sync."""

from __future__ import annotations

import threading

from flask import Blueprint, jsonify, request

from core.preference_sync import get_preference_sync_engine
from core.settings import config_manager

bp = Blueprint("preference_sync", __name__)


@bp.route("/api/preferences/status", methods=["GET"])
def preferences_status():
    return jsonify(get_preference_sync_engine().get_status())


@bp.route("/api/preferences/config", methods=["POST"])
def preferences_config():
    data = request.get_json(silent=True) or {}
    if "listenbrainz_username" in data:
        config_manager.set("listenbrainz.username", str(data["listenbrainz_username"]).strip())
    if "listenbrainz_token" in data and data["listenbrainz_token"]:
        config_manager.set("listenbrainz.token", str(data["listenbrainz_token"]).strip())
    if "lastfm_username" in data:
        config_manager.set("lastfm.username", str(data["lastfm_username"]).strip())
    if "lastfm_api_key" in data and data["lastfm_api_key"]:
        config_manager.set("lastfm.api_key", str(data["lastfm_api_key"]).strip())
    if "youtube_playlists" in data:
        config_manager.set("preference_sync.youtube.playlist_urls", list(data["youtube_playlists"] or []))
    if "spotify_playlists" in data:
        config_manager.set("preference_sync.spotify.playlist_urls", list(data["spotify_playlists"] or []))
    if "auto_download" in data:
        config_manager.set("preference_sync.auto_download", bool(data["auto_download"]))
    if "max_downloads_per_run" in data:
        config_manager.set("preference_sync.max_downloads_per_run", int(data["max_downloads_per_run"]))
    if "interval_hours" in data:
        config_manager.set("preference_sync.interval_hours", int(data["interval_hours"]))
    if "schedule_enabled" in data:
        config_manager.set("preference_sync.schedule_enabled", bool(data["schedule_enabled"]))

    return jsonify(get_preference_sync_engine().get_status())


@bp.route("/api/preferences/sync", methods=["POST"])
def preferences_sync():
    data = request.get_json(silent=True) or {}
    dry_run = bool(data.get("dry_run", False))
    sources = data.get("sources")
    run_async = bool(data.get("async", False))
    engine = get_preference_sync_engine()

    if run_async:
        threading.Thread(
            target=engine.sync_all,
            kwargs={"sources": sources, "dry_run": dry_run},
            daemon=True,
        ).start()
        return jsonify({"status": "started", "async": True})

    return jsonify(engine.sync_all(sources=sources, dry_run=dry_run))


@bp.route("/api/preferences/tracks", methods=["GET"])
def preferences_tracks():
    limit = min(500, max(1, int(request.args.get("limit", 100))))
    status_filter = request.args.get("status")
    tracks = get_preference_sync_engine().get_tracks(limit=limit, status_filter=status_filter)
    return jsonify({"tracks": tracks, "count": len(tracks)})
