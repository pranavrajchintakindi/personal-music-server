"""Read-only MusicBrainz metadata connector for music discovery."""

import re
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests


MUSICBRAINZ_API = "https://musicbrainz.org/ws/2"
USER_AGENT = "PersonalMusicServer/0.1 (https://github.com/pranavrajchintakindi/personal-music-server)"
REQUEST_TIMEOUT = 15
REQUEST_INTERVAL = 1.1
MAX_SEARCH_RESULTS = 25
MAX_RETRIES = 4

_request_lock = threading.Lock()
_last_request = 0.0

_MBID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{12}$"
)


class MusicMetadataError(Exception):
    """Raised when MusicBrainz cannot return usable metadata."""


def _validate_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    return value.strip()


def _validate_mbid(value):
    if not isinstance(value, str) or not _MBID_PATTERN.fullmatch(value):
        raise ValueError("Invalid MusicBrainz ID.")
    return value


def _retry_delay(response, attempt):
    retry_after = response.headers.get("Retry-After", "")

    if retry_after:
        try:
            return max(1.1, min(float(retry_after), 60))
        except ValueError:
            try:
                retry_date = parsedate_to_datetime(retry_after)
                if retry_date.tzinfo is None:
                    retry_date = retry_date.replace(tzinfo=timezone.utc)
                seconds = (
                    retry_date - datetime.now(timezone.utc)
                ).total_seconds()
                return max(1.1, min(seconds, 60))
            except (TypeError, ValueError, OverflowError):
                pass

    return min(2 ** (attempt + 1), 60)


def _request_json(resource, params=None):
    """Make a rate-limited MusicBrainz request with retries."""

    global _last_request

    url = f"{MUSICBRAINZ_API}/{resource.lstrip('/')}"
    request_params = dict(params or {})
    request_params["fmt"] = "json"

    for attempt in range(MAX_RETRIES):
        try:
            # Serialize requests so concurrent callers share one rate limit.
            with _request_lock:
                wait = REQUEST_INTERVAL - (time.monotonic() - _last_request)
                if wait > 0:
                    time.sleep(wait)

                _last_request = time.monotonic()
                response = requests.get(
                    url,
                    params=request_params,
                    headers={"User-Agent": USER_AGENT},
                    timeout=REQUEST_TIMEOUT,
                )

            if response.status_code in (429, 503):
                if attempt == MAX_RETRIES - 1:
                    response.raise_for_status()
                delay = _retry_delay(response, attempt)
                time.sleep(delay)
                continue

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                raise MusicMetadataError(
                    "MusicBrainz returned an unexpected response."
                )

            return payload

        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status not in (429, 503) or attempt == MAX_RETRIES - 1:
                raise MusicMetadataError(
                    f"MusicBrainz HTTP request failed: {exc}"
                ) from exc

        except requests.RequestException as exc:
            if attempt == MAX_RETRIES - 1:
                raise MusicMetadataError(
                    f"MusicBrainz request failed: {exc}"
                ) from exc

        except ValueError as exc:
            raise MusicMetadataError(
                "MusicBrainz returned invalid JSON."
            ) from exc

        time.sleep(min(2 ** (attempt + 1), 60))

    raise MusicMetadataError("MusicBrainz lookup failed after retries.")


def _artist_credit(credit):
    """Normalize MusicBrainz artist-credit data."""

    artists = []
    names = []

    for item in credit or []:
        if not isinstance(item, dict):
            continue

        artist = item.get("artist") or {}
        name = item.get("name") or artist.get("name")

        if name:
            names.append(name)

        if artist.get("id") and name:
            artists.append({
                "id": artist["id"],
                "name": name,
                "sort_name": artist.get("sort-name"),
            })

        join_phrase = item.get("joinphrase", "")
        if join_phrase:
            names.append(join_phrase)

    return {
        "artist": "".join(names).strip() or None,
        "artists": artists,
    }


def _normalize_releases(releases):
    normalized = []

    for release in releases or []:
        if not isinstance(release, dict):
            continue

        normalized.append({
            "id": release.get("id"),
            "title": release.get("title"),
            "date": release.get("date"),
            "country": release.get("country"),
        })

    return normalized


def _normalize_recording(recording):
    credit = _artist_credit(recording.get("artist-credit"))

    genres = sorted(
        (
            {
                "name": item["name"],
                "count": item.get("count", 0),
            }
            for item in recording.get("genres", [])
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and item["name"].strip()
        ),
        key=lambda item: (-item["count"], item["name"].lower()),
    )

    return {
        "id": recording.get("id"),
        "title": recording.get("title"),
        "artist": credit["artist"],
        "artists": credit["artists"],
        "score": recording.get("score"),
        "length_ms": recording.get("length"),
        "releases": _normalize_releases(recording.get("releases")),
        "genres": genres,
    }


def search_recordings(title, artist, limit=10):
    """Search for recordings using a title and artist."""

    title = _validate_text(title, "Title")
    artist = _validate_text(artist, "Artist")

    if not isinstance(limit, int) or not 1 <= limit <= MAX_SEARCH_RESULTS:
        raise ValueError(
            f"limit must be between 1 and {MAX_SEARCH_RESULTS}."
        )

    # Escape Lucene query characters inside quoted field values.
    def escape(value):
        return value.replace("\\", "\\\\").replace('"', '\\"')

    query = f'recording:"{escape(title)}" AND artist:"{escape(artist)}"'

    payload = _request_json(
        "recording/",
        params={
            "query": query,
            "limit": limit,
            "inc": "artist-credits+releases+genres",
        },
    )

    recordings = payload.get("recordings")
    if not isinstance(recordings, list):
        raise MusicMetadataError(
            "MusicBrainz returned an unexpected recording search response."
        )

    return [
        _normalize_recording(item)
        for item in recordings
        if isinstance(item, dict)
    ]


def get_recording(recording_id):
    """Retrieve detailed metadata for one recording."""

    recording_id = _validate_mbid(recording_id)

    payload = _request_json(
        f"recording/{recording_id}",
        params={"inc": "artist-credits+artists+releases+genres"},
    )

    if not payload.get("id"):
        raise MusicMetadataError("MusicBrainz recording ID was missing.")

    return _normalize_recording(payload)


def get_artist(artist_id):
    """Retrieve basic details for one artist."""

    artist_id = _validate_mbid(artist_id)
    payload = _request_json(f"artist/{artist_id}")

    return {
        "id": payload.get("id"),
        "name": payload.get("name"),
        "sort_name": payload.get("sort-name"),
        "type": payload.get("type"),
        "country": payload.get("country"),
        "life_span": payload.get("life-span"),
        "area": (payload.get("area") or {}).get("name"),
    }


def get_release(release_id):
    """Retrieve basic details for one release."""

    release_id = _validate_mbid(release_id)
    payload = _request_json(
        f"release/{release_id}",
        params={"inc": "artist-credits+artists+labels"},
    )

    credit = _artist_credit(payload.get("artist-credit"))
    return {
        "id": payload.get("id"),
        "title": payload.get("title"),
        "artist": credit["artist"],
        "artists": credit["artists"],
        "date": payload.get("date"),
        "country": payload.get("country"),
        "status": payload.get("status"),
        "barcode": payload.get("barcode"),
    }
