"""Small, fail-safe client for a private Ollama server."""

import json
import os
from urllib.parse import urlparse

import requests


class OllamaError(Exception):
    """Raised when Ollama is unavailable or returns an invalid response."""


def chat_json(system_prompt, user_prompt, timeout=180):
    """Send bounded prompts to Ollama and return its JSON response."""

    base_url = os.environ.get("OLLAMA_BASE_URL", "").strip().rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", "").strip()

    if not base_url or not model:
        raise OllamaError("Ollama configuration is missing.")

    parsed = urlparse(base_url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise OllamaError("OLLAMA_BASE_URL is invalid.")

    if not isinstance(system_prompt, str) or not system_prompt.strip():
        raise ValueError("System prompt must not be empty.")

    if not isinstance(user_prompt, str) or not user_prompt.strip():
        raise ValueError("User prompt must not be empty.")

    if len(system_prompt) > 12000 or len(user_prompt) > 12000:
        raise ValueError("Prompt exceeds the 12,000-character limit.")

    if (
        not isinstance(timeout, (int, float))
        or isinstance(timeout, bool)
        or not 1 <= timeout <= 300
    ):
        raise ValueError("Timeout must be between 1 and 300 seconds.")

    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        response = requests.post(
            f"{base_url}/api/chat",
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise OllamaError("Ollama request failed.") from exc

    if not isinstance(data, dict):
        raise OllamaError("Ollama returned an invalid response.")

    message = data.get("message")
    content = message.get("content") if isinstance(message, dict) else None

    if not isinstance(content, str) or not content.strip():
        raise OllamaError("Ollama returned no message content.")

    try:
        result = json.loads(content)
    except json.JSONDecodeError as exc:
        raise OllamaError("Ollama did not return valid JSON.") from exc

    if not isinstance(result, dict):
        raise OllamaError("Ollama JSON response must be an object.")

    return result
