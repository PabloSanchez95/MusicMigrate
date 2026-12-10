"""Provider-neutral normalization and deterministic song-matching rules."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Iterable, Optional

from models import SongCandidate, Track

_TITLE_SUFFIX = re.compile(
    r"\s*(?:[-;]|\(|\[).*(?:original|remaster|bonus|feat\.?|with\s|single|from\s).*$",
    re.IGNORECASE,
)
_FEATURING = re.compile(r"\s+feat\.?\s+.*$", re.IGNORECASE)
_ALBUM_REMOVAL = re.compile(r"\s*[\[(].*remaster.*[\])]", re.IGNORECASE)
_NON_ALBUM_CHARACTER = re.compile(r"[^\w\sÁÉÍÓÚáéíóúñÑ]", re.UNICODE)
_ARTIST_SEPARATOR = re.compile(r"\s*(?:,|&)\s*")


def clean_title(value: str) -> str:
    return _FEATURING.sub("", _TITLE_SUFFIX.sub("", value)).casefold().strip()


def clean_artists(value: str) -> str:
    return _ARTIST_SEPARATOR.sub("", value.casefold()).strip()


def clean_album(value: str) -> str:
    value = _ALBUM_REMOVAL.sub("", value).casefold()
    return _NON_ALBUM_CHARACTER.sub("", value).strip()


def similarity(left: str, right: str) -> float:
    return SequenceMatcher(a=left, b=right).ratio()


class SongMatcher:
    """Select the most likely YouTube Music result for a source track."""

    DURATION_TOLERANCE_SECONDS = 2
    TITLE_SIMILARITY_WEIGHT = 1.3

    def select(
        self, source: Track, candidates: Iterable[SongCandidate]
    ) -> Optional[SongCandidate]:
        candidate_list = list(candidates)
        normalized_source = self._normalize_source(source)

        match = self._matching_duration(normalized_source, candidate_list)
        if match is None:
            match = self._matching_metadata(
                normalized_source, candidate_list, strict=True
            )
        if match is None:
            normalized_source = {
                **normalized_source,
                "artists": clean_artists(source.artists[0]),
            }
            match = self._matching_metadata(
                normalized_source, candidate_list, strict=False
            )
        return match

    @staticmethod
    def _normalize_source(source: Track) -> dict[str, object]:
        return {
            "title": clean_title(source.title),
            "artists": clean_artists(", ".join(source.artists)),
            "album": clean_album(source.album),
            "duration": source.duration_seconds,
        }

    def _matching_duration(
        self, source: dict[str, object], candidates: list[SongCandidate]
    ) -> Optional[SongCandidate]:
        best_score = 0.0
        selected = None
        duration = int(source["duration"])

        for candidate in candidates:
            if (
                abs(candidate.duration_seconds - duration)
                > self.DURATION_TOLERANCE_SECONDS
            ):
                continue
            title_score = similarity(candidate.title, str(source["title"]))
            artist_score = similarity(candidate.artists, str(source["artists"]))
            album_score = similarity(candidate.album, str(source["album"]))
            score = (
                (title_score * self.TITLE_SIMILARITY_WEIGHT)
                + artist_score
                + album_score
            ) / 3
            if score > best_score and artist_score > 0.40 and title_score > 0.50:
                best_score, selected = score, candidate

        return selected if best_score > 0.50 else None

    @classmethod
    def _matching_metadata(
        cls,
        source: dict[str, object],
        candidates: list[SongCandidate],
        *,
        strict: bool,
    ) -> Optional[SongCandidate]:
        title_min, artist_min = (0.50, 0.55) if strict else (0.30, 0.50)
        title_album_min = 0.90 if strict else 0.50
        acceptable: list[tuple[float, SongCandidate]] = []

        for candidate in candidates:
            title_score = similarity(candidate.title, str(source["title"]))
            artist_score = similarity(candidate.artists, str(source["artists"]))
            album_score = similarity(candidate.album, str(source["album"]))
            if title_score < title_min or artist_score < artist_min:
                continue
            if album_score < 0.75 and title_score < title_album_min:
                continue
            acceptable.append(
                (
                    (title_score * cls.TITLE_SIMILARITY_WEIGHT)
                    + artist_score
                    + album_score,
                    candidate,
                )
            )

        return max(acceptable, key=lambda item: item[0])[1] if acceptable else None
