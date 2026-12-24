import unittest
from unittest.mock import patch

from music_discovery import relevance_filter


class RelevanceFilterTests(unittest.TestCase):

    @patch("music_discovery.relevance_filter.chat_json")
    def test_classifies_results_and_preserves_original_fields(self, chat):
        chat.return_value = {
            "results": [
                {"id": 0, "classification": "relevant", "reason": "Song discovery."},
                {"id": 1, "classification": "irrelevant", "reason": "Unrelated topic."},
            ]
        }
        original = [
            {"title": "New Japanese music", "url": "https://example.com/1", "content": "Artists"},
            {"title": "Weather report", "url": "https://example.com/2", "content": "Weather"},
        ]

        result = relevance_filter.filter_search_results(original)

        self.assertEqual(result[0]["relevance"], "relevant")
        self.assertEqual(result[1]["relevance"], "irrelevant")
        self.assertEqual(result[0]["url"], original[0]["url"])
        self.assertNotIn("relevance", original[0])

    @patch("music_discovery.relevance_filter.chat_json")
    def test_includes_bounded_research_context_in_model_request(self, chat):
        chat.return_value = {
            "results": [
                {"id": 0, "classification": "relevant", "reason": "Matches query."}
            ]
        }

        relevance_filter.filter_search_results(
            [{"title": "New Ado single", "content": "A recent release."}],
            contexts=[{
                "query": "recent Ado releases",
                "reason": "Find new music from a familiar artist.",
            }],
        )

        payload = chat.call_args.args[1]
        submitted = __import__("json").loads(payload)["results"][0]
        self.assertEqual(submitted["query"], "recent Ado releases")
        self.assertEqual(
            submitted["research_reason"],
            "Find new music from a familiar artist.",
        )

    def test_rejects_context_list_with_wrong_length(self):
        with self.assertRaises(ValueError):
            relevance_filter.filter_search_results(
                [{"title": "Song"}],
                contexts=[],
            )

    @patch("music_discovery.relevance_filter.chat_json")
    def test_missing_classification_becomes_uncertain(self, chat):
        chat.return_value = {"results": []}

        result = relevance_filter.filter_search_results([
            {"title": "Possible music article", "content": ""}
        ])

        self.assertEqual(result[0]["relevance"], "uncertain")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_rejects_invalid_model_classification(self, chat):
        chat.return_value = {
            "results": [
                {"id": 0, "classification": "approved", "reason": "Invalid label."}
            ]
        }

        result = relevance_filter.filter_search_results([
            {"title": "Possible song"}
        ])

        self.assertEqual(result[0]["relevance"], "uncertain")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_ignores_unknown_and_duplicate_ids(self, chat):
        chat.return_value = {
            "results": [
                {"id": 99, "classification": "relevant", "reason": "Unknown."},
                {"id": 0, "classification": "related", "reason": "First."},
                {"id": 0, "classification": "irrelevant", "reason": "Duplicate."},
            ]
        }

        result = relevance_filter.filter_search_results([
            {"title": "Music article"}
        ])

        self.assertEqual(result[0]["relevance"], "related")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_ollama_failure_keeps_results_uncertain(self, chat):
        from music_discovery.ollama_client import OllamaError
        chat.side_effect = OllamaError("Unavailable")

        result = relevance_filter.filter_search_results([
            {"title": "Music article"}
        ])

        self.assertEqual(result[0]["relevance"], "uncertain")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_processes_large_input_in_batches(self, chat):
        chat.side_effect = [
            {"results": [
                {"id": index, "classification": "relevant", "reason": "Music"}
                for index in range(10)
            ]},
            {"results": [
                {"id": index, "classification": "related", "reason": "Music"}
                for index in range(10, 12)
            ]},
        ]

        results = relevance_filter.filter_search_results([
            {"title": f"Music result {index}"} for index in range(12)
        ])

        self.assertEqual(chat.call_count, 2)
        self.assertEqual(len(results), 12)
        self.assertEqual(results[10]["relevance"], "related")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_handles_non_string_search_fields(self, chat):
        chat.return_value = {
            "results": [
                {"id": 0, "classification": "uncertain", "reason": "Missing text."}
            ]
        }

        result = relevance_filter.filter_search_results([
            {"title": None, "content": 123}
        ])

        self.assertEqual(result[0]["relevance"], "uncertain")

    def test_rejects_non_list_input(self):
        with self.assertRaises(ValueError):
            relevance_filter.filter_search_results("not a list")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_skips_non_dictionary_results(self, chat):
        chat.return_value = {"results": []}

        result = relevance_filter.filter_search_results([
            None,
            {"title": "Music article"},
        ])

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["relevance"], "uncertain")
    @patch("music_discovery.relevance_filter.chat_json")
    def test_retries_only_missing_classifications(self, chat):
        chat.side_effect = [
            {"results": [
                {"id": 0, "classification": "relevant", "reason": "Music."}
            ]},
            {"results": [
                {"id": 1, "classification": "related", "reason": "Music guide."}
            ]},
        ]

        results = relevance_filter.filter_search_results([
            {"title": "New song"},
            {"title": "Music guide"},
        ])

        self.assertEqual(chat.call_count, 2)
        self.assertEqual(results[0]["relevance"], "relevant")
        self.assertEqual(results[1]["relevance"], "related")

    @patch("music_discovery.relevance_filter.chat_json")
    def test_does_not_retry_when_ollama_fails(self, chat):
        from music_discovery.ollama_client import OllamaError
        chat.side_effect = OllamaError("Unavailable")

        results = relevance_filter.filter_search_results([
            {"title": "Music article"}
        ])

        self.assertEqual(chat.call_count, 1)
        self.assertEqual(results[0]["relevance"], "uncertain")

if __name__ == "__main__":
    unittest.main()
