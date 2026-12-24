import unittest
from unittest.mock import patch

from music_discovery import research_coordinator


class DiscoverFromTasteTests(unittest.TestCase):
    @patch("music_discovery.research_coordinator.extract_discovery_candidates", return_value=[])
    @patch("music_discovery.research_coordinator.research_from_taste")
    def test_reports_progress_for_background_ui(self, research, extract):
        research.return_value = {
            "status": "no_results", "plan_status": "ai",
            "unverified_leads": [], "errors": [],
        }
        updates = []
        progress = updates.append

        result = research_coordinator.discover_from_taste(
            progress_callback=progress
        )

        self.assertEqual(result["status"], "no_results")
        self.assertTrue(any("Extracting" in item for item in updates))
        self.assertIs(research.call_args.kwargs["progress_callback"], progress)

    @patch("music_discovery.research_coordinator.save_candidate_evidence")
    @patch("music_discovery.research_coordinator.save_candidate")
    @patch("music_discovery.research_coordinator.search_recordings")
    @patch("music_discovery.research_coordinator.extract_discovery_candidates")
    @patch("music_discovery.research_coordinator.research_from_taste")
    def test_saves_only_strong_exact_musicbrainz_matches(
        self, research, extract, search, save, evidence
    ):
        research.return_value = {
            "status": "completed", "plan_status": "ai",
            "unverified_leads": [{"result": {"relevance": "relevant"}}],
            "errors": [],
        }
        extract.return_value = [{
            "title": "Fresh Song", "artist": "Fresh Artist",
            "connection": "Different sound, with a similar reflective mood.",
            "style": "adventurous", "source_url": "https://example.com/song",
            "source_title": "Fresh Artist releases Fresh Song",
            "source_text": "Dated article about the single.",
        }]
        search.return_value = [{
            "title": "Fresh Song", "artist": "Fresh Artist",
            "id": "recording-id", "score": 98,
            "releases": [{"title": "Fresh Song", "date": "2026-10-01"}],
        }]
        save.return_value = {"status": "saved", "candidate_id": 12}

        result = research_coordinator.discover_from_taste()

        self.assertEqual(result["candidates_saved"], 1)
        self.assertEqual(result["uncertain"], [])
        save.assert_called_once()
        self.assertEqual(evidence.call_count, 2)
        self.assertIn("adventurous", evidence.call_args_list[0].kwargs["source_text"])

    @patch("music_discovery.research_coordinator.save_candidate")
    @patch("music_discovery.research_coordinator.search_recordings")
    @patch("music_discovery.research_coordinator.extract_discovery_candidates")
    @patch("music_discovery.research_coordinator.research_from_taste")
    def test_leaves_weak_or_wrong_identity_for_review(
        self, research, extract, search, save
    ):
        research.return_value = {
            "status": "completed", "plan_status": "ai",
            "unverified_leads": [{"result": {"relevance": "relevant"}}],
            "errors": [],
        }
        extract.return_value = [{
            "title": "Wanted Song", "artist": "Wanted Artist",
        }]
        search.return_value = [{
            "title": "Other Song", "artist": "Other Artist",
            "id": "other-id", "score": 99,
        }]

        result = research_coordinator.discover_from_taste()

        self.assertEqual(result["candidates_saved"], 0)
        self.assertEqual(len(result["uncertain"]), 1)
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
