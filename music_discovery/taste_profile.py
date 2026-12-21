import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .database import DATABASE_PATH


def build_taste_profile():
    """Build a descriptive taste profile without modifying the database."""

    database_uri = DATABASE_PATH.resolve().as_uri() + "?mode=ro"

    with sqlite3.connect(database_uri, uri=True) as connection:
        connection.row_factory = sqlite3.Row

        all_tracks = connection.execute("""
            SELECT * FROM tracks ORDER BY id
        """).fetchall()

        eligible = [
            track for track in all_tracks
            if track["music_origin"] == "human"
            and track["status"] in ("library", "downloaded")
        ]

        eligible_ids = [track["id"] for track in eligible]

        feedback = []
        if eligible_ids:
            placeholders = ",".join("?" for _ in eligible_ids)
            feedback = connection.execute(
                f"""
                SELECT f.feedback_type, f.created_at,
                       t.id AS track_id, t.title, t.artist
                FROM feedback f
                JOIN tracks t ON t.id = f.track_id
                WHERE t.id IN ({placeholders})
                ORDER BY f.created_at
                """,
                eligible_ids,
            ).fetchall()

    def present(value):
        return bool(value and str(value).strip())

    artists = Counter(
        track["artist"].strip()
        for track in eligible
        if present(track["artist"])
    )

    genres = Counter(
        track["genre"].strip()
        for track in eligible
        if present(track["genre"])
    )

    feedback_counts = Counter(row["feedback_type"] for row in feedback)

    metadata_fields = ("title", "artist", "album", "genre")
    metadata_coverage = {
        field: {
            "present": sum(present(track[field]) for track in eligible),
            "missing": sum(not present(track[field]) for track in eligible),
        }
        for field in metadata_fields
    }

    origin_counts = Counter(
        (track["status"], track["music_origin"])
        for track in all_tracks
    )

    return {
        "profile_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "local SQLite database",
        "baseline": {
            "rule": "human-origin tracks with library or downloaded status",
            "eligible_track_count": len(eligible),
            "unique_artist_count": len(artists),
            "tracks": [
                {
                    "id": track["id"],
                    "title": track["title"],
                    "artist": track["artist"],
                    "album": track["album"],
                    "genre": track["genre"],
                    "status": track["status"],
                    "musicbrainz_recording_id": track["musicbrainz_recording_id"],
                }
                for track in eligible
            ],
            "artists": [
                {"artist": artist, "track_count": count}
                for artist, count in artists.most_common()
            ],
            "genres": [
                {"genre": genre, "track_count": count}
                for genre, count in genres.most_common()
            ],
        },
        "feedback": {
            "counts": dict(feedback_counts),
            "records": [dict(row) for row in feedback],
        },
        "metadata_coverage": metadata_coverage,
        "verification": {
            "artist_verified": sum(
                bool(track["artist_verified"]) for track in eligible
            ),
            "musicbrainz_recording_id_present": sum(
                present(track["musicbrainz_recording_id"])
                for track in eligible
            ),
        },
        "source_counts": {
            f"{status}/{origin}": count
            for (status, origin), count in sorted(origin_counts.items())
        },
        "excluded_track_count": len(all_tracks) - len(eligible),
    }


if __name__ == "__main__":
    print(json.dumps(build_taste_profile(), ensure_ascii=False, indent=2))
