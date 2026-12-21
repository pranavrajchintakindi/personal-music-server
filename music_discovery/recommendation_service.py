"""Read-only database integration for taste-aware music recommendations."""

import sqlite3
from datetime import date
from pathlib import Path

from .database import DATABASE_PATH
from . import taste_profile
from .recommendation_ranker import rank_candidates


def _load_candidates(database_path=None):
    """Load eligible candidates and evidence counts without writing."""
    if database_path is None:
        database_path = DATABASE_PATH
    database_uri = Path(database_path).resolve().as_uri() + "?mode=ro"

    with sqlite3.connect(database_uri, uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("""
            SELECT
                c.id,
                c.title,
                c.artist,
                c.album,
                c.release_date,
                c.musicbrainz_recording_id,
                c.musicbrainz_score,
                c.candidate_status,
                (
                    SELECT COUNT(*)
                    FROM candidate_evidence e
                    WHERE e.candidate_id = c.id
                ) AS evidence_count,
                (
                    SELECT COUNT(*)
                    FROM candidate_videos v
                    WHERE v.candidate_id = c.id
                ) AS video_count
            FROM discovery_candidates c
            WHERE c.candidate_status IN ('new', 'reviewed')
            ORDER BY c.id
        """).fetchall()

    return [dict(row) for row in rows]


def get_recommendations(
    limit=10,
    recent_limit=3,
    discovery_limit=7,
    today=None,
):
    """Build and rank recommendations without modifying project data."""
    profile = taste_profile.build_taste_profile()
    candidates = _load_candidates()

    return rank_candidates(
        candidates,
        profile,
        limit=limit,
        recent_limit=recent_limit,
        discovery_limit=discovery_limit,
        today=today,
    )


if __name__ == "__main__":
    import json

    print(json.dumps(get_recommendations(), ensure_ascii=False, indent=2))
