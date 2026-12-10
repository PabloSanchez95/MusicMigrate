from unittest import TestCase

from youtube_music.youtube import YoutubeMusicClient


class FakeYTMusic:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.tokens = []

    def edit_song_library_status(self, *, feedbackTokens):
        self.tokens.append(feedbackTokens)
        return next(self.responses)


class YoutubeMusicClientTests(TestCase):
    def test_library_update_passes_token_list_and_retries(self):
        client = FakeYTMusic(
            [
                {"feedbackResponses": [{"isProcessed": False}]},
                {"feedbackResponses": [{"isProcessed": True}]},
            ]
        )

        YoutubeMusicClient(client).add_song_to_library("token")

        self.assertEqual(client.tokens, [["token"], ["token"]])

    def test_library_update_has_a_retry_limit(self):
        client = FakeYTMusic([{"feedbackResponses": [{"isProcessed": False}]}] * 2)

        with self.assertRaises(RuntimeError):
            YoutubeMusicClient(client).add_song_to_library("token", max_attempts=2)
