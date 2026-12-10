from datetime import datetime
from unittest import TestCase

from apple_music.export_library import _build_collections


class AppleMusicExportTests(TestCase):
    def test_separates_library_and_user_playlists_and_sorts_by_date(self):
        older = self._track(1, "Older", datetime(2024, 1, 1))
        newer = self._track(2, "Newer", datetime(2025, 1, 1))
        playlist_only = self._track(3, "Playlist only", datetime(2026, 1, 1))
        export = {
            "Tracks": {"1": older, "2": newer, "3": playlist_only},
            "Playlists": [
                {
                    "Name": "Library",
                    "Master": True,
                    "Playlist Items": [{"Track ID": 1}, {"Track ID": 2}],
                },
                {
                    "Name": "Favorites",
                    "Playlist Items": [{"Track ID": 1}, {"Track ID": 3}],
                },
                {
                    "Name": "Music",
                    "Distinguished Kind": 4,
                    "Playlist Items": [{"Track ID": 1}],
                },
            ],
        }

        collections = _build_collections(export)

        self.assertEqual(list(collections), ["Library", "Favorites"])
        self.assertEqual(
            [track["title"] for track in collections["Library"]],
            ["Older", "Newer"],
        )
        self.assertEqual(
            [track["title"] for track in collections["Favorites"]],
            ["Older", "Playlist only"],
        )

    @staticmethod
    def _track(track_id, title, date_added):
        return {
            "Track ID": track_id,
            "Name": title,
            "Artist": "Artist",
            "Album": "Album",
            "Total Time": 180_000,
            "Date Added": date_added,
        }
