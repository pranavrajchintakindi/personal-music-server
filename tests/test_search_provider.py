import unittest
from unittest.mock import patch

import requests

from music_discovery.search_provider import (
    DEFAULT_SEARCH_URL,
    MAX_RESULTS_LIMIT,
    SEARCH_TIMEOUT,
    SearchProviderError,
    search_web,
)


class SearchWebTests(unittest.TestCase):
    def setUp(self):
        self.http_patcher = patch("music_discovery.search_provider.requests.get")
        self.mock_get = self.http_patcher.start()
        self.addCleanup(self.http_patcher.stop)

        self.response = self.mock_get.return_value
        self.response.json.return_value = {"results": []}

    def test_uses_default_url_and_normalizes_query(self):
        with patch.dict("os.environ", {}, clear=True):
            search_web("  Ado songs  ")

        self.mock_get.assert_called_once_with(
            f"{DEFAULT_SEARCH_URL}/search",
            params={"q": "Ado songs", "format": "json"},
            timeout=SEARCH_TIMEOUT,
        )

    def test_uses_configured_search_url(self):
        with patch.dict("os.environ", {"SEARXNG_URL": "http://localhost:9090/"}):
            search_web("music")

        self.assertEqual(
            self.mock_get.call_args.args[0],
            "http://localhost:9090/search",
        )

    def test_rejects_invalid_queries(self):
        for query in ("", "   ", None, 123):
            with self.subTest(query=query):
                with self.assertRaises(ValueError):
                    search_web(query)

        self.mock_get.assert_not_called()

    def test_rejects_invalid_result_limits(self):
        for limit in (0, MAX_RESULTS_LIMIT + 1, 1.5, "5"):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    search_web("music", max_results=limit)

        self.mock_get.assert_not_called()

    def test_normalizes_and_filters_results(self):
        self.response.json.return_value = {
            "results": [
                {"title": "  First song  ", "url": " https://example.com/1 ",
                 "content": "Details", "engine": "test"},
                {"title": "Duplicate", "url": "https://example.com/1"},
                {"title": "Unsafe", "url": "javascript:alert(1)"},
                {"title": "Relative", "url": "/relative/path"},
                {"title": "   ", "url": "https://example.com/2"},
                {"title": "Missing URL"},
                None,
                {"title": "Second song", "url": "https://example.com/2"},
            ]
        }

        results = search_web("music")

        self.assertEqual(results, [
            {
                "title": "First song",
                "url": "https://example.com/1",
                "content": "Details",
                "engine": "test",
            },
            {
                "title": "Second song",
                "url": "https://example.com/2",
                "content": "",
                "engine": "",
            },
        ])

    def test_respects_max_results(self):
        self.response.json.return_value = {
            "results": [
                {"title": f"Song {i}", "url": f"https://example.com/{i}"}
                for i in range(5)
            ]
        }

        results = search_web("music", max_results=2)

        self.assertEqual(len(results), 2)

    def test_rejects_unexpected_response_shape(self):
        for payload in ([], {}, {"results": "not a list"}):
            with self.subTest(payload=payload):
                self.response.json.return_value = payload
                with self.assertRaises(SearchProviderError):
                    search_web("music")

    def test_reports_invalid_json(self):
        self.response.json.side_effect = ValueError("bad JSON")

        with self.assertRaisesRegex(SearchProviderError, "invalid JSON"):
            search_web("music")

    def test_reports_request_failure(self):
        self.mock_get.side_effect = requests.ConnectionError("test failure")

        with self.assertRaisesRegex(SearchProviderError, "Search request failed"):
            search_web("music")

    def test_reports_http_failure(self):
        self.response.raise_for_status.side_effect = requests.HTTPError("404")

        with self.assertRaisesRegex(SearchProviderError, "Search request failed"):
            search_web("music")


if __name__ == "__main__":
    unittest.main()
