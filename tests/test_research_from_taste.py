import unittest
from unittest.mock import patch

from music_discovery import research_coordinator


class ResearchFromTasteTests(unittest.TestCase):

    @patch("music_discovery.research_coordinator.filter_search_results", side_effect=lambda results, contexts=None: [{**item, "relevance": "relevant", "relevance_reason": "Music discovery"} for item in results])
    @patch("music_discovery.research_coordinator.save_candidate")
    @patch("music_discovery.research_coordinator.search_web")
    @patch("music_discovery.research_coordinator.plan_research")
    def test_collects_and_deduplicates_unverified_leads(
        self, plan, search, save_candidate, filter_results
    ):
        plan.return_value = {
            "status": "ai",
            "summary": "Explore familiar artists.",
            "research_queries": [
                {"query": "new Coldplay music", "reason": "Familiar artist"},
                {"query": "alternative rock discoveries", "reason": "Genre"},
            ],
        }
        search.return_value = [
            {"title": "Result", "url": "https://example.com/song"}
        ]

        result = research_coordinator.research_from_taste()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["plan_status"], "ai")
        self.assertEqual(len(result["unverified_leads"]), 1)
        self.assertEqual(result["unverified_leads"][0]["query"], "new Coldplay music")
        self.assertEqual(result["unverified_leads"][0]["result"]["relevance"], "relevant")
        self.assertEqual(result["unverified_leads"][0]["result"]["relevance_reason"], "Music discovery")
        filter_results.assert_called_once()
        self.assertEqual(
            filter_results.call_args.kwargs["contexts"],
            [{
                "query": "new Coldplay music",
                "reason": "Familiar artist",
            }],
        )
        save_candidate.assert_not_called()

    @patch("music_discovery.research_coordinator.filter_search_results", side_effect=lambda results, contexts=None: results)
    @patch("music_discovery.research_coordinator.search_web")
    @patch("music_discovery.research_coordinator.plan_research")
    def test_continues_after_search_failure(self, plan, search, filter_results):
        plan.return_value = {
            "status": "fallback",
            "summary": "Fallback plan",
            "research_queries": [
                {"query": "first query", "reason": "First"},
                {"query": "second query", "reason": "Second"},
            ],
        }
        search.side_effect = [
            RuntimeError("Search unavailable"),
            [{"title": "Song", "url": "https://example.com/song"}],
        ]

        result = research_coordinator.research_from_taste()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(len(result["unverified_leads"]), 1)

    @patch("music_discovery.research_coordinator.search_web")
    @patch("music_discovery.research_coordinator.plan_research")
    def test_reports_no_results(self, plan, search):
        plan.return_value = {
            "status": "fallback",
            "summary": "Fallback plan",
            "research_queries": [
                {"query": "unknown music", "reason": "Explore"}
            ],
        }
        search.return_value = []

        result = research_coordinator.research_from_taste()

        self.assertEqual(result["status"], "no_results")
        self.assertEqual(result["unverified_leads"], [])

    def test_validates_result_limit(self):
        with self.assertRaises(ValueError):
            research_coordinator.research_from_taste(0)


if __name__ == "__main__":
    unittest.main()
