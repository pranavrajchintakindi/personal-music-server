"""Taste-aware ranking of researched music candidates.

Ranking is deliberately separate from identity verification and persistence.
A high taste score does not prove that a candidate is correctly identified.
"""

import re
from collections import Counter
from datetime import date, datetime


RECENT_RELEASE_DAYS = 730


def _normalise(value):
    """Normalize text for case- and punctuation-insensitive comparisons."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", value.casefold())).strip()


def _parse_release_date(value):
    """Accept MusicBrainz-style YYYY, YYYY-MM, or YYYY-MM-DD dates."""
    if not isinstance(value, str):
        return None

    value = value.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _library_identity_sets(taste_profile):
    baseline = taste_profile.get("baseline", {})
    tracks = baseline.get("tracks", [])

    recording_ids = set()
    title_artist_pairs = set()

    for track in tracks:
        if not isinstance(track, dict):
            continue

        title = _normalise(track.get("title"))
        artist = _normalise(track.get("artist"))

        if title and artist:
            title_artist_pairs.add((title, artist))

        recording_id = track.get("musicbrainz_recording_id")
        if recording_id:
            recording_ids.add(str(recording_id).casefold())

    return recording_ids, title_artist_pairs


def _artist_affinity(candidate, artist_counts, feedback_by_artist):
    artist = _normalise(candidate.get("artist"))
    if not artist:
        return 0.0, "unknown", 0

    count = artist_counts.get(artist, 0)
    feedback = feedback_by_artist.get(artist, {})
    if count == 0 and not feedback:
        return 0.0, "unknown", 0

    # Log scaling prevents one heavily represented artist dominating.
    import math
    score = (
        min(100.0, 35.0 + 25.0 * math.log2(count + 1))
        if count else 25.0
    )
    adjustment = (
        12 * min(feedback.get("like", 0), 3)
        + 8 * min(feedback.get("save", 0), 3)
        - 30 * min(feedback.get("dislike", 0), 3)
        - 4 * min(feedback.get("skip", 0), 3)
    )
    return (
        round(max(0.0, min(100.0, score + adjustment)), 2),
        "known_artist" if count else "feedback_artist",
        adjustment,
    )


def _candidate_confidence(candidate):
    """Return identity/evidence signals separately from taste affinity."""
    mb_score = candidate.get("musicbrainz_score")
    if isinstance(mb_score, bool) or not isinstance(mb_score, (int, float)):
        mb_score = None
    elif not 0 <= mb_score <= 100:
        mb_score = None

    evidence_count = candidate.get("evidence_count", 0)
    video_count = candidate.get("video_count", 0)

    if not isinstance(evidence_count, int) or evidence_count < 0:
        evidence_count = 0
    if not isinstance(video_count, int) or video_count < 0:
        video_count = 0

    return {
        "musicbrainz_score": mb_score,
        "evidence_count": evidence_count,
        "video_count": video_count,
    }


def _prepare_candidates(candidates, taste_profile, today):
    baseline = taste_profile.get("baseline", {})
    artists = baseline.get("artists", [])

    artist_counts = {
        _normalise(item.get("artist")): item.get("track_count", 0)
        for item in artists
        if isinstance(item, dict)
        and isinstance(item.get("track_count"), int)
        and item.get("track_count", 0) > 0
    }
    feedback_by_artist = {}
    for record in taste_profile.get("feedback", {}).get("records", []):
        if not isinstance(record, dict):
            continue
        artist = _normalise(record.get("artist"))
        kind = record.get("feedback_type")
        if artist and kind in ("like", "save", "dislike", "skip"):
            counts = feedback_by_artist.setdefault(artist, Counter())
            counts[kind] += 1

    recording_ids, library_pairs = _library_identity_sets(taste_profile)
    prepared = []
    seen_recordings = set()
    seen_songs = set()

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue

        status = candidate.get("candidate_status", "new")
        if status not in ("new", "reviewed"):
            continue
        if candidate.get("user_feedback") == "dislike":
            continue

        title = candidate.get("title")
        artist = candidate.get("artist")
        normalized_title = _normalise(title)
        normalized_artist = _normalise(artist)

        if not normalized_title or not normalized_artist:
            continue

        pair = (normalized_title, normalized_artist)
        recording_id = candidate.get("musicbrainz_recording_id")
        recording_key = (
            str(recording_id).casefold() if recording_id else None
        )

        # Exclude songs already in the library, including alternate versions.
        if pair in library_pairs:
            continue
        if recording_key and recording_key in recording_ids:
            continue

        # Keep only one candidate per recording and one per title/artist.
        if recording_key and recording_key in seen_recordings:
            continue
        if pair in seen_songs:
            continue

        seen_songs.add(pair)
        if recording_key:
            seen_recordings.add(recording_key)

        release_date = _parse_release_date(candidate.get("release_date"))
        age_days = (today - release_date).days if release_date else None
        is_recent = age_days is not None and 0 <= age_days <= RECENT_RELEASE_DAYS

        affinity, affinity_type, feedback_adjustment = _artist_affinity(
            candidate, artist_counts, feedback_by_artist
        )
        confidence = _candidate_confidence(candidate)

        prepared.append({
            **candidate,
            "taste_score": affinity,
            "taste_match": affinity_type,
            "feedback_adjustment": feedback_adjustment,
            "release_date_parsed": release_date,
            "release_age_days": age_days,
            "is_recent_release": is_recent,
            "confidence": confidence,
        })

    return prepared


def rank_candidates(
    candidates,
    taste_profile,
    limit=10,
    recent_limit=3,
    discovery_limit=7,
    today=None,
):
    """Return recent releases and discovery picks without database writes.

    Candidates already in the library, rejected candidates, duplicate
    candidates, malformed records, and repeated songs are excluded.

    Only candidates with a parseable release date within the last two years
    can enter the recent-release group. Missing dates are not guessed.
    """
    for name, value in (
        ("limit", limit),
        ("recent_limit", recent_limit),
        ("discovery_limit", discovery_limit),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")

    if recent_limit + discovery_limit != limit:
        raise ValueError("recent_limit + discovery_limit must equal limit")

    if not isinstance(candidates, (list, tuple)):
        raise ValueError("candidates must be a list or tuple")
    if not isinstance(taste_profile, dict):
        raise ValueError("taste_profile must be a dictionary")

    today = today or date.today()
    if isinstance(today, datetime):
        today = today.date()
    if not isinstance(today, date):
        raise ValueError("today must be a date")

    prepared = _prepare_candidates(candidates, taste_profile, today)

    # Recent releases: prioritize artist affinity, then newest release.
    recent_pool = [item for item in prepared if item["is_recent_release"]]
    recent_pool.sort(key=lambda item: (
        -item["taste_score"],
        item["release_age_days"],
        item["title"].casefold(),
    ))
    recent = recent_pool[:recent_limit]
    recent_item_ids = {id(item) for item in recent}

    # Discovery: prefer taste affinity, then new artists and diverse picks.
    remaining = [
        item for item in prepared
        if id(item) not in recent_item_ids
    ]
    remaining.sort(key=lambda item: (
        -item["taste_score"],
        item["artist"].casefold(),
        item["title"].casefold(),
    ))

    discovery = []
    selected_artists = set()
    deferred = []

    for item in remaining:
        artist = _normalise(item.get("artist"))
        if artist in selected_artists:
            deferred.append(item)
            continue
        discovery.append(item)
        selected_artists.add(artist)
        if len(discovery) == discovery_limit:
            break

    if len(discovery) < discovery_limit:
        for item in deferred:
            if len(discovery) == discovery_limit:
                break
            discovery.append(item)

    def public_item(item):
        reasons = []
        if item["taste_match"] == "known_artist":
            reasons.append("This artist is represented in your music library.")
            if item["taste_score"] >= 75:
                reasons.append("Your library and feedback show a strong match for this artist.")
            elif item.get("feedback_adjustment", 0) < 0:
                reasons.append("Your feedback lowered this artist’s match score.")
        elif item["taste_match"] == "feedback_artist":
            if item.get("feedback_adjustment", 0) < 0:
                reasons.append("Your feedback lowered this artist’s match score.")
            else:
                reasons.append("You have liked or saved music by this artist.")
        else:
            reasons.append(
                "A new artist to explore; no direct artist overlap is recorded."
            )
        connection = item.get("discovery_reason")
        if isinstance(connection, str) and connection.strip():
            reasons.append(connection.strip()[:240])
        style = item.get("discovery_style")
        if style in ("familiar", "adventurous"):
            reasons.append(
                "Familiar-style recommendation."
                if style == "familiar"
                else "Adventurous discovery from a different artist."
            )
        if item["is_recent_release"]:
            reasons.append("Released within the last two years.")

        return {
            "candidate_id": item.get("id"),
            "title": item["title"],
            "artist": item["artist"],
            "release_date": item.get("release_date"),
            "group": (
                "recent_release"
                if id(item) in recent_item_ids
                else "discovery"
            ),
            "taste_score": item["taste_score"],
            "taste_match": item["taste_match"],
            "feedback_adjustment": item.get("feedback_adjustment", 0),
            "user_feedback": item.get("user_feedback"),
            "confidence": item["confidence"],
            "reasons": reasons,
            "evidence": item.get("evidence", [])[:5],
        }

    recent_results = [public_item(item) for item in recent]
    discovery_results = [public_item(item) for item in discovery]

    return {
        "status": "completed",
        "requested_count": limit,
        "returned_count": len(recent_results) + len(discovery_results),
        "recent_releases": recent_results,
        "discoveries": discovery_results,
        "excluded_or_unranked_count": (
            len(candidates) - len(recent_results) - len(discovery_results)
        ),
        "notes": [
            "Taste affinity is not identity verification.",
            "MusicBrainz score and evidence counts are confidence signals, not taste scores.",
            "Recent release means a release date within the last two years.",
            "Unknown artist affinity is not treated as a negative preference.",
        ],
    }
