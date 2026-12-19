import os
from urllib.parse import urlparse

import requests


DEFAULT_SEARCH_URL = "http://127.0.0.1:8080"
SEARCH_TIMEOUT = 15
MAX_RESULTS_LIMIT = 20


class SearchProviderError(Exception):
    """Raised when the web search provider cannot return usable results."""


def search_web(query, max_results=10):
    """Search the configured provider and return normalized web results."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query must not be empty.")

    if not isinstance(max_results, int) or not 1 <= max_results <= MAX_RESULTS_LIMIT:
        raise ValueError(f"max_results must be between 1 and {MAX_RESULTS_LIMIT}.")

    base_url = os.environ.get("SEARXNG_URL", DEFAULT_SEARCH_URL).rstrip("/")
    endpoint = f"{base_url}/search"

    try:
        response = requests.get(
            endpoint,
            params={"q": query.strip(), "format": "json"},
            timeout=SEARCH_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except ValueError as exc:
        raise SearchProviderError("Search provider returned invalid JSON.") from exc
    except requests.RequestException as exc:
        raise SearchProviderError(f"Search request failed: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise SearchProviderError("Search provider returned an unexpected response.")

    results = []
    seen_urls = set()

    for item in payload["results"]:
        if not isinstance(item, dict):
            continue

        title = item.get("title")
        url = item.get("url")

        if not isinstance(title, str) or not title.strip():
            continue
        if not isinstance(url, str):
            continue

        normalized_url = url.strip()
        parsed_url = urlparse(normalized_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            continue

        if normalized_url in seen_urls:
            continue

        seen_urls.add(normalized_url)
        results.append({
            "title": title.strip(),
            "url": normalized_url,
            "content": item.get("content") or "",
            "engine": item.get("engine") or "",
        })

        if len(results) >= max_results:
            break

    return results
