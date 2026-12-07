"""Flask API blueprint for integrated embedded Soulseek management."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from core.embedded_soulseek import get_embedded_soulseek_manager

bp = Blueprint("embedded_soulseek", __name__)


@bp.route("/api/embedded-soulseek/status", methods=["GET"])
def embedded_soulseek_status():
    return jsonify(get_embedded_soulseek_manager().get_status())


@bp.route("/api/embedded-soulseek/configure", methods=["POST"])
def embedded_soulseek_configure():
    data = request.get_json(silent=True) or {}
    mgr = get_embedded_soulseek_manager()
    status = mgr.configure(
        username=data.get("username"),
        password=data.get("password"),
        listen_port=data.get("listen_port"),
        share_library=data.get("share_library"),
        enabled=data.get("enabled"),
        auto_restart=data.get("auto_restart"),
    )
    return jsonify(status)


@bp.route("/api/embedded-soulseek/start", methods=["POST"])
def embedded_soulseek_start():
    return jsonify(get_embedded_soulseek_manager().start())


@bp.route("/api/embedded-soulseek/stop", methods=["POST"])
def embedded_soulseek_stop():
    return jsonify(get_embedded_soulseek_manager().stop())


@bp.route("/api/embedded-soulseek/restart", methods=["POST"])
def embedded_soulseek_restart():
    return jsonify(get_embedded_soulseek_manager().restart())
