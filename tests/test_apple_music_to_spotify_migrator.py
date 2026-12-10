import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from apple_music.migrator import AppleMusicToSpotifyMigrator
from models import PlaylistTarget, SongCandidate, SpotifyRecording


class FakeSpotifyDestination:
    def __init__(self, candidate):
        self.candidate = candidate
        self.searched_tracks = []
        self.added_track_id = None
        self.added_library_track_ids = []
        self.library_recordings = []
        self.library_reads = 0
        self.created_playlists = []
        self.playlist_tracks = []
        self.owned_playlists = []
        self.playlist_recordings = []
        self.playlist_reads = []
        self.candidates_by_title = {}

    def search_song(self, track):
        self.searched_tracks.append(track)
        return self.candidates_by_title.get(track.title, self.candidate)

    def add_song_to_library(self, spotify_track_id):
        self.added_track_id = spotify_track_id
        self.added_library_track_ids.append(spotify_track_id)

    def get_library_recordings(self):
        self.library_reads += 1
        return self.library_recordings.copy()

    def create_playlist(self, name):
        self.created_playlists.append(name)
        return f"{name}-id"

    def add_song_to_playlist(self, playlist_id, spotify_track_id):
        self.playlist_tracks.append((playlist_id, spotify_track_id))

    def get_owned_playlists(self):
        return self.owned_playlists

    def get_playlist_recordings(self, playlist_id):
        self.playlist_reads.append(playlist_id)
        return self.playlist_recordings.copy()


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
        return self._migrator(
            destination, {"Library": [], "Road Trip": tracks}, confirm
        )

    def _migrator(self, destination, collections, confirm):
        temporary_directory = TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        directory = Path(temporary_directory.name)
        library_file = directory / "library_tracks.json"
        library_file.write_text(json.dumps(collections), encoding="utf-8")
        return AppleMusicToSpotifyMigrator(
            destination,
            library_file=library_file,
            unmigrated_tracks_file=directory / "unmigrated.json",
            confirmation_prompt=confirm,
        )

    def test_syncs_existing_playlist_and_adds_each_missing_track_once(self):
        destination = FakeSpotifyDestination(self.candidate)
        destination.owned_playlists = [PlaylistTarget(" ROAD TRIP ", "existing-id")]
        destination.playlist_recordings = [SpotifyRecording("spotify-track-id")]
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

    def test_skips_alternate_release_with_same_recording_code(self):
        destination = self._recording_match_destination(
            [SpotifyRecording("original-id", isrc="USAAA2000001")],
            SpotifyRecording("deluxe-id", isrc="USAAA2000001"),
        )

        reports = self._playlist_migrator(
            destination, [self.apple_track], lambda _: "yes"
        ).migrate_playlists()

        self.assertEqual(destination.playlist_tracks, [])
        self.assertEqual(reports[0].migrated, 0)
        self.assertEqual(reports[0].unmigrated_tracks, ())

    def test_skips_remaster_with_missing_code_and_close_duration(self):
        destination = self._recording_match_destination(
            [SpotifyRecording("original-id", "Song", ("Artist",), 180_000)],
            SpotifyRecording(
                "remaster-id", "SONG - 2011 Remaster", ("artist",), 182_000
            ),
        )

        reports = self._playlist_migrator(
            destination, [self.apple_track], lambda _: "y"
        ).migrate_playlists()

        self.assertEqual(destination.playlist_tracks, [])
        self.assertEqual(reports[0].unmigrated_tracks, ())

    def test_adds_distinct_versions_and_tracks_outside_duration_tolerance(self):
        for title, duration_ms in (
            ("Song - Live", 180_000),
            ("Song (Acoustic)", 180_000),
            ("Song (Remix) - 2011 Remaster", 180_000),
            ("Song - Radio Edit", 180_000),
            ("Song", 182_001),
        ):
            with self.subTest(title=title, duration_ms=duration_ms):
                destination = self._recording_match_destination(
                    [SpotifyRecording("original-id", "Song", ("Artist",), 180_000)],
                    SpotifyRecording("other-id", title, ("Artist",), duration_ms),
                )

                self._playlist_migrator(
                    destination, [self.apple_track], lambda _: "y"
                ).migrate_playlists()

                self.assertEqual(
                    destination.playlist_tracks, [("existing-id", "other-id")]
                )

    def test_reports_conflicting_recording_codes_without_adding(self):
        destination = self._recording_match_destination(
            [
                SpotifyRecording(
                    "original-id", "Song", ("Artist",), 180_000, "USAAA2000001"
                )
            ],
            SpotifyRecording(
                "remaster-id", "Song (Remastered)", ("Artist",), 181_000, "USAAA2000002"
            ),
        )
        migrator = self._playlist_migrator(
            destination, [self.apple_track], lambda _: "y"
        )

        with self.assertLogs("apple_music.migrator", level="WARNING"):
            reports = migrator.migrate_playlists()

        self.assertEqual(destination.playlist_tracks, [])
        report_file = migrator.unmigrated_tracks_file.with_name(
            "road_trip_apple_music_unmigrated_tracks.json"
        )
        reason = json.loads(report_file.read_text(encoding="utf-8"))["tracks"][0][
            "reason"
        ]
        for detail in ("original-id", "remaster-id", "USAAA2000001", "USAAA2000002"):
            self.assertIn(detail, reason)
        self.assertEqual(reports[0].unmigrated_tracks[0].reason, reason)

    def _recording_match_destination(self, recordings, candidate_recording):
        candidate = SongCandidate(
            "song",
            "artist",
            "album",
            180,
            candidate_recording.track_id,
            spotify_recording=candidate_recording,
        )
        destination = FakeSpotifyDestination(candidate)
        destination.owned_playlists = [PlaylistTarget("Road Trip", "existing-id")]
        destination.playlist_recordings = recordings
        return destination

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
            def get_playlist_recordings(self, playlist_id):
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
        destination = FakeSpotifyDestination(self.candidate)
        destination.library_recordings = [SpotifyRecording("spotify-track-id")]
        prompts = []
        migrator = self._migrator(
            destination,
            {"Library": [self.apple_track]},
            lambda message: prompts.append(message) or "y",
        )

        with self.assertLogs("apple_music.migrator", level="INFO") as logs:
            report = migrator.migrate_library()

        self.assertEqual(destination.library_reads, 1)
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

    def test_library_skips_recording_code_and_metadata_matches(self):
        for saved_code, candidate_code in (
            ("USAAA2000001", "USAAA2000001"),
            (None, None),
        ):
            with self.subTest(saved_code=saved_code, candidate_code=candidate_code):
                destination = self._recording_match_destination(
                    [],
                    SpotifyRecording(
                        "deluxe-id",
                        "Song - 2011 Remaster",
                        ("Artist",),
                        181_000,
                        candidate_code,
                    ),
                )
                destination.library_recordings = [
                    SpotifyRecording(
                        "original-id", "Song", ("Artist",), 180_000, saved_code
                    )
                ]
                migrator = self._migrator(
                    destination,
                    {"Library": [self.apple_track]},
                    lambda _: self.fail(
                        "A duplicate should not prompt for confirmation"
                    ),
                )

                report = migrator.migrate_library()

                self.assertEqual(destination.added_library_track_ids, [])
                self.assertEqual((report.processed, report.migrated), (1, 0))
                self.assertEqual(report.unmigrated_tracks, ())

    def test_library_reports_conflicting_recording_codes(self):
        destination = self._recording_match_destination(
            [],
            SpotifyRecording("other-id", "Song", ("Artist",), 180_000, "USAAA2000002"),
        )
        destination.library_recordings = [
            SpotifyRecording("saved-id", "Song", ("Artist",), 180_000, "USAAA2000001")
        ]
        migrator = self._migrator(
            destination,
            {"Library": [self.apple_track]},
            lambda _: self.fail("A conflict should go to the report"),
        )

        with self.assertLogs("apple_music.migrator", level="WARNING"):
            report = migrator.migrate_library()

        self.assertEqual(destination.added_library_track_ids, [])
        payload = json.loads(
            migrator.unmigrated_tracks_file.read_text(encoding="utf-8")
        )
        self.assertEqual(payload, [report.unmigrated_tracks[0].to_dict()])
        for detail in ("saved-id", "other-id", "USAAA2000001", "USAAA2000002"):
            self.assertIn(detail, payload[0]["reason"])

    def test_library_index_includes_recording_added_during_migration(self):
        destination = self._recording_match_destination(
            [], SpotifyRecording("original-id", isrc="USAAA2000001")
        )
        destination.candidates_by_title["Alternate"] = SongCandidate(
            "alternate",
            "artist",
            "album",
            180,
            "deluxe-id",
            spotify_recording=SpotifyRecording("deluxe-id", isrc="USAAA2000001"),
        )
        prompts = []
        migrator = self._migrator(
            destination,
            {"Library": [self.apple_track, {**self.apple_track, "title": "Alternate"}]},
            lambda prompt: prompts.append(prompt) or "yes",
        )

        report = migrator.migrate_library()

        self.assertEqual(destination.library_reads, 1)
        self.assertEqual(destination.added_library_track_ids, ["original-id"])
        self.assertEqual((report.processed, report.migrated, len(prompts)), (2, 1, 1))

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
