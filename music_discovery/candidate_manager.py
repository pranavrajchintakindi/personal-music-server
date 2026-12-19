"""Safely match and store music discovery candidates."""

from .database import get_connection
from .candidate_database import initialize_candidate_database
from .candidate_normalizer import normalize_candidate, normalize_text


def find_candidate_matches(connection, normalized, musicbrainz_recording_id=None):
    """Find exact MusicBrainz matches and possible title/artist matches."""

    matches = {
        "library_exact": None,
        "candidate_exact": None,
        "library_possible": [],
        "candidate_possible": [],
    }

    if musicbrainz_recording_id:
        matches["library_exact"] = connection.execute(
            """
            SELECT id, title, artist
            FROM tracks
            WHERE musicbrainz_recording_id = ?
            LIMIT 1
            """,
            (musicbrainz_recording_id,),
        ).fetchone()

        matches["candidate_exact"] = connection.execute(
            """
            SELECT id, title, artist
            FROM discovery_candidates
            WHERE musicbrainz_recording_id = ?
            LIMIT 1
            """,
            (musicbrainz_recording_id,),
        ).fetchone()

    library_rows = connection.execute(
        """
        SELECT id, title, artist, status
        FROM tracks
        WHERE artist IS NOT NULL
        """
    ).fetchall()

    matches["library_possible"] = [
        row for row in library_rows
        if normalize_text(row["title"]) == normalized["normalized_title"]
        and normalize_text(row["artist"]) == normalized["normalized_artist"]
    ][:20]

    matches["candidate_possible"] = connection.execute(
        """
        SELECT id, title, artist, candidate_status
        FROM discovery_candidates
        WHERE normalized_title = ?
          AND normalized_artist = ?
        LIMIT 20
        """,
        (normalized["normalized_title"], normalized["normalized_artist"]),
    ).fetchall()

    return matches


def save_candidate(
    title,
    artist,
    album=None,
    release_date=None,
    musicbrainz_recording_id=None,
    musicbrainz_score=None,
):
    """Save a candidate unless its exact recording already exists."""

    normalized = normalize_candidate(title, artist)

    if musicbrainz_recording_id is not None:
        if not isinstance(musicbrainz_recording_id, str) or not musicbrainz_recording_id.strip():
            raise ValueError("MusicBrainz recording ID must be a non-empty string.")

        musicbrainz_recording_id = musicbrainz_recording_id.strip()

    if musicbrainz_score is not None:
        if isinstance(musicbrainz_score, bool) or not isinstance(musicbrainz_score, int):
            raise ValueError("MusicBrainz score must be an integer from 0 to 100.")

        if not 0 <= musicbrainz_score <= 100:
            raise ValueError("MusicBrainz score must be from 0 to 100.")

    initialize_candidate_database()

    with get_connection() as connection:
        matches = find_candidate_matches(
            connection,
            normalized,
            musicbrainz_recording_id,
        )

        if matches["library_exact"]:
            return {
                "status": "already_in_library",
                "track_id": matches["library_exact"]["id"],
            }

        if matches["candidate_exact"]:
            return {
                "status": "already_saved",
                "candidate_id": matches["candidate_exact"]["id"],
            }

        cursor = connection.execute(
            """
            INSERT INTO discovery_candidates (
                title, artist, normalized_title, normalized_artist,
                album, release_date, musicbrainz_recording_id,
                musicbrainz_score
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalized["title"],
                normalized["artist"],
                normalized["normalized_title"],
                normalized["normalized_artist"],
                album,
                release_date,
                musicbrainz_recording_id,
                musicbrainz_score,
            ),
        )

        return {
            "status": "saved",
            "candidate_id": cursor.lastrowid,
            "possible_library_matches": [
                dict(row) for row in matches["library_possible"]
            ],
            "possible_candidate_matches": [
                dict(row) for row in matches["candidate_possible"]
            ],
        }
