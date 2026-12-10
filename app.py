"""Command-line entry point and migration orchestration."""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path
from typing import Any, Iterable, Optional

from apple_music.export_library import (
    DEFAULT_DESTINATION,
    DEFAULT_SOURCE,
    export_tracks,
)
from apple_music.migrator import AppleMusicToSpotifyMigrator
from console import cyan
from models import (
    MigrationReport,
    PlaylistTarget,
    SongCandidate,
    Track,
    UnmigratedTrack,
)
from spotify.spotify import SpotifyClient
from youtube_music.youtube import YoutubeMusicClient

LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent
SPOTIFY_DATA_DIR = PROJECT_ROOT / "spotify"
YOUTUBE_DATA_DIR = PROJECT_ROOT / "youtube_music"


class SpotifyToYouTubeMusicMigrator:
    """Coordinate data transfer without exposing provider implementation details."""

    def __init__(
        self,
        spotify_client: Optional[SpotifyClient] = None,
        youtube_music_client: Optional[YoutubeMusicClient] = None,
    ) -> None:
        self.spotify = spotify_client if spotify_client is not None else SpotifyClient()
        self.youtube_music = (
            youtube_music_client
            if youtube_music_client is not None
            else YoutubeMusicClient()
        )

    def migrate_library(self) -> MigrationReport:
        spotify_track_items = list(
            reversed(self.spotify.get_spotify_complete_library())
        )
        self._write_json(SPOTIFY_DATA_DIR / "tracklist.json", spotify_track_items)
        report = self._migrate_tracks(spotify_track_items)
        self._write_unmigrated_tracks(report.unmigrated_tracks)
        return report

    def migrate_playlists(self) -> list[MigrationReport]:
        playlists = list(reversed(self.spotify.get_spotify_playlists()))
        self._write_json(SPOTIFY_DATA_DIR / "playlists.json", playlists)
        reports = []

        for playlist in playlists:
            playlist_id = playlist.get("id")
            name = str(playlist.get("name") or "Untitled playlist")
            if not playlist_id:
                LOGGER.warning("Skipping Spotify playlist without an id: %s", name)
                continue
            try:
                youtube_playlist_id = self.youtube_music.create_playlist(
                    name, str(playlist.get("description") or "")
                )
                spotify_tracks = self.spotify.get_spotify_playlist_tracks(
                    str(playlist_id), name
                )
                destination_playlist = PlaylistTarget(
                    name=name, playlist_id=youtube_playlist_id
                )
                report = self._migrate_tracks(
                    spotify_tracks,
                    destination_playlist=destination_playlist,
                )
            except Exception:
                LOGGER.exception("Could not migrate playlist %s", name)
                continue

            self._write_unmigrated_tracks(
                report.unmigrated_tracks,
                destination_playlist=destination_playlist,
            )
            reports.append(report)
        return reports

    def retry_unmigrated_tracks(self, file_name: Path) -> MigrationReport:
        payload = self._read_json(file_name)
        raw_unmigrated_tracks = (
            payload.get("tracks", payload) if isinstance(payload, dict) else payload
        )
        if not isinstance(raw_unmigrated_tracks, list):
            raise ValueError(f"Invalid unmigrated-tracks file: {file_name}")

        spotify_track_items = [
            self._unmigrated_track_to_spotify_item(unmigrated_track)
            for unmigrated_track in raw_unmigrated_tracks
        ]
        destination_playlist = None
        if isinstance(payload, dict) and payload.get("playlistId"):
            destination_playlist = PlaylistTarget(
                name=str(payload.get("playlistName") or "playlist"),
                playlist_id=str(payload["playlistId"]),
            )
        report = self._migrate_tracks(
            spotify_track_items, destination_playlist=destination_playlist
        )
        self._write_unmigrated_tracks(
            report.unmigrated_tracks,
            destination_playlist=destination_playlist,
        )
        return report

    def _migrate_tracks(
        self,
        spotify_track_items: Iterable[dict[str, Any]],
        *,
        destination_playlist: Optional[PlaylistTarget] = None,
    ) -> MigrationReport:
        LOGGER.info(cyan("Migrating songs"))
        spotify_track_list = list(spotify_track_items)
        unmigrated_tracks: list[UnmigratedTrack] = []
        migrated = 0

        for index, spotify_track_item in enumerate(spotify_track_list, start=1):
            try:
                track = Track.from_spotify_item(spotify_track_item)
            except (TypeError, ValueError) as error:
                LOGGER.warning("Skipping invalid Spotify item: %s", error)
                continue

            try:
                candidate = self.youtube_music.search_song(track)
                if candidate is None:
                    raise LookupError("No matching YouTube Music song found")
                self._add_candidate(
                    candidate, destination_playlist=destination_playlist
                )
            except Exception as error:
                if isinstance(error, LookupError):
                    LOGGER.warning(
                        cyan("%s, %s, %s not found"),
                        track.title,
                        track.artists[0],
                        track.album,
                    )
                else:
                    LOGGER.error("Could not migrate %s: %s", track.title, error)
                unmigrated_tracks.append(
                    UnmigratedTrack(track=track, reason=str(error))
                )
                continue

            migrated += 1
            LOGGER.info(
                "%d%% - %s by %s",
                round(index * 100 / len(spotify_track_list)),
                track.title,
                ", ".join(track.artists),
            )

        return MigrationReport(
            processed=migrated + len(unmigrated_tracks),
            migrated=migrated,
            unmigrated_tracks=tuple(unmigrated_tracks),
        )

    def _add_candidate(
        self,
        candidate: SongCandidate,
        *,
        destination_playlist: Optional[PlaylistTarget],
    ) -> None:
        if destination_playlist is not None:
            self.youtube_music.add_song_to_playlist(
                destination_playlist.playlist_id, candidate.service_id
            )
            return
        if not candidate.feedback_token:
            raise LookupError("Matched song cannot be added to the library")
        self.youtube_music.add_song_to_library(candidate.feedback_token)

    @staticmethod
    def _unmigrated_track_to_spotify_item(
        unmigrated_track: dict[str, Any],
    ) -> dict[str, Any]:
        duration_ms = unmigrated_track.get(
            "duration_ms", unmigrated_track.get("duration", 0)
        )
        if "duration_ms" not in unmigrated_track and 0 < duration_ms < 10_000:
            duration_ms *= 1000
        return {
            "track": {
                "name": unmigrated_track["title"],
                "artists": [{"name": artist} for artist in unmigrated_track["artists"]],
                "album": {"name": unmigrated_track.get("album", "")},
                "duration_ms": duration_ms,
            }
        }

    def _write_unmigrated_tracks(
        self,
        unmigrated_tracks: Iterable[UnmigratedTrack],
        *,
        destination_playlist: Optional[PlaylistTarget] = None,
    ) -> None:
        unmigrated_track_list = [
            unmigrated_track.to_dict() for unmigrated_track in unmigrated_tracks
        ]
        if not unmigrated_track_list:
            return
        payload: Any = unmigrated_track_list
        prefix = ""
        if destination_playlist is not None:
            payload = {
                "playlistName": destination_playlist.name,
                "playlistId": destination_playlist.playlist_id,
                "tracks": unmigrated_track_list,
            }
            prefix = self._slugify(destination_playlist.name) + "_"
        self._write_json(YOUTUBE_DATA_DIR / f"{prefix}unmigrated_tracks.json", payload)

    @staticmethod
    def _slugify(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_") or "playlist"

    @staticmethod
    def _read_json(path: Path) -> Any:
        with path.open(encoding="utf-8") as file:
            return json.load(file)

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Migrate music between supported services."
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Show detailed progress information."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("library", help="Migrate saved Spotify songs.")
    commands.add_parser("playlists", help="Migrate all Spotify playlists.")
    commands.add_parser(
        "export-apple-music",
        help="Convert apple_music/Library.xml for Apple Music migration.",
    )
    commands.add_parser(
        "apple-music-library",
        help="Migrate exported Apple Music library tracks to Spotify.",
    )
    commands.add_parser(
        "apple-music-playlists",
        help="Migrate exported Apple Music playlists to Spotify.",
    )
    retry = commands.add_parser(
        "retry", help="Retry a generated unmigrated-tracks report."
    )
    retry.add_argument("file", type=Path)
    clean = commands.add_parser(
        "clean-library", help="Remove all YouTube Music library songs."
    )
    clean.add_argument(
        "--yes", action="store_true", help="Confirm this destructive action."
    )
    delete = commands.add_parser(
        "delete-playlists", help="Delete all YouTube Music playlists."
    )
    delete.add_argument(
        "--yes", action="store_true", help="Confirm this destructive action."
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    if args.command == "export-apple-music":
        library_track_count, playlist_count = export_tracks(
            DEFAULT_SOURCE, DEFAULT_DESTINATION
        )
        LOGGER.info(
            "Exported %d library tracks and %d playlists to %s",
            library_track_count,
            playlist_count,
            DEFAULT_DESTINATION,
        )
        return 0
    if args.command == "apple-music-library":
        report = AppleMusicToSpotifyMigrator().migrate_library()
        LOGGER.warning("Migrated %d/%d songs", report.migrated, report.processed)
        return 0
    if args.command == "apple-music-playlists":
        reports = AppleMusicToSpotifyMigrator().migrate_playlists()
        LOGGER.warning("Migrated %d playlists", len(reports))
        return 0

    if args.command in {"clean-library", "delete-playlists"}:
        if not args.yes:
            raise SystemExit("Refusing destructive action without --yes")
        youtube_music = YoutubeMusicClient()
        if args.command == "clean-library":
            LOGGER.warning("Removed %d songs", youtube_music.clean_library())
        else:
            LOGGER.warning("Deleted %d playlists", youtube_music.delete_all_playlists())
        return 0

    migrator = SpotifyToYouTubeMusicMigrator()
    if args.command == "library":
        report = migrator.migrate_library()
        LOGGER.warning("Migrated %d/%d songs", report.migrated, report.processed)
    elif args.command == "playlists":
        reports = migrator.migrate_playlists()
        LOGGER.warning("Migrated %d playlists", len(reports))
    elif args.command == "retry":
        report = migrator.retry_unmigrated_tracks(args.file)
        LOGGER.warning("Migrated %d/%d songs", report.migrated, report.processed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
