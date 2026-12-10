from unittest import TestCase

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
