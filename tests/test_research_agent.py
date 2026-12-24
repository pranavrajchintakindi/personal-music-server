import json
import unittest
from unittest.mock import patch

from music_discovery import research_agent


def sample_profile():
    return {
        "baseline": {
            "eligible_track_count": 12,
            "tracks": [
                {"id": 987, "title": "Private Song", "artist": "Private Artist",
                 "musicbrainz_recording_id": "private-recording-id"}
            ],
            "artists": [
                {"artist": "Coldplay", "track_count": 5},
                {"artist": "Adele", "track_count": 3},
            ],
            "genres": [
                {"genre": "Alternative Rock", "track_count": 6},
                {"genre": "Pop", "track_count": 4},
            ],
        },
        "feedback": {
            "counts": {"like": 8, "dislike": 2},
            "records": [
                {"track_id": 987, "title": "Private Song"}
            ],
        },
    }


class ResearchAgentTests(unittest.TestCase):
    @patch("music_discovery.research_agent.chat_json")
    def test_extracts_only_bounded_evidence_linked_suggestions(self, chat):
        chat.return_value = {"candidates": [
            {"title": "New Song", "artist": "New Artist", "lead_id": 0,
             "connection": "Bright vocal harmonies connect to your pop favorites.",
             "style": "adventurous"},
            {"title": "Invented", "artist": "Artist", "lead_id": 9,
             "connection": "Unsupported", "style": "adventurous"},
        ]}
        leads = [{"query": "emerging pop", "result": {
            "title": "New Artist announces New Song", "content": "A new single.",
            "url": "https://example.com/new-song", "relevance": "relevant",
        }}]

        result = research_agent.extract_discovery_candidates(leads)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "New Song")
        self.assertEqual(result[0]["source_url"], "https://example.com/new-song")

    @patch("music_discovery.research_agent.chat_json")
    def test_does_not_extract_from_uncertain_research(self, chat):
        result = research_agent.extract_discovery_candidates([{
            "result": {"title": "Possibly music", "relevance": "uncertain"}
        }])

        self.assertEqual(result, [])
        chat.assert_not_called()

    @patch("music_discovery.research_agent.chat_json")
    def test_can_extract_explicit_tracks_from_related_discovery_sources(self, chat):
        chat.return_value = {"candidates": []}
        result = research_agent.extract_discovery_candidates([{
            "query": "new artists",
            "result": {
                "title": "New artist guide naming a track and performer",
                "content": "Background and discovery resource.",
                "url": "https://example.com/guide",
                "relevance": "related",
            },
        }])

        self.assertEqual(result, [])
        chat.assert_called_once()

    @patch("music_discovery.research_agent.chat_json")
    def test_extraction_balances_query_sources_and_bounds_model_input(self, chat):
        chat.return_value = {"candidates": []}
        leads = []
        for query_index in range(5):
            for result_index in range(10):
                leads.append({
                    "query": f"discovery query {query_index}",
                    "result": {
                        "title": f"Article {query_index}-{result_index}",
                        "content": "Music discovery evidence. " * 20,
                        "url": f"https://example.com/{query_index}-{result_index}",
                        "relevance": "relevant",
                    },
                })

        research_agent.extract_discovery_candidates(leads)

        payload = json.loads(chat.call_args.args[1])
        self.assertLessEqual(len(payload["results"]), 40)
        self.assertLessEqual(len(chat.call_args.args[1]), 9000)
        self.assertEqual(
            {item["query"] for item in payload["results"]},
            {f"discovery query {index}" for index in range(5)},
        )

    def test_safe_summary_excludes_track_records_and_ids(self):
        summary = research_agent.build_safe_taste_summary(sample_profile())

        self.assertEqual(summary["eligible_track_count"], 12)
        self.assertEqual(summary["top_artists"][0]["artist"], "Coldplay")
        self.assertEqual(summary["feedback_counts"]["like"], 8)

        serialized = str(summary)
        self.assertNotIn("Private Song", serialized)
        self.assertNotIn("Private Artist", serialized)
        self.assertNotIn("987", serialized)
        self.assertNotIn("private-recording-id", serialized)
        self.assertNotIn("records", serialized)

    def test_rejects_invalid_profile(self):
        with self.assertRaises(ValueError):
            research_agent.build_safe_taste_summary({})

    def test_fallback_uses_artists_and_genres(self):
        summary = research_agent.build_safe_taste_summary(sample_profile())
        queries = research_agent._fallback_queries(summary)

        self.assertEqual(len(queries), 5)
        self.assertIn("Coldplay", queries[0]["query"])
        self.assertIn("Alternative Rock", queries[3]["query"])
        self.assertIn("Pop", queries[4]["query"])
        self.assertEqual(
            len({item["query"].casefold() for item in queries}),
            len(queries),
        )

    def test_fallback_fills_discovery_directions_without_genres(self):
        profile = sample_profile()
        profile["baseline"]["genres"] = []

        summary = research_agent.build_safe_taste_summary(profile)
        queries = research_agent._fallback_queries(summary)

        self.assertEqual(len(queries), 5)
        self.assertIn("Coldplay", queries[0]["query"])
        self.assertTrue(any("similar to" in item["query"] for item in queries))
        self.assertTrue(any("emerging" in item["query"] for item in queries))
        self.assertTrue(all("Alternative Rock" not in item["query"] for item in queries))

    def test_fallback_uses_more_artist_anchors_without_genres(self):
        summary = research_agent.build_safe_taste_summary(sample_profile())
        summary["top_genres"] = []
        summary["top_artists"] = [
            {"artist": "Artist One", "count": 6},
            {"artist": "Artist Two", "count": 5},
            {"artist": "Artist Three", "count": 4},
            {"artist": "Artist Four", "count": 3},
        ]

        queries = research_agent._fallback_queries(summary)
        combined = " ".join(item["query"] for item in queries)

        self.assertEqual(len(queries), 5)
        for artist in ("Artist One", "Artist Two", "Artist Three", "Artist Four"):
            self.assertIn(artist, combined)

    def test_initial_live_queries_cover_artist_genre_and_discovery(self):
        summary = research_agent.build_safe_taste_summary(sample_profile())
        queries = research_agent._initial_live_queries(summary)
        combined = " ".join(item["query"] for item in queries)

        self.assertEqual(len(queries), 3)
        self.assertIn(str(research_agent.date.today().year), combined)
        self.assertIn("Coldplay", queries[0]["query"])
        self.assertIn("Alternative Rock", queries[1]["query"])
        self.assertIn("Adele", queries[2]["query"])

    def test_initial_live_queries_work_without_artists(self):
        summary = research_agent.build_safe_taste_summary(sample_profile())
        summary["top_artists"] = []

        queries = research_agent._initial_live_queries(summary)

        self.assertTrue(queries)
        self.assertTrue(all("Alternative Rock" in item["query"]
                            or "Pop" in item["query"]
                            for item in queries))

    def test_validates_model_plan(self):
        result = research_agent._validate_plan({
            "summary": "Explore familiar and new music.",
            "research_queries": [
                {
                    "query": "new Coldplay releases",
                    "reason": "Explore a familiar artist.",
                }
            ],
        })

        self.assertEqual(len(result["research_queries"]), 1)
        self.assertEqual(result["research_queries"][0]["query"],
                         "new Coldplay releases")

    def test_rejects_unsafe_and_duplicate_queries(self):
        result = research_agent._validate_plan({
            "summary": "Test",
            "research_queries": [
                {"query": "new music", "reason": "Discover music."},
                {"query": "NEW MUSIC", "reason": "Duplicate."},
                {"query": "https://example.com", "reason": "URL."},
                {"query": "x" * 201, "reason": "Too long."},
                {"query": "valid query", "reason": ""},
            ],
        })

        self.assertEqual(len(result["research_queries"]), 1)
        self.assertEqual(result["research_queries"][0]["query"], "new music")

    def test_rejects_unusable_model_output(self):
        self.assertIsNone(research_agent._validate_plan({
            "research_queries": []
        }))
        self.assertIsNone(research_agent._validate_plan([]))

    @patch("music_discovery.research_agent.chat_json")
    @patch("music_discovery.research_agent.search_web")
    def test_sends_safe_taste_and_live_results_to_ollama(self, search, chat):
        search.return_value = [{
            "title": "Current music discoveries",
            "url": "https://music.example.com/news",
            "content": "Recent artist releases and music news.",
            "engine": "test",
        }]
        chat.return_value = {
            "summary": "Explore new music.",
            "research_queries": [
                {"query": "new Coldplay releases",
                 "reason": "Explore a familiar artist."}
            ],
        }

        result = research_agent.plan_research(sample_profile())

        self.assertEqual(result["status"], "ai")
        sent_prompt = chat.call_args.args[1]
        self.assertIn("current_date", sent_prompt)
        self.assertIn("live_search_results", sent_prompt)
        self.assertIn("Current music discoveries", sent_prompt)
        self.assertNotIn("Private Song", sent_prompt)
        self.assertNotIn("Private Artist", sent_prompt)
        self.assertNotIn("987", sent_prompt)

    @patch("music_discovery.research_agent.chat_json")
    @patch("music_discovery.research_agent.search_web")
    def test_still_calls_ollama_when_preliminary_search_has_no_results(self, search, chat):
        search.return_value = []
        chat.return_value = {
            "summary": "Explore new music.",
            "research_queries": [
                {"query": "emerging artists", "reason": "Find discoveries."}
            ],
        }

        updates = []
        result = research_agent.plan_research(
            sample_profile(), progress_callback=updates.append
        )

        self.assertEqual(result["status"], "ai")
        chat.assert_called_once()
        self.assertEqual(result["research_queries"][0]["query"], "emerging artists")
        self.assertTrue(any("Sending" in update and "Windows Ollama" in update
                            for update in updates))

    def test_sanitizes_and_bounds_live_results(self):
        results = research_agent._sanitize_live_results([{
            "title": "  Live result  ",
            "url": "https://music.example.com/article",
            "content": "A" * 1000,
            "engine": "test",
        }])

        self.assertEqual(results[0]["title"], "Live result")
        self.assertEqual(results[0]["source_domain"], "music.example.com")
        self.assertEqual(results[0]["search_query"], "")
        self.assertEqual(len(results[0]["description"]), 600)
        self.assertNotIn("url", results[0])

    @patch("music_discovery.research_agent.chat_json")
    @patch("music_discovery.research_agent.search_web")
    def test_falls_back_when_ollama_is_unavailable(self, search, chat):
        from music_discovery.ollama_client import OllamaError
        search.return_value = [{"title": "Live result", "url": "https://example.com"}]
        chat.side_effect = OllamaError("offline")

        result = research_agent.plan_research(sample_profile())

        self.assertEqual(result["status"], "fallback")
        self.assertIn("did not answer", result["ai_message"])
        self.assertGreater(len(result["research_queries"]), 0)

    @patch("music_discovery.research_agent.chat_json")
    @patch("music_discovery.research_agent.search_web")
    def test_falls_back_when_model_output_is_invalid(self, search, chat):
        search.return_value = [{"title": "Live result", "url": "https://example.com"}]
        chat.return_value = {"unexpected": "format"}

        result = research_agent.plan_research(sample_profile())

        self.assertEqual(result["status"], "fallback")

    @patch("music_discovery.research_agent.chat_json")
    def test_handles_empty_taste_profile(self, chat):
        chat.side_effect = Exception("Should not call Ollama")

        result = research_agent.plan_research({
            "baseline": {
                "eligible_track_count": 0,
                "artists": [],
                "genres": [],
            },
            "feedback": {"counts": {}},
        })

        self.assertEqual(result["status"], "fallback")
        self.assertEqual(result["research_queries"], [])


if __name__ == "__main__":
    unittest.main()
