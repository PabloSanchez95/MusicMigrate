"""Spotify API adapter."""

from __future__ import annotations

import os
import logging
from typing import Any, Callable, Mapping, Optional

import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

from console import cyan

LOGGER = logging.getLogger(__name__)


class SpotifyClient:
    """Small, injectable adapter around Spotipy."""

    scopes = (
        "playlist-read-private",
        "user-library-read",
        "playlist-read-collaborative",
    )

    def __init__(
        self,
        client: Optional[spotipy.Spotify] = None,
        *,
        page_size: int = 50,
    ) -> None:
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        self.page_size = page_size
        self.client = client or self._build_client()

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

    def get_spotify_playlist_tracks(
        self, playlist_id: str, name: Optional[str] = None
    ) -> list[dict[str, Any]]:
        LOGGER.info(cyan("Getting %s tracks"), name or "Spotify playlist")
        return self._paginate(
            lambda offset: self.client.playlist_items(
                playlist_id=playlist_id, limit=self.page_size, offset=offset
            )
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
