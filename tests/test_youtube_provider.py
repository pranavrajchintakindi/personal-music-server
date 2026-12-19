import json
import subprocess
import unittest
from unittest.mock import patch

from music_discovery.youtube_provider import (
    DEFAULT_DENO,
    DEFAULT_YTDLP,
    MAX_RESULTS_LIMIT,
    SEARCH_TIMEOUT,
    YouTubeProviderError,
    search_youtube,
)


class YouTubeSearchTests(unittest.TestCase):
    def setUp(self):
        self.run_patcher = patch(
            "music_discovery.youtube_provider.subprocess.run"
        )
        self.mock_run = self.run_patcher.start()
        self.addCleanup(self.run_patcher.stop)

        self.mock_run.return_value.returncode = 0
        self.mock_run.return_value.stdout = ""

    def test_uses_default_executable_and_normalizes_query(self):
        with patch.dict("os.environ", {}, clear=True):
            with patch(
                "music_discovery.youtube_provider.os.path.isfile",
                return_value=False,
            ):
                search_youtube("  Coldplay Viva la Vida  ", max_results=5)

        self.mock_run.assert_called_once_with(
            [
                DEFAULT_YTDLP,
                "--flat-playlist",
                "--dump-json",
                "--no-warnings",
                "ytsearch5:Coldplay Viva la Vida",
            ],
            capture_output=True,
            text=True,
            timeout=SEARCH_TIMEOUT,
            check=False,
        )

    def test_uses_configured_executable_and_deno(self):
        with patch.dict(
            "os.environ",
            {"YTDLP_PATH": "/custom/yt-dlp", "DENO_PATH": "/custom/deno"},
        ):
            with patch(
                "music_discovery.youtube_provider.os.path.isfile",
                return_value=True,
            ), patch(
                "music_discovery.youtube_provider.os.access",
                return_value=True,
            ):
                search_youtube("music")

        command = self.mock_run.call_args.args[0]
        self.assertEqual(command[0], "/custom/yt-dlp")
        self.assertIn("--js-runtimes", command)
        self.assertIn("deno:/custom/deno", command)

    def test_rejects_invalid_queries(self):
        for query in ("", "   ", None, 123, "x" * 201):
            with self.subTest(query=query):
                with self.assertRaises(ValueError):
                    search_youtube(query)

        self.mock_run.assert_not_called()

    def test_rejects_invalid_result_limits(self):
        for limit in (0, MAX_RESULTS_LIMIT + 1, 1.5, "5", True):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    search_youtube("music", max_results=limit)

        self.mock_run.assert_not_called()

    def test_normalizes_and_filters_results(self):
        entries = [
            {
                "id": "dvgZkm1xWPE",
                "title": "  Coldplay - Viva La Vida  ",
                "channel": "Coldplay",
                "duration": 243,
                "thumbnails": [
                    {"url": "https://example.com/small.jpg"},
                    {"url": "https://example.com/large.jpg"},
                ],
                "channel_is_verified": True,
            },
            {
                "id": "dvgZkm1xWPE",
                "title": "Duplicate",
            },
            {
                "id": "invalid",
                "title": "Invalid ID",
            },
            {
                "id": "MY4eEOB1wSI",
                "title": "Second song",
                "uploader": "Example uploader",
                "duration_string": "4:05",
            },
            {
                "id": "y4zdDXPYo0I",
                "title": "   ",
            },
            None,
        ]

        self.mock_run.return_value.stdout = "\n".join(
            json.dumps(entry) for entry in entries
        ) + "\nnot valid JSON"

        results = search_youtube("Coldplay")

        self.assertEqual(results, [
            {
                "video_id": "dvgZkm1xWPE",
                "title": "Coldplay - Viva La Vida",
                "channel": "Coldplay",
                "duration": "4:03",
                "duration_seconds": 243,
                "thumbnail": "https://example.com/large.jpg",
                "url": "https://www.youtube.com/watch?v=dvgZkm1xWPE",
                "channel_is_verified": True,
            },
            {
                "video_id": "MY4eEOB1wSI",
                "title": "Second song",
                "channel": "Example uploader",
                "duration": "4:05",
                "duration_seconds": None,
                "thumbnail": "",
                "url": "https://www.youtube.com/watch?v=MY4eEOB1wSI",
                "channel_is_verified": None,
            },
        ])

    def test_uses_unknown_defaults_for_missing_metadata(self):
        self.mock_run.return_value.stdout = json.dumps({
            "id": "dvgZkm1xWPE",
            "title": "Song",
        })

        result = search_youtube("Song")[0]

        self.assertEqual(result["channel"], "Unknown channel")
        self.assertEqual(result["duration"], "Unknown")
        self.assertEqual(result["thumbnail"], "")

    def test_respects_max_results(self):
        entries = [
            {"id": video_id, "title": f"Song {index}"}
            for index, video_id in enumerate(
                ("dvgZkm1xWPE", "MY4eEOB1wSI", "y4zdDXPYo0I")
            )
        ]
        self.mock_run.return_value.stdout = "\n".join(
            json.dumps(entry) for entry in entries
        )

        results = search_youtube("music", max_results=2)

        self.assertEqual(len(results), 2)
        self.assertEqual(
            self.mock_run.call_args.args[0][-1],
            "ytsearch2:music",
        )

    def test_returns_empty_list_when_no_results(self):
        self.mock_run.return_value.stdout = ""

        self.assertEqual(search_youtube("unknown song"), [])

    def test_reports_process_failure(self):
        self.mock_run.return_value.returncode = 1

        with self.assertRaisesRegex(YouTubeProviderError, "search failure"):
            search_youtube("music")

    def test_reports_timeout(self):
        self.mock_run.side_effect = subprocess.TimeoutExpired(
            "yt-dlp", SEARCH_TIMEOUT
        )

        with self.assertRaisesRegex(YouTubeProviderError, "timed out"):
            search_youtube("music")

    def test_reports_executable_failure(self):
        self.mock_run.side_effect = FileNotFoundError("yt-dlp missing")

        with self.assertRaisesRegex(YouTubeProviderError, "Could not run"):
            search_youtube("music")


if __name__ == "__main__":
    unittest.main()
