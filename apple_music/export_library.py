"""Convert an Apple Music XML library export into normalized JSON tracks."""

from __future__ import annotations

import argparse
import json
import plistlib
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_SOURCE = Path(__file__).resolve().with_name("Library.xml")
DEFAULT_DESTINATION = Path(__file__).with_name("library_tracks.json")


def export_tracks(source: Path, destination: Path) -> tuple[int, int]:
    """Export the library and playlists, with each list ordered newest first."""
    with source.open("rb") as file:
        library = plistlib.load(file)

    collections = _build_collections(library, source=source)

    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as file:
        json.dump(collections, file, ensure_ascii=False, indent=2)
        file.write("\n")

    return len(collections["Library"]), len(collections) - 1


def _build_collections(
    library: Mapping[str, Any], *, source: Path | None = None
) -> dict[str, list[dict[str, Any]]]:
    apple_tracks = library.get("Tracks") or {}
    playlists = library.get("Playlists") or []
    if not isinstance(apple_tracks, Mapping):
        location = f": {source}" if source is not None else ""
        raise ValueError(f"Apple Music export has no valid Tracks object{location}")
    if not isinstance(playlists, Sequence):
        location = f": {source}" if source is not None else ""
        raise ValueError(f"Apple Music export has no valid Playlists list{location}")

    tracks_by_id = {
        int(track.get("Track ID", track_id)): track
        for track_id, track in apple_tracks.items()
        if isinstance(track, Mapping)
    }
    master_playlist = next(
        (
            playlist
            for playlist in playlists
            if isinstance(playlist, Mapping) and playlist.get("Master")
        ),
        None,
    )
    library_tracks = (
        _tracks_for_playlist(master_playlist, tracks_by_id)
        if master_playlist is not None
        else list(tracks_by_id.values())
    )
    collections = {"Library": _normalize_and_sort(library_tracks)}

    for playlist in playlists:
        if not isinstance(playlist, Mapping) or not _is_user_playlist(playlist):
            continue
        name = str(playlist.get("Name") or "Untitled Playlist")
        unique_name = _unique_name(name, collections)
        collections[unique_name] = _normalize_and_sort(
            _tracks_for_playlist(playlist, tracks_by_id)
        )

    return collections


def _tracks_for_playlist(
    playlist: Mapping[str, Any], tracks_by_id: Mapping[int, Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    playlist_items = playlist.get("Playlist Items") or []
    return [
        tracks_by_id[track_id]
        for item in playlist_items
        if isinstance(item, Mapping)
        and (track_id := item.get("Track ID")) in tracks_by_id
    ]


def _is_user_playlist(playlist: Mapping[str, Any]) -> bool:
    return bool(
        not playlist.get("Master")
        and not playlist.get("Folder")
        and playlist.get("Distinguished Kind") is None
        and playlist.get("Playlist Items")
    )


def _unique_name(
    requested_name: str, collections: Mapping[str, list[dict[str, Any]]]
) -> str:
    if requested_name not in collections:
        return requested_name
    suffix = 2
    while f"{requested_name} ({suffix})" in collections:
        suffix += 1
    return f"{requested_name} ({suffix})"


def _normalize_and_sort(
    apple_tracks: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    ordered_tracks = sorted(apple_tracks, key=_date_added, reverse=False)
    return [
        normalized_track
        for apple_track in ordered_tracks
        if (normalized_track := _normalize_track(apple_track)) is not None
    ]


def _date_added(track: Mapping[str, Any]) -> datetime:
    value = track.get("Date Added")
    return value if isinstance(value, datetime) else datetime.min


def _normalize_track(track: Mapping[str, Any]) -> dict[str, Any] | None:
    title = track.get("Name")
    artist = track.get("Artist")
    if not title or not artist:
        return None

    date_added = _date_added(track)
    return {
        "title": str(title),
        "artists": [str(artist)],
        "album": str(track.get("Album") or ""),
        "duration_ms": int(track.get("Total Time") or 0),
        "date_added": date_added.isoformat() if date_added != datetime.min else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert an Apple Music XML export to normalized JSON."
    )
    parser.add_argument("source", nargs="?", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "destination", nargs="?", type=Path, default=DEFAULT_DESTINATION
    )
    arguments = parser.parse_args()

    library_track_count, playlist_count = export_tracks(
        arguments.source, arguments.destination
    )
    print(
        f"Exported {library_track_count} library tracks and "
        f"{playlist_count} playlists to {arguments.destination}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
