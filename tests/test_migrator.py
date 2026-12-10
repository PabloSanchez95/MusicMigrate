from unittest import TestCase

from app import SpotifyToYouTubeMusicMigrator


class MigratorCompatibilityTests(TestCase):
    def test_converts_legacy_second_duration_to_milliseconds(self):
        item = SpotifyToYouTubeMusicMigrator._unmigrated_track_to_spotify_item(
            {
                "title": "Song",
                "artists": ["Artist"],
                "album": "Album",
                "duration": 181,
            }
        )

        self.assertEqual(item["track"]["duration_ms"], 181_000)

    def test_preserves_legacy_millisecond_duration(self):
        item = SpotifyToYouTubeMusicMigrator._unmigrated_track_to_spotify_item(
            {
                "title": "Song",
                "artists": ["Artist"],
                "album": "Album",
                "duration": 181_000,
            }
        )

        self.assertEqual(item["track"]["duration_ms"], 181_000)
