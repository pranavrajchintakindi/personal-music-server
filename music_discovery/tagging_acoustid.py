"""Local audio fingerprinting and read-only AcoustID lookups."""

import subprocess
import time
from pathlib import Path

import requests

from database import get_connection


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"

# Conservative limit: one request at a time, at least 1.1 seconds apart.
REQUEST_INTERVAL = 1.1
_last_request = 0.0


def load_app_key():
    """Read the AcoustID application key without exposing it."""

    if not ENV_FILE.is_file():
        raise FileNotFoundError(".env configuration file not found")

    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        name, value = line.split("=", 1)
        if name.strip() == "ACOUSTID_APP_KEY":
            value = value.strip().strip("'\"")
            if value:
                return value

    raise RuntimeError("ACOUSTID_APP_KEY is missing or empty")


def create_fingerprint(file_path):
    """Generate an audio fingerprint locally. Audio is not uploaded."""

    path = Path(file_path).resolve()

    if not path.is_file() or path.suffix.lower() != ".mp3":
        raise ValueError(f"Not a valid MP3 file: {path}")

    result = subprocess.run(
        ["fpcalc", "-length", "120", str(path)],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )

    values = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()

    if not values.get("FINGERPRINT") or not values.get("DURATION"):
        raise RuntimeError("fpcalc did not return a complete fingerprint")

    return {
        "fingerprint": values["FINGERPRINT"],
        "duration": float(values["DURATION"]),
    }


def lookup_acoustid(fingerprint, duration):
    """Perform a read-only AcoustID lookup with rate limiting and retries."""

    global _last_request

    app_key = load_app_key()

    for attempt in range(5):
        wait = REQUEST_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)

        try:
            # Record the request start time, even if the request fails.
            _last_request = time.monotonic()
            response = requests.get(
                ACOUSTID_URL,
                params={
                    "client": app_key,
                    "fingerprint": fingerprint,
                    "duration": round(duration),
                    "meta": "recordings",
                },
                timeout=30,
            )

            if response.status_code == 429 or response.status_code in (
                500, 502, 503, 504
            ):
                if attempt == 4:
                    response.raise_for_status()

                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else 2 ** (attempt + 1)
                except ValueError:
                    delay = 2 ** (attempt + 1)

                time.sleep(min(delay, 60))
                continue

            response.raise_for_status()
            data = response.json()

            if data.get("status") != "ok":
                raise RuntimeError(
                    f"AcoustID returned status: {data.get('status')}"
                )

            return data.get("results", [])

        except requests.HTTPError:
            # HTTP errors that reach here are not retryable.
            raise
        except requests.RequestException:
            # Retry network errors such as connection failures and timeouts.
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 60))

    return []


def identify_track(track_id, save=False):
    """Identify one library track. Save candidates only when requested."""

    with get_connection() as connection:
        track = connection.execute(
            """
            SELECT id, title, file_path
            FROM tracks
            WHERE id = ? AND file_path IS NOT NULL
            """,
            (track_id,),
        ).fetchone()

    if track is None:
        raise ValueError(f"Library track ID {track_id} was not found")

    file_path = Path(track["file_path"])
    print(f"Track: {track['title']}")
    print(f"Fingerprinting locally: {file_path.name}")

    fingerprint_data = create_fingerprint(file_path)
    results = lookup_acoustid(
        fingerprint_data["fingerprint"],
        fingerprint_data["duration"],
    )

    candidates = {}

    for result in results:
        score = float(result.get("score", 0))

        for recording in result.get("recordings", []):
            recording_id = recording.get("id")
            if not recording_id:
                continue

            artists = recording.get("artists", [])
            artist_names = [
                artist.get("name")
                for artist in artists
                if artist.get("name")
            ]

            candidate = {
                "recording_id": recording_id,
                "score": score,
                "title": recording.get("title"),
                "artist": ", ".join(artist_names) or None,
                "duration_ms": recording.get("duration"),
            }

            previous = candidates.get(recording_id)
            if previous is None or score > previous["score"]:
                candidates[recording_id] = candidate

    ordered = sorted(
        candidates.values(),
        key=lambda item: item["score"],
        reverse=True,
    )

    print(f"\nUnique recording candidates: {len(ordered)}")

    for number, candidate in enumerate(ordered, 1):
        print(
            f"{number}. {candidate['title'] or 'Unknown title'}"
            f" — {candidate['artist'] or 'Unknown artist'}"
            f" | score: {candidate['score']:.3f}"
            f" | recording: {candidate['recording_id']}"
        )

    if not save:
        print("\nDRY RUN: No database changes were made.")
        print("Use save=True only after reviewing this result.")
        return ordered

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO tagging_scans (
                track_id, status, fingerprint_duration, scanned_at,
                updated_at
            )
            VALUES (?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(track_id) DO UPDATE SET
                status = excluded.status,
                fingerprint_duration = excluded.fingerprint_duration,
                error_message = NULL,
                scanned_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                track_id,
                "identified" if ordered else "no_match",
                fingerprint_data["duration"],
            ),
        )

        # Remove outdated, unreviewed AcoustID candidates.
        # Preserve every approved or rejected review decision.
        connection.execute(
            """
            DELETE FROM tagging_candidates
            WHERE track_id = ?
              AND source = 'acoustid'
              AND review_status = 'pending'
            """,
            (track_id,),
        )

        for candidate in ordered:
            score = candidate["score"]

            # Fingerprint similarity is not metadata confidence.
            # MusicBrainz verification will determine confidence later.
            confidence = "unknown"

            connection.execute(
                """
                INSERT INTO tagging_candidates (
                    track_id, source, external_recording_id,
                    match_score, confidence_level, title, artist,
                    duration_ms
                )
                VALUES (?, 'acoustid', ?, ?, ?, ?, ?, ?)
                ON CONFLICT(track_id, source, external_recording_id)
                DO NOTHING
                """,
                (
                    track_id,
                    candidate["recording_id"],
                    score,
                    confidence,
                    candidate["title"],
                    candidate["artist"],
                    candidate["duration_ms"],
                ),
            )

    print("\nCandidates saved for review. No MP3 tags were changed.")
    return ordered
