"""Spotify API adapter."""

from __future__ import annotations

import logging
import os
from typing import Any, Callable, Mapping, Optional

import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

from console import cyan
from matching import SongMatcher, clean_album, clean_artists, clean_title
from models import PlaylistTarget, SongCandidate, Track

LOGGER = logging.getLogger(__name__)


class SpotifyClient:
    """Small, injectable adapter around Spotipy."""

    scopes = (
        "playlist-read-private",
        "user-library-read",
        "user-library-modify",
        "playlist-read-collaborative",
        "playlist-modify-private",
        "playlist-modify-public",
    )

    def __init__(
        self,
        client: Optional[spotipy.Spotify] = None,
        *,
        page_size: int = 50,
        matcher: Optional[SongMatcher] = None,
    ) -> None:
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        self.page_size = page_size
        self.client = client if client is not None else self._build_client()
        self.matcher = matcher if matcher is not None else SongMatcher()

    @classmethod
    def _build_client(cls) -> spotipy.Spotify:
        load_dotenv()
        missing = [
            name
            for name in (
                "SPOTIPY_CLIENT_ID",
                "SPOTIPY_CLIENT_SECRET",
                "SPOTIPY_REDIRECT_URI",
            )
            if not os.getenv(name)
        ]
        if missing:
            raise RuntimeError("Missing Spotify configuration: " + ", ".join(missing))
        return spotipy.Spotify(auth_manager=SpotifyOAuth(scope=" ".join(cls.scopes)))

    def get_spotify_complete_library(self) -> list[dict[str, Any]]:
        LOGGER.info(cyan("Getting Spotify library"))
        return self._paginate(
            lambda offset: self.client.current_user_saved_tracks(
                limit=self.page_size, offset=offset
            )
        )

    def get_spotify_playlists(self) -> list[dict[str, Any]]:
        LOGGER.info(cyan("Getting Spotify playlists"))
        return self._paginate(
            lambda offset: self.client.current_user_playlists(
                limit=self.page_size, offset=offset
            )
        )

    def get_owned_playlists(self) -> list[PlaylistTarget]:
        user_id = self.client.current_user().get("id")
        if not user_id:
            raise RuntimeError("Spotify did not return the current user ID")

        owned_playlists = []
        for playlist in self.get_spotify_playlists():
            owner = playlist.get("owner") or {}
            name, playlist_id = playlist.get("name"), playlist.get("id")
            if owner.get("id") == user_id and name and playlist_id:
                owned_playlists.append(PlaylistTarget(name, playlist_id))
        return owned_playlists

    def get_spotify_playlist_tracks(
        self, playlist_id: str, name: Optional[str] = None
    ) -> list[dict[str, Any]]:
        LOGGER.info(cyan("Getting %s tracks"), name or "Spotify playlist")
        return self._paginate(
            lambda offset: self.client.playlist_items(
                playlist_id=playlist_id, limit=self.page_size, offset=offset
            )
        )

    def get_playlist_track_ids(self, playlist_id: str) -> set[str]:
        track_ids = set()
        for playlist_item in self.get_spotify_playlist_tracks(playlist_id):
            track = playlist_item.get("item") or playlist_item.get("track")
            if not isinstance(track, Mapping) or track.get("type", "track") != "track":
                continue
            track_id = track.get("id")
            if track_id:
                track_ids.add(track_id)
        return track_ids

    def search_song(self, track: Track) -> Optional[SongCandidate]:
        for include_album in (True, False):
            query_parts = [clean_title(track.title), ", ".join(track.artists)]
            album = clean_album(track.album)
            if include_album and album:
                query_parts.append(album.split()[0])

            response = self.client.search(
                q=" ".join(query_parts), type="track", limit=10
            )
            tracks = response.get("tracks") or {}
            if not isinstance(tracks, Mapping):
                continue
            results = tracks.get("items") or []
            candidates = [
                candidate
                for result in results
                if (candidate := self._candidate_from_result(result)) is not None
            ]
            match = self.matcher.select(track, candidates)
            if match is not None:
                return match
        return None

    def add_song_to_library(self, spotify_track_id: str) -> None:
        if not spotify_track_id:
            raise ValueError("A Spotify track ID is required to add a library song")
        self.client.current_user_saved_tracks_add([spotify_track_id])

    def is_song_in_library(self, spotify_track_id: str) -> bool:
        if not spotify_track_id:
            raise ValueError("A Spotify track ID is required to check the library")
        saved_statuses = self.client.current_user_saved_tracks_contains(
            [spotify_track_id]
        )
        return bool(saved_statuses and saved_statuses[0])

    def create_playlist(self, name: str, description: str = "") -> str:
        playlist = self.client.current_user_playlist_create(
            name=name,
            public=False,
            description=description,
        )
        playlist_id = playlist.get("id")
        if not playlist_id:
            raise RuntimeError(f"Spotify did not create playlist {name!r}")
        return str(playlist_id)

    def add_song_to_playlist(self, playlist_id: str, spotify_track_id: str) -> None:
        if not playlist_id or not spotify_track_id:
            raise ValueError("A playlist ID and Spotify track ID are required")
        self.client.playlist_add_items(playlist_id, [spotify_track_id])

    @staticmethod
    def _candidate_from_result(result: dict[str, Any]) -> Optional[SongCandidate]:
        spotify_id = result.get("id")
        duration_ms = result.get("duration_ms")
        if not spotify_id or duration_ms is None:
            return None

        artists = ", ".join(
            str(artist.get("name") or "")
            for artist in result.get("artists") or []
            if isinstance(artist, Mapping)
        )
        album = result.get("album") or {}
        if not isinstance(album, Mapping):
            album = {}

        return SongCandidate(
            title=clean_title(str(result.get("name") or "")),
            artists=clean_artists(artists),
            album=clean_album(str(album.get("name") or "")),
            duration_seconds=round(int(duration_ms) / 1000),
            service_id=str(spotify_id),
        )

    def _paginate(
        self, fetch_page: Callable[[int], Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        offset = 0
        while True:
            response = fetch_page(offset)
            page = list(response.get("items") or [])
            items.extend(page)
            if not page or not response.get("next"):
                return items
            offset += len(page)
