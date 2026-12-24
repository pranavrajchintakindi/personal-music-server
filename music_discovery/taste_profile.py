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

        feedback = connection.execute("""
            SELECT f.feedback_type, f.created_at,
                   t.id AS track_id, t.title, t.artist
            FROM feedback f
            JOIN tracks t ON t.id = f.track_id
            WHERE (
                t.music_origin = 'human'
                AND t.status IN ('library', 'downloaded')
            ) OR (
                f.feedback_type = 'save'
                AND t.status = 'downloaded'
            )
            ORDER BY f.created_at
        """).fetchall()
        candidate_feedback = []
        has_candidate_feedback = connection.execute("""
            SELECT 1 FROM sqlite_master
            WHERE type = 'table' AND name = 'candidate_feedback'
        """).fetchone()
        if has_candidate_feedback:
            candidate_feedback = connection.execute("""
                SELECT f.feedback_type, f.created_at,
                       NULL AS track_id, c.title, c.artist
                FROM candidate_feedback f
                JOIN discovery_candidates c ON c.id = f.candidate_id
                WHERE c.candidate_status IN ('new', 'reviewed', 'accepted')
                ORDER BY f.updated_at
            """).fetchall()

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

    feedback = [dict(row) for row in feedback] + [
        dict(row) for row in candidate_feedback
    ]
    feedback_counts = Counter(row["feedback_type"] for row in feedback)
    feedback_artists = {}
    for row in feedback:
        artist = row["artist"]
        feedback_type = row["feedback_type"]
        if present(artist):
            counts = feedback_artists.setdefault(artist.strip(), Counter())
            counts[feedback_type] += 1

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
            "artists": [
                {"artist": artist, "counts": dict(counts)}
                for artist, counts in sorted(
                    feedback_artists.items(),
                    key=lambda item: (-sum(item[1].values()), item[0].casefold()),
                )
            ],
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
