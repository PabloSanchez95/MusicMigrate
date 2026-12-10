import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from apple_music.migrator import AppleMusicToSpotifyMigrator
from models import PlaylistTarget, SongCandidate


class FakeSpotifyDestination:
    def __init__(self, candidate, *, already_saved=False):
        self.candidate = candidate
        self.already_saved = already_saved
        self.searched_tracks = []
        self.added_track_id = None
        self.created_playlists = []
        self.playlist_tracks = []
        self.owned_playlists = []
        self.playlist_track_ids = set()
        self.playlist_reads = []
        self.candidates_by_title = {}

    def search_song(self, track):
        self.searched_tracks.append(track)
        return self.candidates_by_title.get(track.title, self.candidate)

    def add_song_to_library(self, spotify_track_id):
        self.added_track_id = spotify_track_id

    def is_song_in_library(self, spotify_track_id):
        self.checked_track_id = spotify_track_id
        return self.already_saved

    def create_playlist(self, name):
        self.created_playlists.append(name)
        return f"{name}-id"

    def add_song_to_playlist(self, playlist_id, spotify_track_id):
        self.playlist_tracks.append((playlist_id, spotify_track_id))

    def get_owned_playlists(self):
        return self.owned_playlists

    def get_playlist_track_ids(self, playlist_id):
        self.playlist_reads.append(playlist_id)
        return self.playlist_track_ids.copy()


class AppleMusicToSpotifyMigratorTests(TestCase):
    def setUp(self):
        self.apple_track = {
            "title": "Song",
            "artists": ["Artist"],
            "album": "Album",
            "duration_ms": 180_000,
        }
        self.candidate = SongCandidate(
            "song", "artist", "album", 180, "spotify-track-id"
        )

    def test_migrate_library_uses_only_library_collection(self):
        destination = FakeSpotifyDestination(self.candidate)
        prompts = []
        with TemporaryDirectory() as directory:
            library_file = Path(directory) / "library_tracks.json"
            library_file.write_text(
                json.dumps(
                    {
                        "Library": [self.apple_track],
                        "Playlist": [{**self.apple_track, "title": "Playlist Song"}],
                    }
                ),
                encoding="utf-8",
            )
            migrator = AppleMusicToSpotifyMigrator(
                destination,
                library_file=library_file,
                unmigrated_tracks_file=Path(directory) / "unmigrated.json",
                confirmation_prompt=lambda message: prompts.append(message) or "y",
            )

            report = migrator.migrate_library()

        self.assertEqual(
            [track.title for track in destination.searched_tracks], ["Song"]
        )
        self.assertEqual(destination.added_track_id, "spotify-track-id")
        self.assertEqual(report.migrated, 1)
        self.assertEqual(len(prompts), 1)
        self.assertIn("100% - Add Song by Artist", prompts[0])

    def test_migrate_library_writes_unmigrated_tracks_report(self):
        destination = FakeSpotifyDestination(None)
        with TemporaryDirectory() as directory:
            library_file = Path(directory) / "library_tracks.json"
            report_file = Path(directory) / "unmigrated.json"
            library_file.write_text(
                json.dumps({"Library": [self.apple_track]}), encoding="utf-8"
            )
            migrator = AppleMusicToSpotifyMigrator(
                destination,
                library_file=library_file,
                unmigrated_tracks_file=report_file,
                confirmation_prompt=lambda message: "y",
            )

            with self.assertLogs("apple_music.migrator", level="WARNING"):
                migrator.migrate_library()
            report = json.loads(report_file.read_text(encoding="utf-8"))

        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["title"], "Song")
        self.assertEqual(report[0]["reason"], "No matching Spotify song found")

    def test_migrate_playlists_ignores_library_and_adds_playlist_tracks(self):
        destination = FakeSpotifyDestination(self.candidate)
        prompts = []
        with TemporaryDirectory() as directory:
            library_file = Path(directory) / "library_tracks.json"
            library_file.write_text(
                json.dumps(
                    {
                        "Library": [self.apple_track],
                        "Road Trip": [{**self.apple_track, "title": "Playlist Song"}],
                    }
                ),
                encoding="utf-8",
            )
            migrator = AppleMusicToSpotifyMigrator(
                destination,
                library_file=library_file,
                unmigrated_tracks_file=Path(directory) / "unmigrated.json",
                confirmation_prompt=lambda message: prompts.append(message) or "y",
            )

            reports = migrator.migrate_playlists()

        self.assertEqual(destination.created_playlists, ["Road Trip"])
        self.assertEqual(
            destination.playlist_tracks,
            [("Road Trip-id", "spotify-track-id")],
        )
        self.assertEqual(
            [track.title for track in destination.searched_tracks],
            ["Playlist Song"],
        )
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0].migrated, 1)
        self.assertEqual(len(prompts), 1)
        self.assertIn("Create Spotify playlist 'Road Trip'", prompts[0])

    def test_does_not_create_playlist_when_user_declines_confirmation(self):
        destination = FakeSpotifyDestination(self.candidate)
        with TemporaryDirectory() as directory:
            library_file = Path(directory) / "library_tracks.json"
            library_file.write_text(
                json.dumps({"Library": [], "Road Trip": [self.apple_track]}),
                encoding="utf-8",
            )
            migrator = AppleMusicToSpotifyMigrator(
                destination,
                library_file=library_file,
                unmigrated_tracks_file=Path(directory) / "unmigrated.json",
                confirmation_prompt=lambda message: "n",
            )

            reports = migrator.migrate_playlists()

        self.assertEqual(destination.created_playlists, [])
        self.assertEqual(destination.searched_tracks, [])
        self.assertEqual(reports, [])

    def _playlist_migrator(self, destination, tracks, confirm):
        temporary_directory = TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        directory = Path(temporary_directory.name)
        library_file = directory / "library_tracks.json"
        library_file.write_text(
            json.dumps({"Library": [], "Road Trip": tracks}), encoding="utf-8"
        )
        return AppleMusicToSpotifyMigrator(
            destination,
            library_file=library_file,
            unmigrated_tracks_file=directory / "unmigrated.json",
            confirmation_prompt=confirm,
        )

    def test_syncs_existing_playlist_and_adds_each_missing_track_once(self):
        destination = FakeSpotifyDestination(self.candidate)
        destination.owned_playlists = [PlaylistTarget(" ROAD TRIP ", "existing-id")]
        destination.playlist_track_ids = {"spotify-track-id"}
        destination.candidates_by_title["Missing"] = SongCandidate(
            "missing", "artist", "album", 180, "missing-id"
        )
        missing_track = {**self.apple_track, "title": "Missing"}
        prompts = []
        migrator = self._playlist_migrator(
            destination,
            [self.apple_track, missing_track, missing_track],
            lambda prompt: prompts.append(prompt) or "yes",
        )

        with self.assertLogs("apple_music.migrator", level="INFO") as logs:
            reports = migrator.migrate_playlists()

        self.assertEqual(len(prompts), 1)
        self.assertIn("already exists", prompts[0])
        self.assertEqual(destination.created_playlists, [])
        self.assertEqual(destination.playlist_reads, ["existing-id"])
        self.assertEqual(destination.playlist_tracks, [("existing-id", "missing-id")])
        self.assertEqual((reports[0].processed, reports[0].migrated), (3, 1))
        self.assertEqual(reports[0].unmigrated_tracks, ())
        self.assertTrue(any("\033[1;36mSong is already in" in m for m in logs.output))

    def test_declining_existing_playlist_skips_reads_and_writes(self):
        destination = FakeSpotifyDestination(self.candidate)
        destination.owned_playlists = [PlaylistTarget("Road Trip", "existing-id")]
        prompts = []
        migrator = self._playlist_migrator(
            destination, [self.apple_track], lambda prompt: prompts.append(prompt) or ""
        )

        self.assertEqual(migrator.migrate_playlists(), [])
        self.assertEqual(len(prompts), 1)
        self.assertIn("already exists", prompts[0])
        self.assertEqual(destination.playlist_reads, [])
        self.assertEqual(destination.searched_tracks, [])
        self.assertEqual(destination.created_playlists, [])
        self.assertEqual(destination.playlist_tracks, [])

    def test_ambiguous_playlist_name_skips_confirmation_and_migration(self):
        destination = FakeSpotifyDestination(self.candidate)
        destination.owned_playlists = [
            PlaylistTarget("Road Trip", "first-id"),
            PlaylistTarget("road trip", "second-id"),
        ]
        prompts = []
        migrator = self._playlist_migrator(
            destination,
            [self.apple_track],
            lambda prompt: prompts.append(prompt) or "y",
        )

        with self.assertLogs("apple_music.migrator", level="WARNING") as logs:
            self.assertEqual(migrator.migrate_playlists(), [])

        self.assertIn("Multiple Spotify playlists", logs.output[0])
        self.assertEqual(prompts, [])
        self.assertEqual(destination.playlist_reads, [])
        self.assertEqual(destination.created_playlists, [])

    def test_skips_existing_playlist_when_its_tracks_cannot_be_read(self):
        class UnreadablePlaylist(FakeSpotifyDestination):
            def get_playlist_track_ids(self, playlist_id):
                raise RuntimeError("Spotify playlist read failed")

        destination = UnreadablePlaylist(self.candidate)
        destination.owned_playlists = [PlaylistTarget("Road Trip", "existing-id")]
        migrator = self._playlist_migrator(
            destination, [self.apple_track], lambda _: "y"
        )

        with self.assertLogs("apple_music.migrator", level="ERROR"):
            self.assertEqual(migrator.migrate_playlists(), [])

        self.assertEqual(destination.searched_tracks, [])
        self.assertEqual(destination.created_playlists, [])
        self.assertEqual(destination.playlist_tracks, [])

    def test_does_not_prompt_for_track_that_is_already_in_library(self):
        destination = FakeSpotifyDestination(self.candidate, already_saved=True)
        prompts = []
        migrator = AppleMusicToSpotifyMigrator(
            destination,
            confirmation_prompt=lambda message: prompts.append(message) or "y",
        )

        with self.assertLogs("apple_music.migrator", level="INFO") as logs:
            report = migrator._migrate_tracks([self.apple_track])

        self.assertEqual(destination.checked_track_id, "spotify-track-id")
        self.assertIsNone(destination.added_track_id)
        self.assertEqual(report.processed, 1)
        self.assertEqual(report.migrated, 0)
        self.assertEqual(prompts, [])
        self.assertTrue(
            any(
                "\033[1;36mSong is already in the Spotify library\033[0m" in message
                for message in logs.output
            )
        )

    def test_records_unmigrated_track_when_no_match_is_found(self):
        destination = FakeSpotifyDestination(None)
        prompts = []
        migrator = AppleMusicToSpotifyMigrator(
            destination,
            confirmation_prompt=lambda message: prompts.append(message) or "y",
        )

        with self.assertLogs("apple_music.migrator", level="WARNING"):
            report = migrator._migrate_tracks([self.apple_track])

        self.assertEqual(report.processed, 1)
        self.assertEqual(report.migrated, 0)
        self.assertEqual(len(report.unmigrated_tracks), 1)
        self.assertIsNone(destination.added_track_id)
        self.assertEqual(prompts, [])

    def test_does_not_add_track_when_user_declines_confirmation(self):
        destination = FakeSpotifyDestination(self.candidate)
        prompts = []
        migrator = AppleMusicToSpotifyMigrator(
            destination,
            confirmation_prompt=lambda message: prompts.append(message) or "n",
        )

        report = migrator._migrate_tracks([self.apple_track])

        self.assertEqual(len(prompts), 1)
        self.assertIsNone(destination.added_track_id)
        self.assertEqual(report.processed, 1)
        self.assertEqual(report.migrated, 0)
        self.assertEqual(report.unmigrated_tracks, ())
