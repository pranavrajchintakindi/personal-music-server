"""Store research evidence and YouTube videos for discovery candidates."""

from urllib.parse import parse_qs, urlsplit

from .database import get_connection
from .candidate_database import initialize_candidate_database
from .youtube_provider import VIDEO_ID_PATTERN


EVIDENCE_TYPES = {"search_result", "webpage", "musicbrainz"}


def _validate_http_url(value, field_name):
    """Require an absolute HTTP or HTTPS URL."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty URL.")

    try:
        parsed = urlsplit(value.strip())
        valid = (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        valid = False

    if not valid:
        raise ValueError(f"{field_name} must be a valid HTTP or HTTPS URL.")

    return value.strip()


def save_candidate_evidence(
    candidate_id,
    source_type,
    source_url,
    source_title=None,
    source_text=None,
    source_engine=None,
):
    """Save evidence once for a candidate, source type and URL."""

    if (
        not isinstance(candidate_id, int)
        or isinstance(candidate_id, bool)
        or candidate_id <= 0
    ):
        raise ValueError("Candidate ID must be a positive integer.")

    if source_type not in EVIDENCE_TYPES:
        raise ValueError("Unsupported evidence source type.")

    source_url = _validate_http_url(source_url, "Evidence URL")

    for field_name, value in (
        ("Source title", source_title),
        ("Source text", source_text),
        ("Source engine", source_engine),
    ):
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{field_name} must be a string.")

    initialize_candidate_database()

    with get_connection() as connection:
        candidate = connection.execute(
            "SELECT 1 FROM discovery_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        if candidate is None:
            raise ValueError("Candidate does not exist.")

        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO candidate_evidence (
                candidate_id, source_type, source_url,
                source_title, source_text, source_engine
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                candidate_id,
                source_type,
                source_url,
                source_title,
                source_text,
                source_engine,
            ),
        )

        row = connection.execute(
            """
            SELECT id FROM candidate_evidence
            WHERE candidate_id = ?
              AND source_type = ?
              AND source_url = ?
            """,
            (candidate_id, source_type, source_url),
        ).fetchone()

        if row is None:
            raise RuntimeError("Evidence could not be saved.")

        return {
            "status": "saved" if cursor.rowcount else "already_saved",
            "evidence_id": row["id"],
        }


def save_candidate_video(
    candidate_id,
    video_id,
    title,
    url,
    channel=None,
    duration_seconds=None,
    thumbnail=None,
    channel_is_verified=None,
):
    """Save a YouTube video once, associated with one candidate."""

    if (
        not isinstance(candidate_id, int)
        or isinstance(candidate_id, bool)
        or candidate_id <= 0
    ):
        raise ValueError("Candidate ID must be a positive integer.")

    if not isinstance(video_id, str) or not VIDEO_ID_PATTERN.fullmatch(video_id):
        raise ValueError("YouTube video ID must contain exactly 11 valid characters.")

    if not isinstance(title, str) or not title.strip():
        raise ValueError("Video title must not be empty.")

    url = _validate_http_url(url, "Video URL")
    parsed = urlsplit(url)
    try:
        valid_video_url = (
            parsed.scheme == "https"
            and parsed.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com"}
            and parsed.port in (None, 443)
            and parsed.path == "/watch"
            and parse_qs(parsed.query).get("v") == [video_id]
        )
    except ValueError:
        valid_video_url = False

    if not valid_video_url:
        raise ValueError("Video URL must be the HTTPS YouTube watch URL for this video ID.")

    if channel is not None and not isinstance(channel, str):
        raise ValueError("Video channel must be a string.")

    if duration_seconds is not None and (
        not isinstance(duration_seconds, int)
        or isinstance(duration_seconds, bool)
        or duration_seconds < 0
    ):
        raise ValueError("Video duration must be a non-negative integer.")

    if thumbnail is not None:
        thumbnail = _validate_http_url(thumbnail, "Thumbnail URL")

    if channel_is_verified is not None and not isinstance(channel_is_verified, bool):
        raise ValueError("Channel verification must be True, False or None.")

    initialize_candidate_database()

    with get_connection() as connection:
        candidate = connection.execute(
            "SELECT 1 FROM discovery_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        if candidate is None:
            raise ValueError("Candidate does not exist.")

        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO candidate_videos (
                candidate_id, video_id, title, channel,
                duration_seconds, thumbnail, url, channel_is_verified
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                candidate_id,
                video_id,
                title.strip(),
                channel,
                duration_seconds,
                thumbnail,
                url,
                None if channel_is_verified is None else int(channel_is_verified),
            ),
        )

        row = connection.execute(
            """
            SELECT id, candidate_id FROM candidate_videos
            WHERE video_id = ?
            """,
            (video_id,),
        ).fetchone()

        if row is None:
            raise RuntimeError("Video could not be saved.")

        if row["candidate_id"] != candidate_id:
            return {
                "status": "already_associated",
                "video_id": row["id"],
                "candidate_id": row["candidate_id"],
            }

        return {
            "status": "saved" if cursor.rowcount else "already_saved",
            "video_id": row["id"],
            "candidate_id": candidate_id,
        }
