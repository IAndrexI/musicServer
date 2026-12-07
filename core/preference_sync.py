"""Unified 4-source music preference sync (ListenBrainz, Last.fm, YouTube, Spotify)
and auto-queueing to the integrated Soulseek download pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import unicodedata

import requests

from core.settings import config_manager
from utils.logging_config import get_logger

logger = get_logger("preference_sync")

_ENGINE_LOCK = threading.Lock()
_ENGINE_INSTANCE: Optional["PreferenceSyncEngine"] = None

_PAREN_NOISE_RE = re.compile(
    r"\s*[\(\[](?:official\s*(?:music\s*)?video|lyric\s*video|lyrics|audio|hd|4k|remaster(?:ed)?(?:\s*\d{4})?|explicit|clean)[\)\]]",
    re.IGNORECASE,
)
_PUNCT_RE = re.compile(r"[^\w\s]")
_SPACE_RE = re.compile(r"\s+")


def normalize_key(artist: str, title: str) -> str:
    """Normalize (artist, title) into a deterministic deduplication key."""
    def _clean(text: str) -> str:
        t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
        t = _PAREN_NOISE_RE.sub("", t)
        t = _PUNCT_RE.sub(" ", t.casefold())
        return _SPACE_RE.sub(" ", t).strip()

    return f"{_clean(artist)}::{_clean(title)}"


def _split_youtube_title(raw_title: str, uploader: str = "") -> tuple[str, str]:
    cleaned = _PAREN_NOISE_RE.sub("", raw_title or "").strip()
    if " - " in cleaned:
        parts = cleaned.split(" - ", 1)
        return parts[0].strip(), parts[1].strip()
    return (uploader or "Unknown Artist").strip(), cleaned or "Unknown Track"


@dataclass
class PreferenceTrack:
    artist: str
    title: str
    album: str = ""
    year: str = ""
    isrc: str = ""
    sources: List[str] = field(default_factory=list)
    score: float = 0.0
    status: str = "missing"  # in_library | queued | missing

    @property
    def key(self) -> str:
        return normalize_key(self.artist, self.title)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "artist": self.artist,
            "title": self.title,
            "album": self.album,
            "year": self.year,
            "isrc": self.isrc,
            "sources": list(self.sources),
            "score": round(self.score, 2),
            "status": self.status,
        }


class PreferenceSyncEngine:
    """Pulls taste signals from ListenBrainz, Last.fm, YouTube, and Spotify."""

    def __init__(self, cfg_manager: Any = None, db_path: Optional[str] = None):
        self._cfg = cfg_manager or config_manager
        self._db_path = str(db_path or self._cfg.database_path)
        self._lock = threading.RLock()
        self._scheduler_thread: Optional[threading.Thread] = None
        self._stop_scheduler = False
        self._ensure_tables()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _ensure_tables(self) -> None:
        from pathlib import Path

        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preference_sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at INTEGER NOT NULL,
                    finished_at INTEGER,
                    sources_json TEXT NOT NULL,
                    total_tracks INTEGER DEFAULT 0,
                    in_library_count INTEGER DEFAULT 0,
                    queued_count INTEGER DEFAULT 0,
                    missing_count INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'ok',
                    error TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preference_tracks (
                    track_key TEXT PRIMARY KEY,
                    artist TEXT NOT NULL,
                    title TEXT NOT NULL,
                    album TEXT DEFAULT '',
                    year TEXT DEFAULT '',
                    isrc TEXT DEFAULT '',
                    sources_json TEXT NOT NULL,
                    score REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'missing',
                    updated_at INTEGER NOT NULL
                )
                """
            )

    def _pull_listenbrainz(self) -> List[Dict[str, Any]]:
        username = str(self._cfg.get("listenbrainz.username") or "").strip()
        if not username:
            return []
        token = str(self._cfg.get("listenbrainz.token") or "").strip()
        headers = {"Authorization": f"Token {token}"} if token else {}
        base = "https://api.listenbrainz.org/1"
        results: List[Dict[str, Any]] = []

        # 1. Recent listens
        try:
            r = requests.get(f"{base}/user/{username}/listens?count=100", headers=headers, timeout=15)
            if r.ok:
                for item in (r.json().get("payload") or {}).get("listens") or []:
                    meta = item.get("track_metadata") or {}
                    artist = str(meta.get("artist_name") or "").strip()
                    title = str(meta.get("track_name") or "").strip()
                    if artist and title:
                        results.append({
                            "artist": artist,
                            "title": title,
                            "album": str(meta.get("release_name") or "").strip(),
                            "source": "listenbrainz",
                            "weight": 1.0,
                        })
        except Exception as exc:
            logger.warning("ListenBrainz listens pull failed: %s", exc)

        # 2. Loved feedback
        try:
            r = requests.get(f"{base}/feedback/user/{username}/get-feedback?score=1&count=100", headers=headers, timeout=15)
            if r.ok:
                for item in r.json().get("feedback") or []:
                    meta = item.get("track_metadata") or {}
                    artist = str(meta.get("artist_name") or "").strip()
                    title = str(meta.get("track_name") or "").strip()
                    if artist and title:
                        results.append({
                            "artist": artist,
                            "title": title,
                            "album": str(meta.get("release_name") or "").strip(),
                            "source": "listenbrainz",
                            "weight": 3.0,
                        })
        except Exception as exc:
            logger.warning("ListenBrainz feedback pull failed: %s", exc)

        # 3. Created-for playlists (Weekly Exploration / Weekly Jams)
        try:
            r = requests.get(f"{base}/user/{username}/playlists/createdfor?count=5", headers=headers, timeout=15)
            if r.ok:
                for pl_wrap in r.json().get("playlists") or []:
                    pl = pl_wrap.get("playlist") or {}
                    for tr in pl.get("track") or []:
                        artist = str(tr.get("creator") or "").strip()
                        title = str(tr.get("title") or "").strip()
                        if artist and title:
                            results.append({
                                "artist": artist,
                                "title": title,
                                "album": str(tr.get("album") or "").strip(),
                                "source": "listenbrainz",
                                "weight": 1.5,
                            })
        except Exception as exc:
            logger.debug("ListenBrainz createdfor pull skipped: %s", exc)

        return results

    def _pull_lastfm(self) -> List[Dict[str, Any]]:
        username = str(self._cfg.get("lastfm.username") or "").strip()
        api_key = str(self._cfg.get("lastfm.api_key") or "").strip()
        if not username or not api_key:
            return []

        base = "https://ws.audioscrobbler.com/2.0/"
        period = str(self._cfg.get("preference_sync.lastfm_period") or "3month")
        results: List[Dict[str, Any]] = []

        calls = [
            ("user.getLovedTracks", "lovedtracks", 3.0, {}),
            ("user.getTopTracks", "toptracks", 2.0, {"period": period}),
            ("user.getRecentTracks", "recenttracks", 1.0, {}),
        ]
        for method, root_key, weight, extra in calls:
            try:
                params = {
                    "method": method,
                    "user": username,
                    "api_key": api_key,
                    "format": "json",
                    "limit": 100,
                    **extra,
                }
                r = requests.get(base, params=params, timeout=15)
                if not r.ok:
                    continue
                tracks = (r.json().get(root_key) or {}).get("track") or []
                for tr in tracks:
                    artist_obj = tr.get("artist")
                    artist = artist_obj.get("#text") or artist_obj.get("name") if isinstance(artist_obj, dict) else str(artist_obj or "")
                    title = str(tr.get("name") or "").strip()
                    album_obj = tr.get("album")
                    album = album_obj.get("#text") if isinstance(album_obj, dict) else ""
                    if artist and title:
                        results.append({
                            "artist": str(artist).strip(),
                            "title": title,
                            "album": str(album or "").strip(),
                            "source": "lastfm",
                            "weight": weight,
                        })
            except Exception as exc:
                logger.warning("Last.fm %s pull failed: %s", method, exc)

        return results

    def _pull_youtube(self) -> List[Dict[str, Any]]:
        urls = self._cfg.get("preference_sync.youtube.playlist_urls", []) or []
        if not urls:
            return []

        results: List[Dict[str, Any]] = []
        try:
            import yt_dlp  # type: ignore

            ydl_opts = {"quiet": True, "extract_flat": True, "skip_download": True, "ignoreerrors": True}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                for url in urls:
                    if not url:
                        continue
                    info = ydl.extract_info(str(url).strip(), download=False)
                    if not info:
                        continue
                    for entry in info.get("entries") or []:
                        if not entry:
                            continue
                        artist, title = _split_youtube_title(
                            str(entry.get("title") or ""),
                            str(entry.get("uploader") or entry.get("channel") or ""),
                        )
                        if artist and title:
                            results.append({
                                "artist": artist,
                                "title": title,
                                "album": "",
                                "source": "youtube",
                                "weight": 2.0,
                            })
        except Exception as exc:
            logger.warning("YouTube playlist pull failed: %s", exc)
        return results

    def _pull_spotify(self) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        urls = self._cfg.get("preference_sync.spotify.playlist_urls", []) or []

        # 1. Public playlist URLs (works even without Spotify API credentials)
        if urls:
            try:
                from core.spotify_public_api import SpotifyPublicAPI  # type: ignore

                pub = SpotifyPublicAPI()
                for url in urls:
                    if not url:
                        continue
                    tracks = pub.get_playlist_tracks(str(url).strip()) if hasattr(pub, "get_playlist_tracks") else []
                    for tr in tracks or []:
                        artist = str(tr.get("artist") or "").strip()
                        title = str(tr.get("title") or tr.get("name") or "").strip()
                        if artist and title:
                            results.append({
                                "artist": artist,
                                "title": title,
                                "album": str(tr.get("album") or "").strip(),
                                "source": "spotify",
                                "weight": 2.0,
                            })
            except Exception as exc:
                logger.debug("Spotify public playlist pull skipped: %s", exc)

        # 2. Authenticated Spotify client if configured
        client_id = str(self._cfg.get("spotify.client_id") or "").strip()
        client_secret = str(self._cfg.get("spotify.client_secret") or "").strip()
        if client_id and client_secret:
            try:
                from core.spotify_client import SpotifyClient  # type: ignore

                sp = SpotifyClient()
                if hasattr(sp, "get_saved_tracks"):
                    for tr in sp.get_saved_tracks(limit=50) or []:
                        artist = str(tr.get("artist") or "").strip()
                        title = str(tr.get("title") or tr.get("name") or "").strip()
                        if artist and title:
                            results.append({
                                "artist": artist,
                                "title": title,
                                "album": str(tr.get("album") or "").strip(),
                                "source": "spotify",
                                "weight": 3.0,
                            })
            except Exception as exc:
                logger.debug("Spotify authenticated pull skipped: %s", exc)

        return results

    def aggregate_preferences(self, raw_items: List[Dict[str, Any]]) -> List[PreferenceTrack]:
        """Deduplicate and rank preference tracks across all 4 sources."""
        merged: Dict[str, PreferenceTrack] = {}
        for item in raw_items:
            artist = str(item.get("artist") or "").strip()
            title = str(item.get("title") or "").strip()
            if not artist or not title:
                continue
            key = normalize_key(artist, title)
            src = str(item.get("source") or "").strip()
            weight = float(item.get("weight") or 1.0)
            if key not in merged:
                merged[key] = PreferenceTrack(
                    artist=artist,
                    title=title,
                    album=str(item.get("album") or "").strip(),
                    year=str(item.get("year") or "").strip(),
                    isrc=str(item.get("isrc") or "").strip(),
                    sources=[src] if src else [],
                    score=weight,
                )
            else:
                existing = merged[key]
                if src and src not in existing.sources:
                    existing.sources.append(src)
                    existing.score += 1.5  # multi-source corroboration bonus
                existing.score += weight * 0.5
                if not existing.album and item.get("album"):
                    existing.album = str(item["album"]).strip()

        return sorted(merged.values(), key=lambda t: (-t.score, t.artist.casefold(), t.title.casefold()))

    def _is_in_library(self, track: PreferenceTrack) -> bool:
        try:
            with self._connect() as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                if "tracks" in tables:
                    row = conn.execute(
                        "SELECT 1 FROM tracks WHERE lower(title) = lower(?) LIMIT 1",
                        (track.title,),
                    ).fetchone()
                    if row:
                        return True
        except Exception:
            pass
        return False

    def _queue_to_soulseek(self, track: PreferenceTrack) -> bool:
        try:
            from database.music_database import MusicDatabase  # type: ignore

            db = MusicDatabase(self._db_path)
            if hasattr(db, "add_to_wishlist"):
                db.add_to_wishlist(
                    track_name=track.title,
                    artist_name=track.artist,
                    album_name=track.album or track.title,
                    source="preference_sync",
                )
                return True
        except Exception as exc:
            logger.debug("Wishlist queue fallback for %s - %s: %s", track.artist, track.title, exc)
        return False

    def sync_all(
        self,
        *,
        sources: Optional[List[str]] = None,
        dry_run: bool = False,
        on_complete: Optional[Callable[[], None]] = None,
    ) -> Dict[str, Any]:
        started = int(time.time())
        enabled_sources = sources or ["listenbrainz", "lastfm", "youtube", "spotify"]
        pullers = {
            "listenbrainz": self._pull_listenbrainz,
            "lastfm": self._pull_lastfm,
            "youtube": self._pull_youtube,
            "spotify": self._pull_spotify,
        }

        raw: List[Dict[str, Any]] = []
        source_counts: Dict[str, int] = {}
        for src in enabled_sources:
            fn = pullers.get(src)
            if not fn:
                continue
            items = fn()
            source_counts[src] = len(items)
            raw.extend(items)

        ranked = self.aggregate_preferences(raw)
        auto_download = bool(self._cfg.get("preference_sync.auto_download", True))
        max_dl = int(self._cfg.get("preference_sync.max_downloads_per_run", 25))

        in_library_count = 0
        queued_count = 0
        missing_count = 0

        for tr in ranked:
            if self._is_in_library(tr):
                tr.status = "in_library"
                in_library_count += 1
            elif not dry_run and auto_download and queued_count < max_dl:
                if self._queue_to_soulseek(tr):
                    tr.status = "queued"
                    queued_count += 1
                else:
                    tr.status = "missing"
                    missing_count += 1
            else:
                tr.status = "missing"
                missing_count += 1

        now = int(time.time())
        if not dry_run:
            with self._connect() as conn:
                for tr in ranked:
                    conn.execute(
                        """
                        INSERT INTO preference_tracks
                            (track_key, artist, title, album, year, isrc, sources_json, score, status, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(track_key) DO UPDATE SET
                            sources_json = excluded.sources_json,
                            score = excluded.score,
                            status = excluded.status,
                            updated_at = excluded.updated_at
                        """,
                        (
                            tr.key,
                            tr.artist,
                            tr.title,
                            tr.album,
                            tr.year,
                            tr.isrc,
                            json.dumps(tr.sources),
                            tr.score,
                            tr.status,
                            now,
                        ),
                    )
                conn.execute(
                    """
                    INSERT INTO preference_sync_runs
                        (started_at, finished_at, sources_json, total_tracks, in_library_count, queued_count, missing_count, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'ok')
                    """,
                    (started, now, json.dumps(source_counts), len(ranked), in_library_count, queued_count, missing_count),
                )
            if on_complete:
                try:
                    on_complete()
                except Exception as exc:
                    logger.warning("Post-sync callback failed: %s", exc)

        return {
            "dry_run": dry_run,
            "sources": source_counts,
            "total_tracks": len(ranked),
            "in_library_count": in_library_count,
            "queued_count": queued_count,
            "missing_count": missing_count,
            "tracks": [t.to_dict() for t in ranked[:100]],
        }

    def get_tracks(self, limit: int = 100, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if status_filter:
                rows = conn.execute(
                    "SELECT * FROM preference_tracks WHERE status = ? ORDER BY score DESC LIMIT ?",
                    (status_filter, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM preference_tracks ORDER BY score DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {
                "key": r["track_key"],
                "artist": r["artist"],
                "title": r["title"],
                "album": r["album"],
                "year": r["year"],
                "isrc": r["isrc"],
                "sources": json.loads(r["sources_json"] or "[]"),
                "score": r["score"],
                "status": r["status"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def get_status(self) -> Dict[str, Any]:
        with self._connect() as conn:
            last_run = conn.execute(
                "SELECT * FROM preference_sync_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            total_saved = conn.execute("SELECT COUNT(*) FROM preference_tracks").fetchone()[0]

        return {
            "sources_configured": {
                "listenbrainz": bool(self._cfg.get("listenbrainz.username")),
                "lastfm": bool(self._cfg.get("lastfm.username") and self._cfg.get("lastfm.api_key")),
                "youtube": bool(self._cfg.get("preference_sync.youtube.playlist_urls")),
                "spotify": bool(
                    self._cfg.get("preference_sync.spotify.playlist_urls")
                    or (self._cfg.get("spotify.client_id") and self._cfg.get("spotify.client_secret"))
                ),
            },
            "config": {
                "listenbrainz_username": str(self._cfg.get("listenbrainz.username") or ""),
                "lastfm_username": str(self._cfg.get("lastfm.username") or ""),
                "youtube_playlists": self._cfg.get("preference_sync.youtube.playlist_urls", []) or [],
                "spotify_playlists": self._cfg.get("preference_sync.spotify.playlist_urls", []) or [],
                "auto_download": bool(self._cfg.get("preference_sync.auto_download", True)),
                "max_downloads_per_run": int(self._cfg.get("preference_sync.max_downloads_per_run", 25)),
                "interval_hours": int(self._cfg.get("preference_sync.interval_hours", 6)),
                "schedule_enabled": bool(self._cfg.get("preference_sync.schedule_enabled", True)),
            },
            "total_saved_tracks": total_saved,
            "last_run": dict(last_run) if last_run else None,
        }

    def start_scheduler(self) -> None:
        with self._lock:
            if self._scheduler_thread and self._scheduler_thread.is_alive():
                return
            self._stop_scheduler = False

            def _loop():
                while not self._stop_scheduler:
                    interval_h = max(1, int(self._cfg.get("preference_sync.interval_hours", 6)))
                    time.sleep(interval_h * 3600)
                    if self._stop_scheduler:
                        return
                    if self._cfg.get("preference_sync.schedule_enabled", True):
                        try:
                            self.sync_all(dry_run=False)
                        except Exception as exc:
                            logger.warning("Scheduled preference sync failed: %s", exc)

            self._scheduler_thread = threading.Thread(target=_loop, daemon=True, name="preference-sync-scheduler")
            self._scheduler_thread.start()


def get_preference_sync_engine() -> PreferenceSyncEngine:
    global _ENGINE_INSTANCE
    with _ENGINE_LOCK:
        if _ENGINE_INSTANCE is None:
            _ENGINE_INSTANCE = PreferenceSyncEngine(config_manager)
        return _ENGINE_INSTANCE
