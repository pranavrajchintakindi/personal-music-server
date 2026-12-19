import sqlite3
import unittest
from unittest.mock import patch

from music_discovery import candidate_database, candidate_manager


class CandidateManagerTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")

        self.connection.execute("""
            CREATE TABLE tracks (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT,
                status TEXT,
                musicbrainz_recording_id TEXT
            )
        """)

        self.manager_patcher = patch(
            "music_discovery.candidate_manager.get_connection",
            return_value=self.connection,
        )
        self.database_patcher = patch(
            "music_discovery.candidate_database.get_connection",
            return_value=self.connection,
        )

        self.manager_patcher.start()
        self.database_patcher.start()
        self.addCleanup(self.manager_patcher.stop)
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.connection.close)

        candidate_database.initialize_candidate_database()

    def add_library_track(self, title, artist, recording_id=None):
        cursor = self.connection.execute(
            """
            INSERT INTO tracks (title, artist, status, musicbrainz_recording_id)
            VALUES (?, ?, 'library', ?)
            """,
            (title, artist, recording_id),
        )
        return cursor.lastrowid

    def add_candidate(self, title, artist, recording_id=None):
        cursor = self.connection.execute(
            """
            INSERT INTO discovery_candidates (
                title, artist, normalized_title, normalized_artist,
                musicbrainz_recording_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                title,
                artist,
                title.casefold(),
                artist.casefold(),
                recording_id,
            ),
        )
        return cursor.lastrowid

    def test_saves_new_candidate(self):
        result = candidate_manager.save_candidate(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "saved")
        self.assertEqual(
            result["candidate_id"],
            1,
        )

    def test_detects_exact_musicbrainz_match_in_library(self):
        track_id = self.add_library_track(
            "Viva La Vida", "Coldplay", "recording-1"
        )

        result = candidate_manager.save_candidate(
            "Viva La Vida",
            "Coldplay",
            musicbrainz_recording_id="recording-1",
        )

        self.assertEqual(result["status"], "already_in_library")
        self.assertEqual(result["track_id"], track_id)

    def test_detects_exact_musicbrainz_match_in_candidates(self):
        candidate_id = self.add_candidate(
            "Viva La Vida", "Coldplay", "recording-1"
        )

        result = candidate_manager.save_candidate(
            "Viva La Vida",
            "Coldplay",
            musicbrainz_recording_id="recording-1",
        )

        self.assertEqual(result["status"], "already_saved")
        self.assertEqual(result["candidate_id"], candidate_id)

    def test_reports_possible_library_duplicate(self):
        self.add_library_track("Viva La Vida", "Coldplay")

        result = candidate_manager.save_candidate(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "saved")
        self.assertEqual(len(result["possible_library_matches"]), 1)

    def test_reports_possible_candidate_duplicate(self):
        self.add_candidate("Viva La Vida", "Coldplay")

        result = candidate_manager.save_candidate(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "saved")
        self.assertEqual(len(result["possible_candidate_matches"]), 1)

    def test_matches_library_title_with_punctuation_differences(self):
        self.add_library_track("Viva La Vida!", "COLDPLAY")

        result = candidate_manager.save_candidate(
            "Viva-La-Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "saved")
        self.assertEqual(len(result["possible_library_matches"]), 1)

    def test_does_not_match_library_tracks_without_artist(self):
        self.add_library_track("Viva La Vida", None)

        result = candidate_manager.save_candidate(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "saved")
        self.assertEqual(result["possible_library_matches"], [])

    def test_preserves_different_recording_versions(self):
        self.add_library_track(
            "Viva La Vida (Live)", "Coldplay", "recording-live"
        )

        result = candidate_manager.save_candidate(
            "Viva La Vida", "Coldplay",
            musicbrainz_recording_id="recording-studio",
        )

        self.assertEqual(result["status"], "saved")

    def test_rejects_invalid_musicbrainz_score(self):
        with self.assertRaises(ValueError):
            candidate_manager.save_candidate(
                "Song", "Artist", musicbrainz_score=101
            )

    def test_rejects_empty_musicbrainz_id(self):
        with self.assertRaises(ValueError):
            candidate_manager.save_candidate(
                "Song", "Artist", musicbrainz_recording_id=" "
            )

    def test_rejects_empty_title(self):
        with self.assertRaises(ValueError):
            candidate_manager.save_candidate("", "Artist")


    def test_rejects_decimal_musicbrainz_score(self):
        with self.assertRaises(ValueError):
            candidate_manager.save_candidate(
                "Song", "Artist", musicbrainz_score=99.8
            )

    def test_rejects_boolean_musicbrainz_score(self):
        with self.assertRaises(ValueError):
            candidate_manager.save_candidate(
                "Song", "Artist", musicbrainz_score=True
            )


if __name__ == "__main__":
    unittest.main()
