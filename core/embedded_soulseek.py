"""Integrated embedded Soulseek (slskd) daemon lifecycle manager.

Runs slskd as a managed subprocess bound to loopback (127.0.0.1) so users
never need to deploy or configure a separate slskd container.
"""

from __future__ import annotations

import atexit
from collections import deque
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any, Deque, Dict, List, Optional

import requests
import yaml

from core.settings import config_manager
from utils.logging_config import get_logger

logger = get_logger("embedded_soulseek")

_MANAGER_LOCK = threading.Lock()
_MANAGER_INSTANCE: Optional["EmbeddedSoulseekManager"] = None
_SECRET_SCRUB_RE = re.compile(r"(password|api[_-]?key|token)\s*[:=]\s*\S+", re.IGNORECASE)


def find_slskd_binary() -> Optional[str]:
    """Locate the slskd executable on the host/container."""
    candidates = [
        os.environ.get("SLSKD_BINARY", "").strip(),
        "/usr/local/bin/slskd",
        "/opt/slskd/slskd",
        shutil.which("slskd") or "",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    return None


class EmbeddedSoulseekManager:
    """Manages the embedded slskd child process, config, and health."""

    def __init__(self, cfg_manager: Any = None):
        self._cfg = cfg_manager or config_manager
        self._lock = threading.RLock()
        self._process: Optional[subprocess.Popen] = None
        self._started_at: Optional[float] = None
        self._last_error: str = ""
        self._logs: Deque[str] = deque(maxlen=200)
        self._stop_requested = False
        self._watchdog_thread: Optional[threading.Thread] = None
        self._crash_times: Deque[float] = deque(maxlen=5)
        atexit.register(self.stop)

    def _embedded_cfg(self) -> Dict[str, Any]:
        cfg = self._cfg.get("soulseek.embedded", {}) or {}
        is_docker = os.path.exists("/.dockerenv") or os.environ.get("SOULSYNC_IN_DOCKER", "").lower() in ("1", "true", "yes")
        return {
            "enabled": bool(cfg.get("enabled", True)),
            "host": str(cfg.get("host") or "127.0.0.1"),
            "port": int(cfg.get("port") or 5030),
            "listen_port": int(cfg.get("listen_port") or 50300),
            "username": str(cfg.get("username") or os.environ.get("SLSKD_SLSK_USERNAME", "")),
            "password": str(cfg.get("password") or os.environ.get("SLSKD_SLSK_PASSWORD", "")),
            "share_library": bool(cfg.get("share_library", False)),
            "auto_restart": bool(cfg.get("auto_restart", True)),
            "app_dir": str(cfg.get("app_dir") or ("/app/data/slskd" if is_docker else "./data/slskd")),
        }

    def ensure_api_key(self) -> str:
        """Ensure a random 32-byte hex API key exists and is persisted."""
        key = str(self._cfg.get("soulseek.api_key") or "").strip()
        if not key or key == self._cfg.REDACTED_SENTINEL:
            key = secrets.token_hex(32)
            self._cfg.set("soulseek.api_key", key)
        return key

    def sync_soulseek_url(self) -> str:
        emb = self._embedded_cfg()
        url = f"http://{emb['host']}:{emb['port']}"
        if emb["enabled"]:
            self._cfg.set("soulseek.slskd_url", url)
        return url

    def write_slskd_config(self) -> Path:
        """Generate slskd.yml inside app_dir using PyYAML."""
        emb = self._embedded_cfg()
        api_key = self.ensure_api_key()
        self.sync_soulseek_url()

        app_dir = Path(emb["app_dir"]).resolve()
        app_dir.mkdir(parents=True, exist_ok=True)

        dl_path = Path(str(self._cfg.get("soulseek.download_path") or "./downloads")).resolve()
        incomplete_path = dl_path / ".incomplete"
        dl_path.mkdir(parents=True, exist_ok=True)
        incomplete_path.mkdir(parents=True, exist_ok=True)

        transfer_path = Path(str(self._cfg.get("soulseek.transfer_path") or "./Transfer")).resolve()
        shares_dirs = [str(transfer_path)] if emb["share_library"] else []

        slskd_config = {
            "remote_configuration": False,
            "directories": {
                "downloads": str(dl_path),
                "incomplete": str(incomplete_path),
            },
            "shares": {
                "directories": shares_dirs,
            },
            "soulseek": {
                "listen_port": emb["listen_port"],
            },
            "web": {
                "port": emb["port"],
                "ip_address": emb["host"],
                "authentication": {
                    "api_keys": {
                        "musicserver": {
                            "key": api_key,
                            "role": "readwrite",
                            "cidr": "127.0.0.1/32,::1/128",
                        }
                    }
                },
            },
        }

        cfg_file = app_dir / "slskd.yml"
        cfg_file.write_text(yaml.safe_dump(slskd_config, sort_keys=False), encoding="utf-8")
        return cfg_file

    def _append_log(self, line: str) -> None:
        cleaned = _SECRET_SCRUB_RE.sub(r"\1=***", line.rstrip("\r\n"))
        if cleaned:
            self._logs.append(cleaned)

    def _stream_output(self, proc: subprocess.Popen) -> None:
        if not proc.stdout:
            return
        try:
            for line in iter(proc.stdout.readline, ""):
                if not line:
                    break
                self._append_log(line)
        except Exception:
            pass

    def _watchdog_loop(self) -> None:
        backoff = 2.0
        while not self._stop_requested:
            time.sleep(2.0)
            with self._lock:
                proc = self._process
                emb = self._embedded_cfg()
                if self._stop_requested or not emb["enabled"] or not emb["auto_restart"]:
                    return
                if proc is None or proc.poll() is None:
                    continue
                rc = proc.returncode
                self._last_error = f"slskd exited unexpectedly with code {rc}"
                now = time.time()
                self._crash_times.append(now)
                recent_crashes = [t for t in self._crash_times if now - t <= 300]
                if len(recent_crashes) >= 5:
                    self._last_error = "slskd crashed 5 times in 5 minutes; auto-restart paused"
                    logger.error(self._last_error)
                    return

            logger.warning("%s; restarting in %.1fs", self._last_error, backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 30.0)
            if not self._stop_requested:
                self.start()

    def start(self) -> Dict[str, Any]:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return self.get_status()

            binary = find_slskd_binary()
            if not binary:
                self._last_error = "slskd binary not found (set SLSKD_BINARY or install /usr/local/bin/slskd)"
                return self.get_status()

            emb = self._embedded_cfg()
            cfg_file = self.write_slskd_config()
            env = os.environ.copy()
            env["SLSKD_NO_VERSION_CHECK"] = "true"
            if emb["username"]:
                env["SLSKD_SLSK_USERNAME"] = emb["username"]
            if emb["password"]:
                env["SLSKD_SLSK_PASSWORD"] = emb["password"]

            self._stop_requested = False
            self._last_error = ""
            try:
                self._process = subprocess.Popen(
                    [binary, "--app-dir", str(cfg_file.parent), "--config", str(cfg_file)],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                self._started_at = time.time()
                threading.Thread(
                    target=self._stream_output,
                    args=(self._process,),
                    daemon=True,
                    name="slskd-log-reader",
                ).start()
                if emb["auto_restart"] and (self._watchdog_thread is None or not self._watchdog_thread.is_alive()):
                    self._watchdog_thread = threading.Thread(
                        target=self._watchdog_loop,
                        daemon=True,
                        name="slskd-watchdog",
                    )
                    self._watchdog_thread.start()
            except Exception as exc:
                self._last_error = str(exc)
                self._process = None
                logger.error("Failed to start embedded slskd: %s", exc)

            return self.get_status()

    def start_if_enabled(self) -> Optional[Dict[str, Any]]:
        if self._embedded_cfg()["enabled"]:
            return self.start()
        return None

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._stop_requested = True
            proc = self._process
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._process = None
            self._started_at = None
            return self.get_status()

    def restart(self) -> Dict[str, Any]:
        self.stop()
        return self.start()

    def configure(
        self,
        *,
        username: Optional[str] = None,
        password: Optional[str] = None,
        listen_port: Optional[int] = None,
        share_library: Optional[bool] = None,
        enabled: Optional[bool] = None,
        auto_restart: Optional[bool] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            if username is not None:
                self._cfg.set("soulseek.embedded.username", str(username).strip())
            if password is not None and password != self._cfg.REDACTED_SENTINEL and password != "":
                self._cfg.set("soulseek.embedded.password", str(password))
            if listen_port is not None:
                self._cfg.set("soulseek.embedded.listen_port", int(listen_port))
            if share_library is not None:
                self._cfg.set("soulseek.embedded.share_library", bool(share_library))
            if enabled is not None:
                self._cfg.set("soulseek.embedded.enabled", bool(enabled))
            if auto_restart is not None:
                self._cfg.set("soulseek.embedded.auto_restart", bool(auto_restart))

            self.write_slskd_config()
            if self._embedded_cfg()["enabled"]:
                return self.restart()
            return self.stop()

    def get_status(self) -> Dict[str, Any]:
        emb = self._embedded_cfg()
        binary = find_slskd_binary()
        proc = self._process
        running = proc is not None and proc.poll() is None
        url = f"http://{emb['host']}:{emb['port']}"
        api_key = str(self._cfg.get("soulseek.api_key") or "")

        connected = False
        soulseek_logged_in = False
        if running and api_key:
            try:
                resp = requests.get(
                    f"{url}/api/v0/application",
                    headers={"X-API-Key": api_key},
                    timeout=2,
                )
                if resp.ok:
                    connected = True
                    payload = resp.json() if resp.content else {}
                    server_state = str((payload.get("server") or {}).get("state") or "")
                    soulseek_logged_in = "connected" in server_state.lower() or "loggedin" in server_state.lower()
            except Exception:
                connected = False

        uptime = int(time.time() - self._started_at) if (running and self._started_at) else 0
        return {
            "enabled": emb["enabled"],
            "binary_found": bool(binary),
            "binary_path": binary or "",
            "running": running,
            "pid": proc.pid if running and proc else None,
            "slskd_url": url,
            "port": emb["port"],
            "listen_port": emb["listen_port"],
            "username": emb["username"],
            "has_password": bool(emb["password"]),
            "has_api_key": bool(api_key),
            "share_library": emb["share_library"],
            "auto_restart": emb["auto_restart"],
            "connected": connected,
            "soulseek_logged_in": soulseek_logged_in,
            "uptime_seconds": uptime,
            "last_error": self._last_error,
            "logs_tail": list(self._logs)[-50:],
        }


def get_embedded_soulseek_manager() -> EmbeddedSoulseekManager:
    global _MANAGER_INSTANCE
    with _MANAGER_LOCK:
        if _MANAGER_INSTANCE is None:
            _MANAGER_INSTANCE = EmbeddedSoulseekManager(config_manager)
        return _MANAGER_INSTANCE
