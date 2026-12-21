import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from music_discovery import database, taste_profile
from music_discovery import recommendation_service as service
from music_discovery.candidate_database import initialize_candidate_database


class RecommendationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "test.db"

        self.database_path_patchers = [
            patch.object(database, "DATA_DIR", Path(self.temp_dir.name)),
            patch.object(database, "DATABASE_PATH", self.database_path),
            patch.object(taste_profile, "DATABASE_PATH", self.database_path),
            patch.object(service, "DATABASE_PATH", self.database_path),
        ]
        for patcher in self.database_path_patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

        database.initialize_database()
        initialize_candidate_database()

        with database.get_connection() as connection:
            connection.execute("""
                INSERT INTO tracks
                    (title, artist, file_path, status, music_origin)
                VALUES
                    ('Owned Song', 'Known Artist', '/music/owned.mp3',
                     'library', 'human')
            """)

    def add_candidate(
        self, title, artist, release_date, recording_id=None,
        status="new", musicbrainz_score=95,
    ):
        with database.get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO discovery_candidates (
                    title, artist, normalized_title, normalized_artist,
                    release_date, musicbrainz_recording_id,
                    musicbrainz_score, candidate_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                title, artist, title.casefold(), artist.casefold(),
                release_date, recording_id, musicbrainz_score, status,
            ))
            return cursor.lastrowid

    def test_loads_candidate_evidence_and_video_counts(self):
        candidate_id = self.add_candidate(
            "Fresh Song", "Known Artist", "2026-11-01"
        )
        with database.get_connection() as connection:
            connection.execute("""
                INSERT INTO candidate_evidence
                    (candidate_id, source_type, source_url)
                VALUES (?, 'webpage', 'https://example.com/song')
            """, (candidate_id,))
            connection.execute("""
                INSERT INTO candidate_videos
                    (candidate_id, video_id, title, url)
                VALUES (?, 'abcdefghijk', 'Fresh Song',
                        'https://www.youtube.com/watch?v=abcdefghijk')
            """, (candidate_id,))

        candidates = service._load_candidates(self.database_path)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["evidence_count"], 1)
        self.assertEqual(candidates[0]["video_count"], 1)

    def test_returns_ranked_candidates_and_excludes_owned_song(self):
        self.add_candidate("Owned Song", "Known Artist", "2026-11-01")
        self.add_candidate("Fresh Song", "Known Artist", "2026-11-01")
        self.add_candidate("Older Song", "New Artist", "2022-01-01")

        result = service.get_recommendations(
            today=date(2026, 12, 20)
        )

        titles = [
            item["title"]
            for item in result["recent_releases"] + result["discoveries"]
        ]
        self.assertIn("Fresh Song", titles)
        self.assertIn("Older Song", titles)
        self.assertNotIn("Owned Song", titles)

    def test_ignores_rejected_and_duplicate_candidates(self):
        self.add_candidate(
            "Rejected Song", "Artist A", "2026-11-01", status="rejected"
        )
        self.add_candidate(
            "Duplicate Song", "Artist B", "2026-11-01", status="duplicate"
        )

        candidates = service._load_candidates(self.database_path)

        self.assertEqual(candidates, [])

    def test_service_does_not_create_recommendation_history(self):
        self.add_candidate("Fresh Song", "Known Artist", "2026-11-01")

        service.get_recommendations(today=date(2026, 12, 20))

        with database.get_connection() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM recommendations"
            ).fetchone()[0]

        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
