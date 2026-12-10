"""YouTube Music API adapter."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from ytmusicapi import OAuthCredentials, YTMusic
import os

from console import cyan
from matching import SongMatcher, clean_album, clean_artists, clean_title
from models import SongCandidate, Track

DEFAULT_AUTH_FILE = Path(__file__).with_name("oauth.json")
LOGGER = logging.getLogger(__name__)
load_dotenv()


class YoutubeMusicClient:
    """Provide migration-oriented operations over ytmusicapi."""

    def __init__(
        self,
        client: Optional[YTMusic] = None,
        *,
        auth_file_path: Path = DEFAULT_AUTH_FILE,
        matcher: Optional[SongMatcher] = None,
    ) -> None:
        if client is None and not auth_file_path.exists():
            raise RuntimeError(
                f"YouTube Music auth file not found: {auth_file_path}. "
                "See the README setup steps."
            )

        self.client = (
            client
            if client is not None
            else YTMusic(
                str(auth_file_path),
                oauth_credentials=OAuthCredentials(
                    client_id=os.getenv("YTMUSIC_CLIENT_ID"),
                    client_secret=os.getenv("YTMUSIC_SECRET"),
                ),
            )
        )
        self.matcher = matcher if matcher is not None else SongMatcher()

    def search_song(self, track: Track) -> Optional[SongCandidate]:
        for include_album in (True, False):
            candidates = self._search(track, include_album=include_album)
            match = self.matcher.select(track, candidates)
            if match is not None:
                return match
        return None

    def _search(self, track: Track, *, include_album: bool) -> list[SongCandidate]:
        album = clean_album(track.album)
        query_parts = [clean_title(track.title), ", ".join(track.artists)]
        if include_album and album:
            query_parts.append(album.split()[0])
        results = self.client.search(query=" ".join(query_parts), filter="songs")

        candidates: list[SongCandidate] = []
        for result in results:
            candidate = self._candidate_from_result(result)
            if candidate is not None:
                candidates.append(candidate)
        return candidates

    @staticmethod
    def _candidate_from_result(result: dict[str, Any]) -> Optional[SongCandidate]:
        video_id = result.get("videoId")
        duration = result.get("duration_seconds")
        if not video_id or duration is None:
            return None
        artists = ", ".join(
            str(artist.get("name") or "")
            for artist in result.get("artists") or []
            if isinstance(artist, Mapping)
        )
        feedback_tokens = result.get("feedbackTokens") or {}
        album = result.get("album") or {}
        if not isinstance(album, Mapping):
            album = {}
        return SongCandidate(
            title=clean_title(str(result.get("title") or "")),
            artists=clean_artists(artists),
            album=clean_album(str(album.get("name") or "")),
            duration_seconds=int(duration),
            service_id=str(video_id),
            feedback_token=feedback_tokens.get("add"),
        )

    def add_song_to_library(
        self, feedback_token: str, *, max_attempts: int = 3
    ) -> None:
        if not feedback_token:
            raise ValueError("A feedback token is required to add a library song")
        for _ in range(max_attempts):
            response = self.client.edit_song_library_status(
                feedbackTokens=[feedback_token]
            )
            feedback = response.get("feedbackResponses") or []
            if feedback and feedback[0].get("isProcessed"):
                return
        raise RuntimeError("YouTube Music did not confirm the library update")

    def add_song_to_playlist(self, playlist_id: str, video_id: str) -> None:
        self.client.add_playlist_items(playlist_id, [video_id])

    def create_playlist(self, name: str, description: str = "") -> str:
        playlist_id = self.client.create_playlist(name, description)
        if not isinstance(playlist_id, str) or not playlist_id:
            raise RuntimeError(f"YouTube Music did not create playlist {name!r}")
        return str(playlist_id)

    def delete_all_playlists(self) -> int:
        LOGGER.info(cyan("Deleting all playlists"))
        # TODO: test with None instead of 50
        playlists = self.client.get_library_playlists(limit=None)
        for playlist in playlists:
            self.client.delete_playlist(playlist["playlistId"])
            LOGGER.info(cyan("%s deleted"), playlist.get("title") or "Playlist")
        return len(playlists)

    def clean_library(self) -> int:
        LOGGER.info(cyan("Cleaning existing library"))
        songs = self.client.get_library_songs(limit=None)
        removed = 0
        for song in songs:
            token = (song.get("feedbackTokens") or {}).get("remove")
            if not token:
                continue
            response = self.client.edit_song_library_status(feedbackTokens=[token])
            feedback = response.get("feedbackResponses") or []
            if feedback and feedback[0].get("isProcessed"):
                removed += 1
        return removed

    # Compatibility aliases for callers using the in-progress refactor.
    add_songs_to_library = add_song_to_library
    add_songs_to_playlist = add_song_to_playlist
    create_yt_playlist = create_playlist
    clean_ytmusic_library = clean_library
    delete_ytmusic_playlists = delete_all_playlists
