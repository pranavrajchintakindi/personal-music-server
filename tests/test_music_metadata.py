import unittest
from unittest.mock import patch

import requests

from music_discovery import music_metadata as metadata


VALID_ID = "12345678-1234-1234-1234-123456789abc"


class MusicMetadataTests(unittest.TestCase):
    def setUp(self):
        self.request_patcher = patch(
            "music_discovery.music_metadata._request_json"
        )
        self.mock_request = self.request_patcher.start()
        self.addCleanup(self.request_patcher.stop)

    def test_rejects_invalid_search_inputs(self):
        for title, artist in (
            ("", "Ado"),
            ("Song", ""),
            (None, "Ado"),
            ("Song", None),
            (123, "Ado"),
        ):
            with self.subTest(title=title, artist=artist):
                with self.assertRaises(ValueError):
                    metadata.search_recordings(title, artist)

        self.mock_request.assert_not_called()

    def test_rejects_invalid_search_limits(self):
        for limit in (0, 26, 1.5, "5"):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    metadata.search_recordings("Song", "Artist", limit)

        self.mock_request.assert_not_called()

    def test_searches_with_title_and_artist(self):
        self.mock_request.return_value = {"recordings": []}

        result = metadata.search_recordings("  Song  ", "  Artist  ", 5)

        self.assertEqual(result, [])
        self.mock_request.assert_called_once_with(
            "recording/",
            params={
                "query": 'recording:"Song" AND artist:"Artist"',
                "limit": 5,
                "inc": "artist-credits+releases+genres",
            },
        )

    def test_escapes_search_query_quotes_and_backslashes(self):
        self.mock_request.return_value = {"recordings": []}

        metadata.search_recordings('Song "Live"', r"A\B")

        query = self.mock_request.call_args.kwargs["params"]["query"]
        self.assertEqual(
            query,
            'recording:"Song \\"Live\\"" AND artist:"A\\\\B"',
        )

    def test_normalizes_recording_results(self):
        self.mock_request.return_value = {
            "recordings": [
                {
                    "id": VALID_ID,
                    "title": "Example Song",
                    "score": "98",
                    "length": 210000,
                    "artist-credit": [
                        {
                            "name": "Example Artist",
                            "artist": {
                                "id": VALID_ID,
                                "name": "Example Artist",
                                "sort-name": "Artist, Example",
                            },
                            "joinphrase": " feat. ",
                        },
                        {"name": "Guest"},
                    ],
                    "releases": [
                        {
                            "id": VALID_ID,
                            "title": "Example Album",
                            "date": "2025-01-01",
                            "country": "IN",
                        }
                    ],
                    "genres": [
                        {"name": "pop", "count": 3},
                        {"name": "rock", "count": 8},
                        {"name": "pop", "count": 1},
                        {"name": " ", "count": 10},
                    ],
                },
                None,
            ]
        }

        result = metadata.search_recordings("Example Song", "Example Artist")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Example Song")
        self.assertEqual(result[0]["artist"], "Example Artist feat. Guest")
        self.assertEqual(result[0]["score"], "98")
        self.assertEqual(result[0]["length_ms"], 210000)
        self.assertEqual(
            result[0]["artists"],
            [{
                "id": VALID_ID,
                "name": "Example Artist",
                "sort_name": "Artist, Example",
            }],
        )
        self.assertEqual(
            result[0]["releases"][0]["title"],
            "Example Album",
        )
        self.assertEqual(
            result[0]["genres"],
            [
                {"name": "rock", "count": 8},
                {"name": "pop", "count": 3},
                {"name": "pop", "count": 1},
            ],
        )

    def test_rejects_unexpected_search_response(self):
        for payload in ({}, {"recordings": "invalid"}):
            with self.subTest(payload=payload):
                self.mock_request.return_value = payload
                with self.assertRaises(metadata.MusicMetadataError):
                    metadata.search_recordings("Song", "Artist")

    def test_validates_recording_id_before_request(self):
        for recording_id in ("invalid", "", None, "../artist/123"):
            with self.subTest(recording_id=recording_id):
                with self.assertRaises(ValueError):
                    metadata.get_recording(recording_id)

        self.mock_request.assert_not_called()

    def test_get_recording_normalizes_details(self):
        self.mock_request.return_value = {
            "id": VALID_ID,
            "title": "Example Song",
            "artist-credit": [
                {
                    "name": "Example Artist",
                    "artist": {
                        "id": VALID_ID,
                        "name": "Example Artist",
                        "sort-name": "Artist, Example",
                    },
                }
            ],
            "genres": [{"name": "rock", "count": 4}],
            "releases": [{"id": VALID_ID, "title": "Album"}],
        }

        result = metadata.get_recording(VALID_ID)

        self.assertEqual(result["id"], VALID_ID)
        self.assertEqual(result["artist"], "Example Artist")
        self.assertEqual(result["genres"], [{"name": "rock", "count": 4}])
        self.mock_request.assert_called_once_with(
            f"recording/{VALID_ID}",
            params={"inc": "artist-credits+artists+releases+genres"},
        )

    def test_get_recording_rejects_missing_id(self):
        self.mock_request.return_value = {"title": "Song"}

        with self.assertRaisesRegex(metadata.MusicMetadataError, "ID was missing"):
            metadata.get_recording(VALID_ID)

    def test_get_artist_normalizes_details(self):
        self.mock_request.return_value = {
            "id": VALID_ID,
            "name": "Example Artist",
            "sort-name": "Artist, Example",
            "type": "Person",
            "country": "JP",
            "life-span": {"begin": "2000"},
            "area": {"name": "Japan"},
        }

        result = metadata.get_artist(VALID_ID)

        self.assertEqual(result["name"], "Example Artist")
        self.assertEqual(result["area"], "Japan")
        self.assertEqual(result["life_span"], {"begin": "2000"})
        self.mock_request.assert_called_once_with(
            f"artist/{VALID_ID}"
        )

    def test_get_release_normalizes_details(self):
        self.mock_request.return_value = {
            "id": VALID_ID,
            "title": "Example Album",
            "artist-credit": [
                {
                    "name": "Example Artist",
                    "artist": {"id": VALID_ID, "name": "Example Artist"},
                }
            ],
            "date": "2025",
            "country": "IN",
            "status": "Official",
            "barcode": "123456789",
        }

        result = metadata.get_release(VALID_ID)

        self.assertEqual(result["title"], "Example Album")
        self.assertEqual(result["artist"], "Example Artist")
        self.assertEqual(result["country"], "IN")
        self.assertEqual(
            self.mock_request.call_args.args[0],
            f"release/{VALID_ID}",
        )

    def test_validates_artist_and_release_ids(self):
        for function in (metadata.get_artist, metadata.get_release):
            with self.subTest(function=function.__name__):
                with self.assertRaises(ValueError):
                    function("not-a-valid-id")

        self.mock_request.assert_not_called()


class MusicMetadataRequestTests(unittest.TestCase):
    def setUp(self):
        self.get_patcher = patch("music_discovery.music_metadata.requests.get")
        self.mock_get = self.get_patcher.start()
        self.addCleanup(self.get_patcher.stop)

        self.sleep_patcher = patch("music_discovery.music_metadata.time.sleep")
        self.mock_sleep = self.sleep_patcher.start()
        self.addCleanup(self.sleep_patcher.stop)

        self.monotonic_patcher = patch(
            "music_discovery.music_metadata.time.monotonic",
            return_value=100,
        )
        self.monotonic_patcher.start()
        self.addCleanup(self.monotonic_patcher.stop)

        self.last_request_patcher = patch(
            "music_discovery.music_metadata._last_request",
            0,
        )
        self.last_request_patcher.start()
        self.addCleanup(self.last_request_patcher.stop)

        self.response = self.mock_get.return_value
        self.response.status_code = 200
        self.response.json.return_value = {"id": VALID_ID}

    def test_sends_json_request_with_user_agent_and_timeout(self):
        result = metadata._request_json("recording/")

        self.assertEqual(result, {"id": VALID_ID})
        self.mock_get.assert_called_once_with(
            f"{metadata.MUSICBRAINZ_API}/recording/",
            params={"fmt": "json"},
            headers={"User-Agent": metadata.USER_AGENT},
            timeout=metadata.REQUEST_TIMEOUT,
        )

    def test_applies_request_interval(self):
        with patch(
            "music_discovery.music_metadata.time.monotonic",
            side_effect=[100, 100, 100.5, 100.5],
        ):
            with patch(
                "music_discovery.music_metadata._last_request",
                99.5,
            ):
                metadata._request_json("recording/")

        self.mock_sleep.assert_called_once_with(
            metadata.REQUEST_INTERVAL - 0.5
        )

    def test_retries_rate_limit_response(self):
        rate_limited = self.mock_get.return_value
        rate_limited.status_code = 429
        rate_limited.headers = {"Retry-After": "2"}

        successful = type("Response", (), {
            "status_code": 200,
            "raise_for_status": lambda self: None,
            "json": lambda self: {"id": VALID_ID},
        })()

        self.mock_get.side_effect = [rate_limited, successful]

        with patch(
            "music_discovery.music_metadata._retry_delay",
            return_value=2,
        ):
            result = metadata._request_json("recording/")

        self.assertEqual(result, {"id": VALID_ID})
        self.assertEqual(self.mock_get.call_count, 2)
        self.mock_sleep.assert_any_call(2)

    def test_retries_service_unavailable_response(self):
        unavailable = self.mock_get.return_value
        unavailable.status_code = 503
        unavailable.headers = {"Retry-After": "2"}

        successful = type("Response", (), {
            "status_code": 200,
            "raise_for_status": lambda self: None,
            "json": lambda self: {"id": VALID_ID},
        })()

        self.mock_get.side_effect = [unavailable, successful]

        with patch(
            "music_discovery.music_metadata._retry_delay",
            return_value=2,
        ):
            result = metadata._request_json("recording/")

        self.assertEqual(result, {"id": VALID_ID})
        self.assertEqual(self.mock_get.call_count, 2)
        self.mock_sleep.assert_any_call(2)

    def test_reports_http_failure(self):
        self.response.status_code = 404
        self.response.raise_for_status.side_effect = requests.HTTPError("404")

        with self.assertRaises(metadata.MusicMetadataError):
            metadata._request_json("recording/")

    def test_reports_connection_failure(self):
        self.mock_get.side_effect = requests.ConnectionError("offline")

        with self.assertRaisesRegex(
            metadata.MusicMetadataError,
            "MusicBrainz request failed",
        ):
            metadata._request_json("recording/")

        self.assertEqual(self.mock_get.call_count, metadata.MAX_RETRIES)

    def test_reports_invalid_json(self):
        self.response.json.side_effect = ValueError("bad JSON")

        with self.assertRaisesRegex(
            metadata.MusicMetadataError,
            "invalid JSON",
        ):
            metadata._request_json("recording/")

    def test_rejects_non_object_json(self):
        self.response.json.return_value = []

        with self.assertRaisesRegex(
            metadata.MusicMetadataError,
            "unexpected response",
        ):
            metadata._request_json("recording/")


if __name__ == "__main__":
    unittest.main()
