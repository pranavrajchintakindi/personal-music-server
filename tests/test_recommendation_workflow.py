import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from music_discovery import database, recommendation_service, research_coordinator, taste_profile
from music_discovery.candidate_database import initialize_candidate_database


class RecommendationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "music.db"
        self.patchers = [
            patch.object(database, "DATA_DIR", Path(self.temp_dir.name)),
            patch.object(database, "DATABASE_PATH", self.database_path),
            patch.object(taste_profile, "DATABASE_PATH", self.database_path),
            patch.object(recommendation_service, "DATABASE_PATH", self.database_path),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        database.initialize_database()
        initialize_candidate_database()
        with database.get_connection() as connection:
            connection.execute("""
                INSERT INTO tracks (title, artist, file_path, status, music_origin)
                VALUES ('Library Song', 'Coldplay', '/music/library.mp3',
                        'library', 'human')
            """)

    @patch("music_discovery.research_coordinator.extract_discovery_candidates")
    @patch("music_discovery.research_coordinator.research_from_taste")
    @patch("music_discovery.research_coordinator.search_recordings")
    def test_research_to_rank_to_download_signal(self, search_recordings, research, extract):
        research.return_value = {
            "status": "completed", "plan_status": "ai", "errors": [],
            "unverified_leads": [{"result": {"relevance": "relevant"}}],
        }
        extract.return_value = [{
            "title": "New Song", "artist": "New Artist",
            "connection": "A reflective mood with spacious arrangements.",
            "style": "adventurous", "source_url": "https://example.com/song",
            "source_title": "New Artist announces New Song",
            "source_text": "A dated release announcement.",
        }]
        search_recordings.return_value = [{
            "title": "New Song", "artist": "New Artist", "id": "verified-id",
            "score": 98, "releases": [{"title": "New Song", "date": "2026-11-01"}],
        }]

        research_result = research_coordinator.discover_from_taste()
        recommendations = recommendation_service.get_recommendations(
            today=date(2026, 12, 24)
        )

        self.assertEqual(research_result["candidates_saved"], 1)
        self.assertEqual(recommendations["recent_releases"][0]["title"], "New Song")
        self.assertTrue(any(
            "reflective mood" in reason
            for reason in recommendations["recent_releases"][0]["reasons"]
        ))
        self.assertTrue(recommendations["recent_releases"][0]["evidence"])

        # A completed download is recorded as an explicit save even before
        # the user resolves the track's human/AI origin during tag review.
        with database.get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO tracks (title, artist, file_path, status, music_origin)
                VALUES ('Downloaded Track', 'Emerging Artist', '/music/download.mp3',
                        'downloaded', 'unknown')
            """)
            connection.execute(
                "INSERT INTO feedback (track_id, feedback_type) VALUES (?, 'save')",
                (cursor.lastrowid,),
            )
            connection.execute("""
                INSERT INTO discovery_candidates (
                    title, artist, normalized_title, normalized_artist,
                    musicbrainz_recording_id, musicbrainz_score
                ) VALUES ('Another Song', 'Emerging Artist', 'another song',
                          'emerging artist', 'verified-id-2', 96)
            """)

        updated = recommendation_service.get_recommendations(
            today=date(2026, 12, 24)
        )
        signal = next(
            item for item in updated["discoveries"]
            if item["artist"] == "Emerging Artist"
        )
        self.assertEqual(signal["taste_match"], "feedback_artist")


if __name__ == "__main__":
    unittest.main()
