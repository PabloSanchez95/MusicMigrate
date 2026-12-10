"""Migration orchestration from an Apple Music export to Spotify."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, Optional

from console import cyan
from models import (
    MigrationReport,
    PlaylistTarget,
    SpotifyRecording,
    Track,
    UnmigratedTrack,
)
from spotify.recording import RecordingIndex
from spotify.spotify import SpotifyClient

LOGGER = logging.getLogger(__name__)
DEFAULT_LIBRARY_FILE = Path(__file__).with_name("library_tracks.json")
DEFAULT_UNMIGRATED_TRACKS_FILE = (
    Path(__file__).resolve().parents[1]
    / "spotify"
    / "apple_music_unmigrated_tracks.json"
)


class AppleMusicToSpotifyMigrator:
    """Migrate Apple Music library tracks into a Spotify library."""

    def __init__(
        self,
        spotify_client: Optional[SpotifyClient] = None,
        *,
        library_file: Path = DEFAULT_LIBRARY_FILE,
        unmigrated_tracks_file: Path = DEFAULT_UNMIGRATED_TRACKS_FILE,
        confirmation_prompt: Callable[[str], str] = input,
    ) -> None:
        self.spotify_client = (
            spotify_client if spotify_client is not None else SpotifyClient()
        )
        self.library_file = library_file
        self.unmigrated_tracks_file = unmigrated_tracks_file
        self.confirmation_prompt = confirmation_prompt

    def migrate_library(self) -> MigrationReport:
        collections = self._read_collections()
        apple_music_library = collections.get("Library")
        if not isinstance(apple_music_library, list):
            raise ValueError(
                f"Apple Music export has no Library track list: {self.library_file}"
            )
        report = self._migrate_tracks(
            apple_music_library,
            existing_recordings=RecordingIndex(
                self.spotify_client.get_library_recordings()
            ),
        )
        self._write_unmigrated_tracks(report.unmigrated_tracks)
        return report

    def migrate_playlists(self) -> list[MigrationReport]:
        collections = self._read_collections()
        spotify_playlists_by_name: dict[str, list[PlaylistTarget]] = {}
        for playlist in self.spotify_client.get_owned_playlists():
            name_key = playlist.name.strip().casefold()
            spotify_playlists_by_name.setdefault(name_key, []).append(playlist)

        reports = []
        for playlist_name, apple_music_tracks in collections.items():
            if playlist_name == "Library":
                continue
            if not isinstance(apple_music_tracks, list):
                LOGGER.warning(
                    "Skipping invalid Apple Music playlist: %s", playlist_name
                )
                continue

            name_key = playlist_name.strip().casefold()
            matching_playlists = spotify_playlists_by_name.get(name_key, [])
            if len(matching_playlists) > 1:
                LOGGER.warning(
                    "Multiple Spotify playlists match %r. Skipping.", playlist_name
                )
                continue

            if matching_playlists:
                destination_playlist = matching_playlists[0]
                destination_name = destination_playlist.name.strip()
                prompt = (
                    f"Spotify playlist {destination_name!r} already exists. "
                    "Add missing tracks? [y/N]: "
                )
            else:
                destination_playlist = None
                prompt = f"Create Spotify playlist {playlist_name!r}? [y/N]: "
            confirmation = self.confirmation_prompt(prompt)
            if confirmation.strip().casefold() not in {"y", "yes"}:
                LOGGER.info("Skipped playlist %s", playlist_name)
                continue

            try:
                existing_recordings = None
                if destination_playlist is None:
                    playlist_id = self.spotify_client.create_playlist(playlist_name)
                    destination_playlist = PlaylistTarget(playlist_name, playlist_id)
                    spotify_playlists_by_name[name_key] = [destination_playlist]
                else:
                    existing_recordings = RecordingIndex(
                        self.spotify_client.get_playlist_recordings(
                            destination_playlist.playlist_id
                        )
                    )
                report = self._migrate_tracks(
                    apple_music_tracks,
                    destination_playlist=destination_playlist,
                    existing_recordings=existing_recordings,
                )
            except Exception:
                LOGGER.exception("Could not migrate playlist %s", playlist_name)
                continue

            self._write_unmigrated_tracks(
                report.unmigrated_tracks,
                destination_playlist=destination_playlist,
            )
            reports.append(report)
        return reports

    def _read_collections(self) -> Mapping[str, Any]:
        with self.library_file.open(encoding="utf-8") as file:
            collections = json.load(file)

        if not isinstance(collections, Mapping):
            raise ValueError(f"Invalid Apple Music library export: {self.library_file}")
        return collections

    def _write_unmigrated_tracks(
        self,
        unmigrated_tracks: Iterable[UnmigratedTrack],
        *,
        destination_playlist: Optional[PlaylistTarget] = None,
    ) -> None:
        unmigrated_track_list = [track.to_dict() for track in unmigrated_tracks]
        payload: Any = unmigrated_track_list
        report_file = self.unmigrated_tracks_file
        if destination_playlist is not None:
            payload = {
                "playlistName": destination_playlist.name,
                "playlistId": destination_playlist.playlist_id,
                "tracks": unmigrated_track_list,
            }
            report_file = report_file.with_name(
                f"{self._slugify(destination_playlist.name)}_"
                "apple_music_unmigrated_tracks.json"
            )
        report_file.parent.mkdir(parents=True, exist_ok=True)
        with report_file.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")

    @staticmethod
    def _slugify(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_") or "playlist"

    def _migrate_tracks(
        self,
        apple_music_track_items: Iterable[Mapping[str, Any]],
        *,
        destination_playlist: Optional[PlaylistTarget] = None,
        existing_recordings: Optional[RecordingIndex] = None,
    ) -> MigrationReport:
        LOGGER.info(cyan("Migrating songs"))
        apple_music_track_list = list(apple_music_track_items)
        unmigrated_tracks: list[UnmigratedTrack] = []
        processed = 0
        migrated = 0

        for index, apple_music_track_item in enumerate(apple_music_track_list, start=1):
            if not isinstance(apple_music_track_item, Mapping):
                LOGGER.warning("Skipping invalid Apple Music item")
                continue
            try:
                track = Track.from_apple_music_item(apple_music_track_item)
            except (TypeError, ValueError) as error:
                LOGGER.warning("Skipping invalid Apple Music item: %s", error)
                continue

            processed += 1
            progress_percentage = round(index * 100 / len(apple_music_track_list))
            try:
                candidate = self.spotify_client.search_song(track)
                if candidate is None:
                    raise LookupError("No matching Spotify song found")
                recording = candidate.spotify_recording or SpotifyRecording(
                    candidate.service_id
                )
                if existing_recordings is not None:
                    already_present, conflict = existing_recordings.check(recording)
                    if conflict:
                        LOGGER.warning("%s: %s", track.title, conflict)
                        unmigrated_tracks.append(UnmigratedTrack(track, conflict))
                        continue
                    if already_present:
                        destination = "the Spotify library"
                        if destination_playlist is not None:
                            destination = (
                                f"Spotify playlist {destination_playlist.name!r}"
                            )
                        LOGGER.info(
                            cyan("%s is already in %s"), track.title, destination
                        )
                        continue

                if destination_playlist is not None:
                    self.spotify_client.add_song_to_playlist(
                        destination_playlist.playlist_id, candidate.service_id
                    )
                else:
                    confirmation = self.confirmation_prompt(
                        f"{progress_percentage}% - Add {track.title} "
                        f"by {', '.join(track.artists)} "
                        "to the Spotify library? [y/N]: "
                    )
                    if confirmation.strip().casefold() not in {"y", "yes"}:
                        LOGGER.info("Skipped %s", track.title)
                        continue
                    self.spotify_client.add_song_to_library(candidate.service_id)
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

            if existing_recordings is not None:
                existing_recordings.add(recording)
            migrated += 1
            LOGGER.info(
                "%d%% - %s by %s",
                progress_percentage,
                track.title,
                ", ".join(track.artists),
            )

        return MigrationReport(
            processed=processed,
            migrated=migrated,
            unmigrated_tracks=tuple(unmigrated_tracks),
        )
