"""Flask API blueprint for Jellyfin path formatting & library reorganization."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from core.jellyfin_paths import (
    JELLYFIN_PRESETS,
    get_preset_examples,
    reorganize_library_for_jellyfin,
    scan_library_compliance,
)
from core.settings import config_manager

bp = Blueprint("jellyfin_paths", __name__)


def _library_root() -> str:
    return (
        config_manager.get("soulseek.transfer_path")
        or config_manager.get("jellyfin.music_path")
        or "./Transfer"
    )


def _active_preset() -> str:
    preset = config_manager.get("jellyfin_paths.preset", "jellyfin_standard")
    return preset if preset in JELLYFIN_PRESETS else "jellyfin_standard"


@bp.route("/api/jellyfin-paths/config", methods=["GET"])
def get_jellyfin_paths_config():
    preset = _active_preset()
    return jsonify({
        "preset": preset,
        "presets": {k: v["label"] for k, v in JELLYFIN_PRESETS.items()},
        "library_root": _library_root(),
        "templates": config_manager.get("file_organization.templates", {}),
        "examples": get_preset_examples(preset),
    })


@bp.route("/api/jellyfin-paths/config", methods=["POST"])
def update_jellyfin_paths_config():
    data = request.get_json(silent=True) or {}
    preset = str(data.get("preset") or _active_preset())
    if preset not in JELLYFIN_PRESETS:
        return jsonify({"error": f"Unknown preset: {preset}"}), 400

    config_manager.set("jellyfin_paths.preset", preset)
    tpl = JELLYFIN_PRESETS[preset]
    for key in ("album_path", "single_path", "compilation_path", "playlist_path"):
        config_manager.set(f"file_organization.templates.{key}", tpl[key])

    if data.get("library_root"):
        config_manager.set("soulseek.transfer_path", str(data["library_root"]).strip())

    return jsonify({
        "status": "ok",
        "preset": preset,
        "library_root": _library_root(),
        "examples": get_preset_examples(preset),
    })


@bp.route("/api/jellyfin-paths/preview", methods=["POST"])
def preview_jellyfin_paths():
    data = request.get_json(silent=True) or {}
    preset = str(data.get("preset") or _active_preset())
    root = str(data.get("library_root") or _library_root())
    return jsonify(scan_library_compliance(root, preset=preset))


@bp.route("/api/jellyfin-paths/apply", methods=["POST"])
def apply_jellyfin_paths():
    data = request.get_json(silent=True) or {}
    preset = str(data.get("preset") or _active_preset())
    root = str(data.get("library_root") or _library_root())
    extract_covers = bool(data.get("extract_covers", True))

    jf_client = None
    try:
        from core.jellyfin_client import JellyfinClient  # type: ignore

        jf_url = config_manager.get("jellyfin.base_url")
        jf_key = config_manager.get("jellyfin.api_key")
        if jf_url and jf_key:
            jf_client = JellyfinClient(jf_url, jf_key)
    except Exception:
        jf_client = None

    result = reorganize_library_for_jellyfin(
        library_root=root,
        preset=preset,
        dry_run=False,
        extract_covers=extract_covers,
        jellyfin_client=jf_client,
    )
    return jsonify(result)
