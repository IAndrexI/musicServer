"""Flask API blueprint for Symfonium & Samsung Galaxy Watch auto-link."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from core.settings import config_manager
from core.symfonium_watch import get_symfonium_watch_manager

bp = Blueprint("symfonium_watch", __name__)


@bp.route("/api/symfonium/status", methods=["GET"])
def symfonium_status():
    return jsonify(get_symfonium_watch_manager().get_connection_info())


@bp.route("/api/symfonium/config", methods=["POST"])
def symfonium_config():
    data = request.get_json(silent=True) or {}
    for key in ("playlist_name", "max_tracks", "max_size_mb", "target_bitrate_kbps", "public_jellyfin_url", "public_subsonic_url"):
        if key in data:
            config_manager.set(f"symfonium_watch.{key}", data[key])
    return jsonify(get_symfonium_watch_manager().get_connection_info())


@bp.route("/api/symfonium/sync-playlist", methods=["POST"])
def symfonium_sync_playlist():
    data = request.get_json(silent=True) or {}
    dry_run = bool(data.get("dry_run", False))
    return jsonify(get_symfonium_watch_manager().build_watch_playlist(dry_run=dry_run))


@bp.route("/api/symfonium/jellyfin-quick-connect", methods=["POST"])
def symfonium_quick_connect():
    return jsonify(get_symfonium_watch_manager().initiate_jellyfin_quick_connect())
