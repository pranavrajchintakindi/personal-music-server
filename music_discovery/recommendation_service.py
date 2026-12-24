"""SQLite integration for taste-aware music recommendations."""

import sqlite3
from datetime import date
from pathlib import Path

from .database import DATABASE_PATH
from . import taste_profile
from .recommendation_ranker import rank_candidates
from .candidate_database import initialize_candidate_database
from .database import get_connection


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
                    SELECT f.feedback_type
                    FROM candidate_feedback f
                    WHERE f.candidate_id = c.id
                ) AS user_feedback,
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

    candidates = [dict(row) for row in rows]
    with sqlite3.connect(database_uri, uri=True) as connection:
        connection.row_factory = sqlite3.Row
        for candidate in candidates:
            evidence = connection.execute("""
                SELECT source_type, source_url, source_title, source_text
                FROM candidate_evidence
                WHERE candidate_id = ?
                ORDER BY CASE source_type
                    WHEN 'musicbrainz' THEN 0 ELSE 1 END, id
                LIMIT 5
            """, (candidate["id"],)).fetchall()
            candidate["evidence"] = [dict(item) for item in evidence]
            connection_text = next((
                item["source_text"] for item in evidence
                if isinstance(item["source_text"], str)
                and "Discovery connection (" in item["source_text"]
            ), "")
            candidate["discovery_reason"] = ""
            candidate["discovery_style"] = ""
            if connection_text:
                marker = "Discovery connection ("
                detail = connection_text.split(marker, 1)[1]
                style, separator, reason = detail.partition("): ")
                if separator:
                    candidate["discovery_style"] = style
                    candidate["discovery_reason"] = reason[:240]
    return candidates


def get_recommendations(
    limit=10,
    recent_limit=3,
    discovery_limit=7,
    today=None,
):
    """Build and rank recommendations using the current local taste profile."""
    initialize_candidate_database()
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


def record_candidate_feedback(candidate_id, feedback_type):
    """Store the user's current like/dislike choice for a candidate."""
    if (
        not isinstance(candidate_id, int)
        or isinstance(candidate_id, bool)
        or candidate_id <= 0
    ):
        raise ValueError("Candidate ID must be a positive integer.")
    if feedback_type not in ("like", "dislike", "clear"):
        raise ValueError("Feedback must be like, dislike, or clear.")

    initialize_candidate_database()
    with get_connection() as connection:
        exists = connection.execute(
            "SELECT 1 FROM discovery_candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
        if exists is None:
            raise LookupError("Recommendation candidate does not exist.")
        if feedback_type == "clear":
            connection.execute(
                "DELETE FROM candidate_feedback WHERE candidate_id = ?",
                (candidate_id,),
            )
            return {"candidate_id": candidate_id, "feedback_type": "clear"}
        connection.execute("""
            INSERT INTO candidate_feedback (candidate_id, feedback_type)
            VALUES (?, ?)
            ON CONFLICT(candidate_id) DO UPDATE SET
                feedback_type = excluded.feedback_type,
                updated_at = CURRENT_TIMESTAMP
        """, (candidate_id, feedback_type))
    return {"candidate_id": candidate_id, "feedback_type": feedback_type}


if __name__ == "__main__":
    import json

    print(json.dumps(get_recommendations(), ensure_ascii=False, indent=2))
