"""Jellyfin-compliant music path formatter, cover art extractor, and library organizer."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.logging_config import get_logger

logger = get_logger("jellyfin_paths")

AUDIO_EXTENSIONS = frozenset({".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".wma", ".alac", ".aiff"})

JELLYFIN_PRESETS: Dict[str, Dict[str, str]] = {
    "jellyfin_standard": {
        "label": "Jellyfin Standard (Album Artist / Album (Year) / Track - Title)",
        "album_path": "$albumartist/$album ($year)/$track - $title",
        "single_path": "$artist/$title ($year)/$track - $title",
        "compilation_path": "Various Artists/$album ($year)/$track - $artist - $title",
        "playlist_path": "Playlists/$playlist/$artist - $title",
    },
    "jellyfin_year_first": {
        "label": "Jellyfin Year-First (Album Artist / Year - Album / Track - Title)",
        "album_path": "$albumartist/$year - $album/$track - $title",
        "single_path": "$artist/$year - $title/$track - $title",
        "compilation_path": "Various Artists/$year - $album/$track - $artist - $title",
        "playlist_path": "Playlists/$playlist/$artist - $title",
    },
}

_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MULTI_SPACE_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_TRACK_NUM_RE = re.compile(r"^(\d+)")


def sanitize_jellyfin_segment(value: Any, fallback: str = "Unknown") -> str:
    """Sanitize a single path segment for Jellyfin, Linux, SMB, ZFS, and Windows."""
    text = str(value or "").strip()
    text = _INVALID_CHARS_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text).strip(" .")
    if not text or text in {".", ".."}:
        return fallback
    if len(text) > 180:
        text = text[:180].rstrip(" .")
    return text or fallback


def _parse_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    text = str(value).strip()
    if "/" in text:
        text = text.split("/", 1)[0].strip()
    m = _TRACK_NUM_RE.match(text)
    if not m:
        return default
    try:
        return int(m.group(1))
    except ValueError:
        return default


def _parse_year(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
    m = _YEAR_RE.search(str(value))
    return m.group(1) if m else ""


def format_jellyfin_relative_path(
    metadata: Dict[str, Any],
    preset: str = "jellyfin_standard",
    extension: str = ".flac",
) -> str:
    """Format a relative path inside the Jellyfin music root.

    Follows Jellyfin's official music library structure:
      Album Artist/Album (Year)/[Disc N/]01 - Title.ext
    """
    if preset not in JELLYFIN_PRESETS:
        preset = "jellyfin_standard"

    ext = extension if extension.startswith(".") else f".{extension}"
    ext = ext.lower()

    is_compilation = bool(metadata.get("is_compilation", False))
    artist = sanitize_jellyfin_segment(metadata.get("artist"), "Unknown Artist")
    album_artist_raw = metadata.get("album_artist") or metadata.get("albumartist") or artist
    album_artist = "Various Artists" if is_compilation else sanitize_jellyfin_segment(album_artist_raw, artist)
    title = sanitize_jellyfin_segment(metadata.get("title"), "Unknown Track")
    album_raw = metadata.get("album") or title
    album = sanitize_jellyfin_segment(album_raw, title)
    year = _parse_year(metadata.get("year") or metadata.get("date"))

    track_num = _parse_int(metadata.get("track_number") or metadata.get("track"), 0)
    disc_num = _parse_int(metadata.get("disc_number") or metadata.get("disc"), 1)
    total_discs = _parse_int(metadata.get("total_discs"), 1)

    if year:
        album_folder = f"{year} - {album}" if preset == "jellyfin_year_first" else f"{album} ({year})"
    else:
        album_folder = album

    track_prefix = f"{track_num:02d} - " if track_num > 0 else ""
    if is_compilation and album_artist == "Various Artists" and artist and artist != "Unknown Artist":
        filename = f"{track_prefix}{artist} - {title}{ext}"
    else:
        filename = f"{track_prefix}{title}{ext}"

    parts: List[str] = [album_artist, album_folder]
    if total_discs > 1 or disc_num > 1:
        parts.append(f"Disc {max(disc_num, 1)}")
    parts.append(filename)
    return "/".join(parts)


def read_audio_metadata(file_path: str) -> Dict[str, Any]:
    """Read embedded audio tags via mutagen, falling back to path/filename."""
    p = Path(file_path)
    meta: Dict[str, Any] = {
        "artist": p.parent.parent.name if p.parent.parent.name else "Unknown Artist",
        "album_artist": "",
        "album": p.parent.name if p.parent.name else "Unknown Album",
        "title": p.stem,
        "year": "",
        "track_number": 0,
        "disc_number": 1,
        "total_discs": 1,
        "is_compilation": False,
    }
    try:
        from mutagen import File as MutagenFile  # type: ignore

        audio = MutagenFile(str(p), easy=True)
        if audio and audio.tags:
            tags = audio.tags

            def _first(key: str) -> str:
                val = tags.get(key)
                if isinstance(val, (list, tuple)) and val:
                    return str(val[0]).strip()
                return str(val).strip() if val else ""

            if _first("artist"):
                meta["artist"] = _first("artist")
            if _first("albumartist"):
                meta["album_artist"] = _first("albumartist")
            if _first("album"):
                meta["album"] = _first("album")
            if _first("title"):
                meta["title"] = _first("title")
            meta["year"] = _parse_year(_first("date") or _first("year") or _first("originaldate"))
            meta["track_number"] = _parse_int(_first("tracknumber"), 0)
            disc_raw = _first("discnumber")
            if "/" in disc_raw:
                d_parts = disc_raw.split("/", 1)
                meta["disc_number"] = _parse_int(d_parts[0], 1)
                meta["total_discs"] = max(_parse_int(d_parts[1], 1), meta["disc_number"])
            else:
                meta["disc_number"] = _parse_int(disc_raw, 1)
            comp = _first("compilation")
            if comp in {"1", "true", "True"} or meta["album_artist"].lower() == "various artists":
                meta["is_compilation"] = True
    except Exception as exc:
        logger.debug("mutagen read fallback for %s: %s", file_path, exc)

    if not meta["album_artist"]:
        meta["album_artist"] = meta["artist"]
    return meta


def extract_album_cover_art(audio_path: str, album_dir: str) -> Optional[str]:
    """Extract embedded cover art to cover.jpg in album_dir if none exists."""
    album_path = Path(album_dir)
    for existing in ("cover.jpg", "cover.png", "folder.jpg", "folder.png"):
        if (album_path / existing).exists():
            return str(album_path / existing)

    try:
        from mutagen import File as MutagenFile  # type: ignore

        audio = MutagenFile(str(audio_path))
        if not audio:
            return None

        img_bytes: Optional[bytes] = None
        # FLAC
        if hasattr(audio, "pictures") and audio.pictures:
            img_bytes = audio.pictures[0].data
        # ID3 (MP3 / AIFF)
        elif audio.tags and hasattr(audio.tags, "getall"):
            apics = audio.tags.getall("APIC")
            if apics:
                img_bytes = apics[0].data
        # MP4 / M4A
        elif audio.tags and "covr" in audio.tags and audio.tags["covr"]:
            img_bytes = bytes(audio.tags["covr"][0])

        if img_bytes:
            album_path.mkdir(parents=True, exist_ok=True)
            out_file = album_path / "cover.jpg"
            out_file.write_bytes(img_bytes)
            return str(out_file)
    except Exception as exc:
        logger.debug("cover art extraction skipped for %s: %s", audio_path, exc)
    return None


def _unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    idx = 2
    while True:
        candidate = dest.with_name(f"{stem} ({idx}){suffix}")
        if not candidate.exists():
            return candidate
        idx += 1


def scan_library_compliance(library_root: str, preset: str = "jellyfin_standard") -> Dict[str, Any]:
    """Scan library_root and return a dry-run compliance report without moving files."""
    return reorganize_library_for_jellyfin(
        library_root=library_root,
        preset=preset,
        dry_run=True,
        extract_covers=False,
        jellyfin_client=None,
    )


def reorganize_library_for_jellyfin(
    library_root: str,
    preset: str = "jellyfin_standard",
    dry_run: bool = True,
    extract_covers: bool = True,
    jellyfin_client: Any = None,
) -> Dict[str, Any]:
    """Reorganize audio files under library_root into Jellyfin-compliant paths."""
    root = Path(library_root).resolve()
    if not root.exists():
        return {
            "library_root": str(root),
            "preset": preset,
            "dry_run": dry_run,
            "total_files": 0,
            "compliant_count": 0,
            "needs_move_count": 0,
            "moved_count": 0,
            "covers_extracted": 0,
            "jellyfin_scan_triggered": False,
            "moves": [],
            "errors": [f"Library root does not exist: {root}"],
        }

    audio_files = sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS
    )

    moves: List[Dict[str, str]] = []
    errors: List[str] = []
    compliant_count = 0
    moved_count = 0
    covers_extracted = 0
    touched_album_dirs: set[Path] = set()

    for src in audio_files:
        rel_src = src.relative_to(root).as_posix()
        meta = read_audio_metadata(str(src))
        rel_dst = format_jellyfin_relative_path(meta, preset=preset, extension=src.suffix.lower())
        if rel_src == rel_dst:
            compliant_count += 1
            if not dry_run and extract_covers and src.parent not in touched_album_dirs:
                touched_album_dirs.add(src.parent)
                if extract_album_cover_art(str(src), str(src.parent)):
                    covers_extracted += 1
            continue

        dst = root / rel_dst
        moves.append({"from": rel_src, "to": rel_dst})

        if not dry_run:
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                final_dst = _unique_destination(dst)
                shutil.move(str(src), str(final_dst))
                moved_count += 1
                if extract_covers and final_dst.parent not in touched_album_dirs:
                    touched_album_dirs.add(final_dst.parent)
                    if extract_album_cover_art(str(final_dst), str(final_dst.parent)):
                        covers_extracted += 1
            except Exception as exc:
                errors.append(f"{rel_src}: {exc}")

    if not dry_run and moved_count > 0:
        for dir_path in sorted((d for d in root.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
            try:
                if not any(dir_path.iterdir()):
                    dir_path.rmdir()
            except OSError:
                pass

    jellyfin_scan_triggered = False
    if not dry_run and moved_count > 0 and jellyfin_client is not None:
        try:
            for method_name in ("refresh_library", "trigger_library_scan", "scan_library"):
                fn = getattr(jellyfin_client, method_name, None)
                if callable(fn):
                    fn()
                    jellyfin_scan_triggered = True
                    break
        except Exception as exc:
            logger.warning("Jellyfin library refresh failed after reorganize: %s", exc)

    return {
        "library_root": str(root),
        "preset": preset,
        "dry_run": dry_run,
        "total_files": len(audio_files),
        "compliant_count": compliant_count,
        "needs_move_count": len(moves),
        "moved_count": moved_count,
        "covers_extracted": covers_extracted,
        "jellyfin_scan_triggered": jellyfin_scan_triggered,
        "moves": moves[:200],
        "errors": errors,
    }


def get_preset_examples(preset: str = "jellyfin_standard") -> Dict[str, str]:
    """Return live example paths for UI preview."""
    return {
        "album": format_jellyfin_relative_path(
            {"album_artist": "Daft Punk", "album": "Discovery", "year": "2001", "track_number": 1, "title": "One More Time"},
            preset=preset,
            extension=".flac",
        ),
        "multi_disc": format_jellyfin_relative_path(
            {"album_artist": "Pink Floyd", "album": "The Wall", "year": "1979", "disc_number": 2, "total_discs": 2, "track_number": 6, "title": "Comfortably Numb"},
            preset=preset,
            extension=".flac",
        ),
        "single": format_jellyfin_relative_path(
            {"artist": "Kendrick Lamar", "album": "Not Like Us", "year": "2024", "track_number": 1, "title": "Not Like Us"},
            preset=preset,
            extension=".mp3",
        ),
        "compilation": format_jellyfin_relative_path(
            {"is_compilation": True, "artist": "Kavinsky", "album": "Drive OST", "year": "2011", "track_number": 1, "title": "Nightcall"},
            preset=preset,
            extension=".flac",
        ),
    }
