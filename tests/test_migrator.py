from unittest import TestCase

from app import SpotifyToYouTubeMusicMigrator, build_parser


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


class CommandParserTests(TestCase):
    def test_accepts_apple_music_library_command(self):
        arguments = build_parser().parse_args(["apple-music-library"])

        self.assertEqual(arguments.command, "apple-music-library")

    def test_accepts_apple_music_playlists_command(self):
        arguments = build_parser().parse_args(["apple-music-playlists"])

        self.assertEqual(arguments.command, "apple-music-playlists")
