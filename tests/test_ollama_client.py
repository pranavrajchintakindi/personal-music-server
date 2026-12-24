import unittest
from unittest.mock import Mock, patch

import requests

from music_discovery.ollama_client import chat_json, OllamaError


class OllamaClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            "os.environ",
            {
                "OLLAMA_BASE_URL": "http://100.64.0.1:11434",
                "OLLAMA_MODEL": "qwen3.6:latest",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    @patch("music_discovery.ollama_client.requests.post")
    def test_returns_valid_json(self, post):
        response = Mock()
        response.json.return_value = {
            "message": {"content": '{"summary": "Research complete"}'}
        }
        post.return_value = response

        result = chat_json("System instructions", "Research packet")

        self.assertEqual(result, {"summary": "Research complete"})
        self.assertEqual(post.call_args.kwargs["json"]["model"], "qwen3.6:latest")
        self.assertFalse(post.call_args.kwargs["json"]["stream"])
        self.assertFalse(post.call_args.kwargs["json"]["think"])

    def test_rejects_missing_configuration(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(OllamaError):
                chat_json("System", "User")

    def test_rejects_invalid_server_url(self):
        with patch.dict("os.environ", {"OLLAMA_BASE_URL": "ftp://example.com"}):
            with self.assertRaises(OllamaError):
                chat_json("System", "User")

    def test_rejects_empty_prompts(self):
        with self.assertRaises(ValueError):
            chat_json("", "User")
        with self.assertRaises(ValueError):
            chat_json("System", " ")

    def test_rejects_oversized_prompts(self):
        with self.assertRaises(ValueError):
            chat_json("System", "x" * 12001)

    def test_rejects_invalid_timeout(self):
        with self.assertRaises(ValueError):
            chat_json("System", "User", timeout=0)

    @patch("music_discovery.ollama_client.requests.post")
    def test_handles_connection_failure(self, post):
        post.side_effect = requests.ConnectionError("offline")
        with self.assertRaises(OllamaError):
            chat_json("System", "User")

    @patch("music_discovery.ollama_client.requests.post")
    def test_handles_http_failure(self, post):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError("server error")
        post.return_value = response
        with self.assertRaises(OllamaError):
            chat_json("System", "User")

    @patch("music_discovery.ollama_client.requests.post")
    def test_rejects_invalid_json_content(self, post):
        response = Mock()
        response.json.return_value = {
            "message": {"content": "not JSON"}
        }
        post.return_value = response
        with self.assertRaises(OllamaError):
            chat_json("System", "User")

    @patch("music_discovery.ollama_client.requests.post")
    def test_rejects_non_object_json(self, post):
        response = Mock()
        response.json.return_value = {
            "message": {"content": '["not", "an", "object"]'}
        }
        post.return_value = response
        with self.assertRaises(OllamaError):
            chat_json("System", "User")

    @patch("music_discovery.ollama_client.requests.post")
    def test_rejects_missing_message(self, post):
        response = Mock()
        response.json.return_value = {}
        post.return_value = response
        with self.assertRaises(OllamaError):
            chat_json("System", "User")


if __name__ == "__main__":
    unittest.main()
