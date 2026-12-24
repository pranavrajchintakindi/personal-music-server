import sqlite3
import unittest
from unittest.mock import patch

from music_discovery import candidate_database


class CandidateDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("""
            CREATE TABLE tracks (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE
            )
        """)

        self.patcher = patch(
            "music_discovery.candidate_database.get_connection",
            return_value=self.connection,
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.connection.close)

        candidate_database.initialize_candidate_database()

    def add_candidate(self, title="Example Song", artist="Example Artist",
                      recording_id=None):
        cursor = self.connection.execute(
            """
            INSERT INTO discovery_candidates
                (title, artist, normalized_title, normalized_artist,
                 musicbrainz_recording_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (title, artist, title.casefold(), artist.casefold(), recording_id),
        )
        return cursor.lastrowid

    def test_creates_all_candidate_tables(self):
        tables = {
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        self.assertTrue({
            "discovery_candidates",
            "candidate_evidence",
            "candidate_videos",
            "candidate_feedback",
        }.issubset(tables))

    def test_allows_distinct_versions_with_same_normalized_name(self):
        first = self.add_candidate(recording_id="recording-1")
        second = self.add_candidate(recording_id="recording-2")

        self.assertNotEqual(first, second)

    def test_rejects_duplicate_musicbrainz_recording_id(self):
        self.add_candidate(recording_id="recording-1")

        with self.assertRaises(sqlite3.IntegrityError):
            self.add_candidate(recording_id="recording-1")

    def test_supports_candidate_and_library_duplicate_references(self):
        original_candidate = self.add_candidate()
        duplicate_candidate = self.add_candidate(
            title="Another Song",
            artist="Another Artist",
        )

        self.connection.execute(
            """
            UPDATE discovery_candidates
            SET duplicate_of_candidate_id = ?
            WHERE id = ?
            """,
            (original_candidate, duplicate_candidate),
        )

        self.connection.execute(
            """
            INSERT INTO tracks (title, artist, file_path)
            VALUES (?, ?, ?)
            """,
            ("Library Song", "Library Artist", "/music/library.mp3"),
        )
        track_id = self.connection.execute(
            "SELECT id FROM tracks"
        ).fetchone()[0]

        self.connection.execute(
            """
            UPDATE discovery_candidates
            SET duplicate_of_track_id = ?
            WHERE id = ?
            """,
            (track_id, duplicate_candidate),
        )

        row = self.connection.execute(
            """
            SELECT duplicate_of_candidate_id, duplicate_of_track_id
            FROM discovery_candidates WHERE id = ?
            """,
            (duplicate_candidate,),
        ).fetchone()

        self.assertEqual(row, (original_candidate, track_id))

    def test_rejects_invalid_candidate_status(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                """
                INSERT INTO discovery_candidates
                    (title, artist, normalized_title, normalized_artist,
                     candidate_status)
                VALUES ('Song', 'Artist', 'song', 'artist', 'unknown')
                """
            )

    def test_rejects_invalid_evidence_source_type(self):
        candidate_id = self.add_candidate()

        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                """
                INSERT INTO candidate_evidence
                    (candidate_id, source_type)
                VALUES (?, 'unknown')
                """,
                (candidate_id,),
            )

    def test_cascades_candidate_deletion_to_evidence_and_videos(self):
        candidate_id = self.add_candidate()

        self.connection.execute(
            """
            INSERT INTO candidate_evidence
                (candidate_id, source_type, source_url)
            VALUES (?, 'webpage', 'https://example.com/song')
            """,
            (candidate_id,),
        )
        self.connection.execute(
            """
            INSERT INTO candidate_videos
                (candidate_id, video_id, title, url)
            VALUES (?, 'abcdefghijk', 'Example Song',
                    'https://www.youtube.com/watch?v=abcdefghijk')
            """,
            (candidate_id,),
        )

        self.connection.execute(
            "DELETE FROM discovery_candidates WHERE id = ?",
            (candidate_id,),
        )

        evidence_count = self.connection.execute(
            "SELECT COUNT(*) FROM candidate_evidence"
        ).fetchone()[0]
        video_count = self.connection.execute(
            "SELECT COUNT(*) FROM candidate_videos"
        ).fetchone()[0]

        self.assertEqual(evidence_count, 0)
        self.assertEqual(video_count, 0)


if __name__ == "__main__":
    unittest.main()
