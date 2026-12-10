from unittest import TestCase

from models import PlaylistTarget, Track
from spotify.spotify import SpotifyClient


class FakeSpotify:
    def current_user_saved_tracks(self, *, limit, offset):
        del limit
        pages = {
            0: {"items": [{"track": {"name": "one"}}], "next": "page-two"},
            1: {"items": [{"track": {"name": "two"}}], "next": None},
        }
        return pages[offset]


class SpotifyClientTests(TestCase):
    def test_paginates_until_next_is_empty(self):
        client = SpotifyClient(FakeSpotify(), page_size=1)

        tracks = client.get_spotify_complete_library()

        self.assertEqual([item["track"]["name"] for item in tracks], ["one", "two"])

    def test_searches_and_converts_spotify_candidate(self):
        spotify = FakeSpotifySearch()
        source = Track("A Song", ("The Artist",), "The Album", 180_000)

        candidate = SpotifyClient(spotify).search_song(source)

        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.service_id, "spotify-track-id")
        self.assertEqual(candidate.title, "a song")
        self.assertEqual(candidate.duration_seconds, 180)
        self.assertEqual(candidate.spotify_recording.title, "A Song")
        self.assertEqual(candidate.spotify_recording.artists, ("The Artist",))
        self.assertEqual(candidate.spotify_recording.duration_ms, 180_000)
        self.assertEqual(candidate.spotify_recording.isrc, "USAAA2000001")

    def test_adds_song_to_spotify_library(self):
        spotify = FakeSpotifyLibrary()

        SpotifyClient(spotify).add_song_to_library("spotify-track-id")

        self.assertEqual(spotify.saved_track_ids, ["spotify-track-id"])

    def test_checks_if_song_is_in_spotify_library(self):
        spotify = FakeSpotifyLibrary(is_saved=True)

        is_saved = SpotifyClient(spotify).is_song_in_library("spotify-track-id")

        self.assertTrue(is_saved)
        self.assertEqual(spotify.checked_track_ids, ["spotify-track-id"])

    def test_reads_library_recordings_across_pages(self):
        class SavedTracks:
            def current_user_saved_tracks(self, *, limit, offset):
                assert limit == 1
                return {
                    0: {"items": [{"track": None}], "next": "next-page"},
                    1: {
                        "items": [
                            {
                                "track": {
                                    "id": "saved-id",
                                    "name": "Song",
                                    "duration_ms": 180_000,
                                    "artists": [{"name": "Artist"}],
                                    "external_ids": {"isrc": "USAAA2000001"},
                                }
                            }
                        ],
                        "next": None,
                    },
                }[offset]

        recordings = SpotifyClient(SavedTracks(), page_size=1).get_library_recordings()

        self.assertEqual(len(recordings), 1)
        self.assertEqual(recordings[0].track_id, "saved-id")
        self.assertEqual(recordings[0].isrc, "USAAA2000001")

    def test_creates_private_spotify_playlist(self):
        spotify = FakeSpotifyPlaylists()

        playlist_id = SpotifyClient(spotify).create_playlist("Playlist")

        self.assertEqual(playlist_id, "playlist-id")
        self.assertEqual(spotify.created_playlist["name"], "Playlist")
        self.assertFalse(spotify.created_playlist["public"])

    def test_adds_song_to_spotify_playlist(self):
        spotify = FakeSpotifyPlaylists()

        SpotifyClient(spotify).add_song_to_playlist("playlist-id", "spotify-track-id")

        self.assertEqual(
            spotify.added_playlist_items, ("playlist-id", ["spotify-track-id"])
        )

    def test_lists_only_owned_playlists_across_pages(self):
        client = SpotifyClient(FakeSpotifyPlaylists(), page_size=1)

        self.assertEqual(
            client.get_owned_playlists(), [PlaylistTarget("Owned", "owned-id")]
        )

    def test_reads_track_ids_from_current_and_legacy_playlist_items(self):
        client = SpotifyClient(FakeSpotifyPlaylists(), page_size=3)

        self.assertEqual(
            client.get_playlist_track_ids("playlist-id"),
            {"current-id", "legacy-id"},
        )

    def test_reads_recording_details_from_playlist_items(self):
        client = SpotifyClient(FakeSpotifyPlaylists(), page_size=3)

        current, legacy = client.get_playlist_recordings("playlist-id")

        self.assertEqual(current.title, "A Song - Live")
        self.assertEqual(current.artists, ("The Artist",))
        self.assertEqual(current.duration_ms, 181_250)
        self.assertEqual(current.isrc, "USAAA2000002")
        self.assertEqual(legacy.track_id, "legacy-id")
        self.assertIsNone(legacy.isrc)

    def test_rejects_empty_track_id(self):
        with self.assertRaisesRegex(ValueError, "Spotify track ID"):
            SpotifyClient(FakeSpotifyLibrary()).add_song_to_library("")


class FakeSpotifySearch:
    def search(self, *, q, type, limit):
        self.query = q
        self.search_type = type
        self.limit = limit
        return {
            "tracks": {
                "items": [
                    {
                        "id": "spotify-track-id",
                        "name": "A Song",
                        "artists": [{"name": "The Artist"}],
                        "album": {"name": "The Album"},
                        "duration_ms": 180_000,
                        "external_ids": {"isrc": "USAAA2000001"},
                    }
                ]
            }
        }


class FakeSpotifyLibrary:
    def __init__(self, *, is_saved=False):
        self.is_saved = is_saved

    def current_user_saved_tracks_add(self, track_ids):
        self.saved_track_ids = track_ids

    def current_user_saved_tracks_contains(self, track_ids):
        self.checked_track_ids = track_ids
        return [self.is_saved]


class FakeSpotifyPlaylists:
    def current_user(self):
        return {"id": "user-id"}

    def current_user_playlist_create(self, **playlist):
        self.created_playlist = playlist
        return {"id": "playlist-id"}

    def playlist_add_items(self, playlist_id, track_ids):
        self.added_playlist_items = (playlist_id, track_ids)

    def current_user_playlists(self, *, limit, offset):
        assert limit == 1
        return {
            0: {
                "items": [
                    {"id": "other-id", "name": "Owned", "owner": {"id": "other"}}
                ],
                "next": "next-page",
            },
            1: {
                "items": [
                    {"id": "owned-id", "name": "Owned", "owner": {"id": "user-id"}}
                ],
                "next": None,
            },
        }[offset]

    def playlist_items(self, *, playlist_id, limit, offset):
        assert playlist_id == "playlist-id"
        assert limit == 3
        return {
            0: {
                "items": [
                    {
                        "item": {
                            "id": "current-id",
                            "type": "track",
                            "name": "A Song - Live",
                            "artists": [{"name": "The Artist"}],
                            "duration_ms": 181_250,
                            "external_ids": {"isrc": "USAAA2000002"},
                        }
                    },
                    {"item": {"id": "episode-id", "type": "episode"}},
                    {"item": None},
                ],
                "next": "next-page",
            },
            3: {
                "items": [{"track": {"id": "legacy-id", "type": "track"}}],
                "next": None,
            },
        }[offset]
