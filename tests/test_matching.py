from unittest import TestCase

from models import SongCandidate, Track
from youtube_music.matching import SongMatcher, clean_album, clean_artists, clean_title


class NormalizationTests(TestCase):
    def test_normalizes_common_metadata_suffixes(self):
        self.assertEqual(clean_title("Song (2011 Remaster)"), "song")
        self.assertEqual(
            clean_artists("Artist One & Artist Two"), "artist oneartist two"
        )
        self.assertEqual(clean_album("Album [Remastered]"), "album")


class SongMatcherTests(TestCase):
    def test_prefers_matching_duration_and_metadata(self):
        source = Track("A Song", ("The Artist",), "The Album", 181_000)
        wrong = SongCandidate("other", "somebody", "album", 181, "wrong")
        expected = SongCandidate(
            "a song", "the artist", "the album", 180, "expected", "token"
        )

        self.assertEqual(SongMatcher().select(source, [wrong, expected]), expected)

    def test_returns_none_for_unrelated_results(self):
        source = Track("A Song", ("The Artist",), "The Album", 181_000)
        candidate = SongCandidate("unrelated", "somebody", "else", 240, "video")

        self.assertIsNone(SongMatcher().select(source, [candidate]))
