"""MusicBrainz metadata enrichment for review-based music tagging."""

import time
from datetime import date
from email.utils import parsedate_to_datetime

import requests

from database import get_connection


MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2/recording/"
USER_AGENT = "PersonalMusicServer/0.1 (personal use)"

# Independent MusicBrainz limit: one request per second.
REQUEST_INTERVAL = 1.1
_last_request = 0.0


def lookup_recording(recording_id):
    """Retrieve recording metadata with rate limiting and retries."""

    global _last_request

    url = f"{MUSICBRAINZ_URL}{recording_id}"

    for attempt in range(5):
        wait = REQUEST_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)

        try:
            _last_request = time.monotonic()

            response = requests.get(
                url,
                params={"fmt": "json", "inc": "releases+genres"},
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )

            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == 4:
                    response.raise_for_status()

                retry_after = response.headers.get("Retry-After")
                try:
                    delay = (
                        parsedate_to_datetime(retry_after).timestamp()
                        - time.time()
                        if retry_after and not retry_after.replace(".", "", 1).isdigit()
                        else float(retry_after) if retry_after else 2 ** (attempt + 1)
                    )
                except (TypeError, ValueError, OverflowError):
                    delay = 2 ** (attempt + 1)

                time.sleep(max(1.1, min(delay, 60)))
                continue

            response.raise_for_status()
            return response.json()

        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(min(2 ** (attempt + 1), 60))

    raise RuntimeError("MusicBrainz lookup failed after retries")


def extract_metadata(data):
    """Extract proposed metadata without guessing missing values."""

    releases = data.get("releases", [])

    valid_dates = sorted(
        release.get("date")
        for release in releases
        if release.get("date")
        and len(release["date"]) >= 4
        and release["date"][:4].isdigit()
        and (
            len(release["date"]) == 4
            or (
                len(release["date"]) >= 7
                and release["date"][4] == "-"
                and release["date"][5:7].isdigit()
                and 1 <= int(release["date"][5:7]) <= 12
            )
        )
    )

    # Store only the year. Different regional editions have different
    # release dates, so do not imply one regional date is universal.
    release_date = valid_dates[0][:4] if valid_dates else None

    genres = sorted(
        (
            {
                "name": item["name"].strip(),
                "count": int(item.get("count", 0)),
            }
            for item in data.get("genres", [])
            if item.get("name", "").strip()
        ),
        key=lambda item: (-item["count"], item["name"].lower()),
    )

    primary_genre = genres[0]["name"] if genres else None

    return {
        "title": data.get("title"),
        "release_date": release_date,
        "genre": primary_genre,
        "genres": genres,
        "releases": [
            {
                "title": release.get("title"),
                "date": release.get("date"),
                "country": release.get("country"),
            }
            for release in releases
        ],
    }


def enrich_candidate(candidate_id, save=False):
    """Enrich one pending candidate. Database saving is opt-in."""

    with get_connection() as connection:
        candidate = connection.execute(
            """
            SELECT id, track_id, external_recording_id,
                   title, artist, album, review_status
            FROM tagging_candidates
            WHERE id = ? AND source = 'acoustid'
            """,
            (candidate_id,),
        ).fetchone()

    if candidate is None:
        raise ValueError(f"AcoustID candidate {candidate_id} not found")

    if candidate["review_status"] != "pending":
        raise ValueError("Only pending candidates can be enriched")

    recording_id = candidate["external_recording_id"]
    if not recording_id:
        raise ValueError("Candidate has no MusicBrainz recording ID")

    print(f"Candidate: {candidate['title']} — {candidate['artist']}")
    print(f"MusicBrainz recording: {recording_id}")

    data = lookup_recording(recording_id)
    metadata = extract_metadata(data)

    proposed = {
        "title": metadata["title"] or candidate["title"],
        "artist": candidate["artist"],
        "album": candidate["album"],
        "release_date": metadata["release_date"],
        "genre": metadata["genre"],
    }

    print("\nPROPOSED METADATA:")
    for field, value in proposed.items():
        print(f"{field}: {value or 'Not available'}")

    print("\nGENRE EVIDENCE:")
    for genre in metadata["genres"]:
        print(f"{genre['name']}: {genre['count']}")

    print("\nRELEASE DATE EVIDENCE:")
    for release in metadata["releases"]:
        print(release)

    if not save:
        print("\nDRY RUN: No database changes were made.")
        return proposed

    with get_connection() as connection:
        result = connection.execute(
            """
            UPDATE tagging_candidates
            SET title = ?,
                release_date = ?,
                genre = ?,
                metadata_source = 'musicbrainz',
                verified_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND review_status = 'pending'
            """,
            (
                proposed["title"],
                proposed["release_date"],
                proposed["genre"],
                candidate_id,
            ),
        )

        if result.rowcount != 1:
            raise RuntimeError(
                "Candidate was not updated; it may no longer be pending"
            )

    print("\nMetadata proposals saved. MP3 tags were NOT changed.")
    return proposed


if __name__ == "__main__":
    print("Import this module and call enrich_candidate(candidate_id).")
