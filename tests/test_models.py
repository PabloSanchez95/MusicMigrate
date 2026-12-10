from unittest import TestCase

from models import Track


class TrackTests(TestCase):
    def test_builds_provider_independent_track(self):
        item = {
            "track": {
                "name": "Song",
                "artists": [{"name": "Artist"}],
                "album": {"name": "Album"},
                "duration_ms": 180_500,
            }
        }

        track = Track.from_spotify_item(item)

        self.assertEqual(track.title, "Song")
        self.assertEqual(track.artists, ("Artist",))
        self.assertEqual(track.duration_seconds, 180)

    def test_rejects_unavailable_spotify_track(self):
        with self.assertRaisesRegex(ValueError, "available track"):
            Track.from_spotify_item({"track": None})

    def test_builds_track_from_current_spotify_playlist_item(self):
        item = {
            "item": {
                "name": "Song",
                "artists": [{"name": "Artist"}],
                "album": {"name": "Album"},
                "duration_ms": 180_000,
            }
        }

        self.assertEqual(
            Track.from_spotify_item(item), Track("Song", ("Artist",), "Album", 180_000)
        )

    def test_builds_track_from_apple_music_export_item(self):
        track = Track.from_apple_music_item(
            {
                "title": "Song",
                "artists": ["Artist"],
                "album": "Album",
                "duration_ms": 180_000,
                "date_added": "2026-01-01T00:00:00",
            }
        )

        self.assertEqual(track, Track("Song", ("Artist",), "Album", 180_000))
