"""Compare Spotify recordings across releases in a library or playlist."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Optional

from models import SpotifyRecording

DURATION_TOLERANCE_MS = 2_000
_REMASTER_LABEL = r"(?:\d{4}\s+)?(?:digital(?:ly)?\s+)?remaster(?:ed)?(?:\s+\d{4})?"
_REMASTER_SUFFIX = re.compile(
    rf"\s*(?:[-–—]\s*{_REMASTER_LABEL}|\({_REMASTER_LABEL}\)|"
    rf"\[{_REMASTER_LABEL}\])$"
)


def _normalize_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _recording_key(recording: SpotifyRecording) -> tuple[str, tuple[str, ...]]:
    title = _normalize_text(recording.title)
    while (without_remaster := _REMASTER_SUFFIX.sub("", title).strip()) != title:
        title = without_remaster
    artists = tuple(sorted(_normalize_text(artist) for artist in recording.artists))
    return title, artists


class RecordingIndex:
    def __init__(self, recordings: Iterable[SpotifyRecording]) -> None:
        self._track_ids: set[str] = set()
        self._recording_codes: set[str] = set()
        self._by_title_and_artists: dict[
            tuple[str, tuple[str, ...]], list[SpotifyRecording]
        ] = {}
        for recording in recordings:
            self.add(recording)

    def add(self, recording: SpotifyRecording) -> None:
        self._track_ids.add(recording.track_id)
        if recording.isrc:
            self._recording_codes.add(recording.isrc)
        key = _recording_key(recording)
        if key[0] and key[1] and recording.duration_ms:
            self._by_title_and_artists.setdefault(key, []).append(recording)

    def check(self, candidate: SpotifyRecording) -> tuple[bool, Optional[str]]:
        """Return whether the recording exists and any conflict that needs review."""
        if candidate.track_id in self._track_ids or (
            candidate.isrc and candidate.isrc in self._recording_codes
        ):
            return True, None

        duration_ms = candidate.duration_ms
        if not duration_ms:
            return False, None

        metadata_match = False
        for existing in self._by_title_and_artists.get(_recording_key(candidate), []):
            if abs(duration_ms - (existing.duration_ms or 0)) > DURATION_TOLERANCE_MS:
                continue
            if existing.isrc and candidate.isrc:
                reason = (
                    "Conflicting recording codes: existing Spotify track "
                    f"{existing.track_id} ({existing.isrc}) and Spotify match "
                    f"{candidate.track_id} "
                    f"({candidate.isrc}). Review before adding."
                )
                return False, reason
            metadata_match = True
        return metadata_match, None
