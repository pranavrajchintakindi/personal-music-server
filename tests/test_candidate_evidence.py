import sqlite3
import unittest
from unittest.mock import patch

from music_discovery import candidate_database, candidate_evidence


class CandidateEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("""
            CREATE TABLE tracks (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE
            )
        """)

        self.database_patcher = patch(
            "music_discovery.candidate_database.get_connection",
            return_value=self.connection,
        )
        self.evidence_patcher = patch(
            "music_discovery.candidate_evidence.get_connection",
            return_value=self.connection,
        )
        self.database_patcher.start()
        self.evidence_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.evidence_patcher.stop)
        self.addCleanup(self.connection.close)

        candidate_database.initialize_candidate_database()
        cursor = self.connection.execute("""
            INSERT INTO discovery_candidates
                (title, artist, normalized_title, normalized_artist)
            VALUES ('Example Song', 'Example Artist', 'example song',
                    'example artist')
        """)
        self.candidate_id = cursor.lastrowid

    def test_saves_search_evidence(self):
        result = candidate_evidence.save_candidate_evidence(
            self.candidate_id,
            "search_result",
            "https://example.com/song",
            source_title="Example result",
            source_text="A search result about the song.",
            source_engine="example",
        )

        self.assertEqual(result["status"], "saved")
        self.assertIsNotNone(result["evidence_id"])

    def test_saves_webpage_evidence(self):
        result = candidate_evidence.save_candidate_evidence(
            self.candidate_id,
            "webpage",
            "https://example.com/article",
            source_title="Song article",
            source_text="Article text.",
        )

        self.assertEqual(result["status"], "saved")

    def test_saves_musicbrainz_evidence(self):
        result = candidate_evidence.save_candidate_evidence(
            self.candidate_id,
            "musicbrainz",
            "https://musicbrainz.org/recording/example",
            source_title="MusicBrainz recording",
        )

        self.assertEqual(result["status"], "saved")

    def test_does_not_duplicate_evidence(self):
        first = candidate_evidence.save_candidate_evidence(
            self.candidate_id,
            "webpage",
            "https://example.com/song",
        )
        second = candidate_evidence.save_candidate_evidence(
            self.candidate_id,
            "webpage",
            "https://example.com/song",
        )

        self.assertEqual(first["evidence_id"], second["evidence_id"])
        self.assertEqual(second["status"], "already_saved")

    def test_rejects_invalid_evidence_type(self):
        with self.assertRaises(ValueError):
            candidate_evidence.save_candidate_evidence(
                self.candidate_id,
                "unknown",
                "https://example.com/song",
            )

    def test_rejects_empty_evidence_url(self):
        with self.assertRaises(ValueError):
            candidate_evidence.save_candidate_evidence(
                self.candidate_id,
                "webpage",
                " ",
            )


    def test_saves_youtube_video(self):
        result = candidate_evidence.save_candidate_video(
            self.candidate_id,
            video_id="abcdefghijk",
            title="Example Song - Official Audio",
            channel="Example Artist",
            duration_seconds=210,
            thumbnail="https://example.com/thumbnail.jpg",
            url="https://www.youtube.com/watch?v=abcdefghijk",
            channel_is_verified=True,
        )

        self.assertEqual(result["status"], "saved")
        self.assertIsNotNone(result["video_id"])

    def test_does_not_duplicate_youtube_video(self):
        first = candidate_evidence.save_candidate_video(
            self.candidate_id,
            video_id="abcdefghijk",
            title="Example Song",
            url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        second = candidate_evidence.save_candidate_video(
            self.candidate_id,
            video_id="abcdefghijk",
            title="Example Song",
            url="https://www.youtube.com/watch?v=abcdefghijk",
        )

        self.assertEqual(first["video_id"], second["video_id"])
        self.assertEqual(second["status"], "already_saved")

    def test_rejects_invalid_youtube_video_id(self):
        with self.assertRaises(ValueError):
            candidate_evidence.save_candidate_video(
                self.candidate_id,
                video_id="not-valid",
                title="Example Song",
                url="https://www.youtube.com/watch?v=not-valid",
            )

    def test_rejects_empty_video_title(self):
        with self.assertRaises(ValueError):
            candidate_evidence.save_candidate_video(
                self.candidate_id,
                video_id="abcdefghijk",
                title=" ",
                url="https://www.youtube.com/watch?v=abcdefghijk",
            )

    def test_rejects_invalid_video_url(self):
        with self.assertRaises(ValueError):
            candidate_evidence.save_candidate_video(
                self.candidate_id,
                video_id="abcdefghijk",
                title="Example Song",
                url="https://example.com/not-youtube",
            )


if __name__ == "__main__":
    unittest.main()
