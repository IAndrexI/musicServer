from pathlib import Path
from core.jellyfin_paths import (
    format_jellyfin_relative_path,
    reorganize_library_for_jellyfin,
    sanitize_jellyfin_segment,
)


def test_sanitize_and_format_jellyfin_paths():
    assert sanitize_jellyfin_segment('AC/DC: "Live"?*') == "AC DC Live"
    p1 = format_jellyfin_relative_path(
        {"album_artist": "Daft Punk", "album": "Discovery", "year": "2001", "track_number": 1, "title": "One More Time"},
        preset="jellyfin_standard",
        extension=".flac",
    )
    assert p1 == "Daft Punk/Discovery (2001)/01 - One More Time.flac"

    p2 = format_jellyfin_relative_path(
        {"album_artist": "Pink Floyd", "album": "The Wall", "year": "1979", "disc_number": 2, "total_discs": 2, "track_number": 6, "title": "Comfortably Numb"},
        preset="jellyfin_year_first",
        extension=".flac",
    )
    assert p2 == "Pink Floyd/1979 - The Wall/Disc 2/06 - Comfortably Numb.flac"


def test_reorganize_dry_run_and_apply(tmp_path):
    src = tmp_path / "unsorted_dump" / "01_Track.flac"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"fake-flac")

    dry = reorganize_library_for_jellyfin(str(tmp_path), dry_run=True, extract_covers=False)
    assert dry["total_files"] == 1
    assert dry["needs_move_count"] == 1
    assert src.exists()

    class FakeJF:
        called = False

        def refresh_library(self):
            self.called = True

    jf = FakeJF()
    applied = reorganize_library_for_jellyfin(str(tmp_path), dry_run=False, extract_covers=False, jellyfin_client=jf)
    assert applied["moved_count"] == 1
    assert applied["jellyfin_scan_triggered"] is True
    assert jf.called is True
    assert not src.exists()
