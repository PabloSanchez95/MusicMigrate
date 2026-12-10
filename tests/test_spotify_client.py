from unittest import TestCase

from models import Track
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

    def test_adds_song_to_spotify_library(self):
        spotify = FakeSpotifyLibrary()

        SpotifyClient(spotify).add_song_to_library("spotify-track-id")

        self.assertEqual(spotify.saved_track_ids, ["spotify-track-id"])

    def test_checks_if_song_is_in_spotify_library(self):
        spotify = FakeSpotifyLibrary(is_saved=True)

        is_saved = SpotifyClient(spotify).is_song_in_library("spotify-track-id")

        self.assertTrue(is_saved)
        self.assertEqual(spotify.checked_track_ids, ["spotify-track-id"])

    def test_creates_private_spotify_playlist(self):
        spotify = FakeSpotifyPlaylists()

        playlist_id = SpotifyClient(spotify).create_playlist("Playlist")

        self.assertEqual(playlist_id, "playlist-id")
        self.assertEqual(spotify.created_playlist["name"], "Playlist")
        self.assertFalse(spotify.created_playlist["public"])

    def test_adds_song_to_spotify_playlist(self):
        spotify = FakeSpotifyPlaylists()

        SpotifyClient(spotify).add_song_to_playlist("playlist-id", "spotify-track-id")

        self.assertEqual(spotify.playlist_items, ("playlist-id", ["spotify-track-id"]))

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

    def user_playlist_create(self, **playlist):
        self.created_playlist = playlist
        return {"id": "playlist-id"}

    def playlist_add_items(self, playlist_id, track_ids):
        self.playlist_items = (playlist_id, track_ids)
