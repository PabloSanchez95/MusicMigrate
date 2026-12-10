"""Domain models shared by the migration services."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping, Optional, Sequence


@dataclass(frozen=True)
class Track:
    """A provider-independent music track."""

    title: str
    artists: tuple[str, ...]
    album: str
    duration_ms: int

    @property
    def duration_seconds(self) -> int:
        return round(self.duration_ms / 1000)

    @classmethod
    def from_spotify_item(cls, item: Mapping[str, Any]) -> "Track":
        track = item.get("track") or item.get("item")
        if not isinstance(track, Mapping):
            raise ValueError("Spotify item does not contain an available track")

        album = track.get("album") or {}
        if not isinstance(album, Mapping):
            album = {}
        artists = tuple(
            artist["name"]
            for artist in track.get("artists") or []
            if isinstance(artist, Mapping) and artist.get("name")
        )
        if not track.get("name") or not artists:
            raise ValueError("Spotify track is missing a title or artist")

        return cls(
            title=str(track["name"]),
            artists=artists,
            album=str(album.get("name") or ""),
            duration_ms=int(track.get("duration_ms") or 0),
        )

    @classmethod
    def from_apple_music_item(cls, item: Mapping[str, Any]) -> "Track":
        raw_artists = item.get("artists") or []
        if isinstance(raw_artists, str) or not isinstance(raw_artists, Sequence):
            raise ValueError("Apple Music track has an invalid artists list")
        artists = tuple(str(artist) for artist in raw_artists if artist)
        if not item.get("title") or not artists:
            raise ValueError("Apple Music track is missing a title or artist")
        return cls(
            title=str(item["title"]),
            artists=artists,
            album=str(item.get("album") or ""),
            duration_ms=int(item.get("duration_ms") or 0),
        )


@dataclass(frozen=True)
class SpotifyRecording:
    track_id: str
    title: str = ""
    artists: tuple[str, ...] = ()
    duration_ms: Optional[int] = None
    isrc: Optional[str] = None


@dataclass(frozen=True)
class SongCandidate:
    """A provider search result that may match a source track."""

    title: str
    artists: str
    album: str
    duration_seconds: int
    service_id: str
    feedback_token: Optional[str] = None
    spotify_recording: Optional[SpotifyRecording] = None


@dataclass(frozen=True)
class PlaylistTarget:
    name: str
    playlist_id: str


@dataclass(frozen=True)
class UnmigratedTrack:
    track: Track
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self.track),
            "artists": list(self.track.artists),
            "reason": self.reason,
        }


@dataclass(frozen=True)
class MigrationReport:
    processed: int
    migrated: int
    unmigrated_tracks: Sequence[UnmigratedTrack]
