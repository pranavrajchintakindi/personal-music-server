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
    def test_sends_only_safe_summary_to_ollama(self, chat):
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
        self.assertNotIn("Private Song", sent_prompt)
        self.assertNotIn("Private Artist", sent_prompt)
        self.assertNotIn("987", sent_prompt)

    @patch("music_discovery.research_agent.chat_json")
    def test_falls_back_when_ollama_is_unavailable(self, chat):
        from music_discovery.ollama_client import OllamaError
        chat.side_effect = OllamaError("offline")

        result = research_agent.plan_research(sample_profile())

        self.assertEqual(result["status"], "fallback")
        self.assertGreater(len(result["research_queries"]), 0)

    @patch("music_discovery.research_agent.chat_json")
    def test_falls_back_when_model_output_is_invalid(self, chat):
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
