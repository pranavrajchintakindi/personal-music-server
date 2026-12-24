"""Coordinate one bounded music-candidate research run."""

from .search_provider import search_web
from .page_retriever import fetch_page
from .music_metadata import search_recordings
from .youtube_provider import search_youtube
from .video_matcher import classify_video_match
from .candidate_manager import save_candidate
from .candidate_evidence import (
    save_candidate_evidence,
    save_candidate_video,
)
from .research_agent import plan_research
from .research_agent import extract_discovery_candidates
from .relevance_filter import filter_search_results
from .candidate_normalizer import normalize_text


def _validate_limit(value, name, maximum):
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 1 <= value <= maximum
    ):
        raise ValueError(f"{name} must be between 1 and {maximum}.")


def research_song(
    title,
    artist,
    metadata_limit=5,
    web_result_limit=3,
    page_limit=2,
    youtube_limit=5,
):
    """Research a song and save normalized candidates and their evidence.

    This function never downloads audio or modifies music-library files.
    Provider failures are recorded so other research stages can continue.
    """

    if not isinstance(title, str) or not title.strip():
        raise ValueError("Title must not be empty.")

    if not isinstance(artist, str) or not artist.strip():
        raise ValueError("Artist must not be empty.")

    title = title.strip()
    artist = artist.strip()

    _validate_limit(metadata_limit, "metadata_limit", 25)
    _validate_limit(web_result_limit, "web_result_limit", 20)
    _validate_limit(page_limit, "page_limit", 5)
    _validate_limit(youtube_limit, "youtube_limit", 20)

    result = {
        "status": "completed",
        "query": {"title": title, "artist": artist},
        "candidates": [],
        "errors": [],
    }

    try:
        recordings = search_recordings(
            title,
            artist,
            limit=metadata_limit,
        )
    except Exception as exc:
        result["status"] = "error"
        result["errors"].append({
            "stage": "musicbrainz",
            "message": str(exc),
        })
        return result

    if not recordings:
        result["status"] = "no_matches"
        return result

    for recording in recordings:
        recording_title = recording.get("title")
        recording_artist = recording.get("artist")
        recording_id = recording.get("id")

        if (
            not isinstance(recording_title, str)
            or not recording_title.strip()
            or not isinstance(recording_artist, str)
            or not recording_artist.strip()
            or not isinstance(recording_id, str)
            or not recording_id.strip()
        ):
            result["errors"].append({
                "stage": "musicbrainz_normalization",
                "message": "Skipped a recording with incomplete metadata.",
            })
            continue

        releases = [
            release for release in (recording.get("releases") or [])
            if isinstance(release, dict)
        ]
        dated_releases = [
            release for release in releases
            if isinstance(release.get("date"), str)
            and release["date"].strip()
        ]
        matching_releases = [
            release for release in dated_releases
            if isinstance(release.get("title"), str)
            and release["title"].strip().casefold()
            == recording_title.strip().casefold()
        ]
        selected_release = (
            matching_releases[0]
            if matching_releases
            else dated_releases[0] if dated_releases
            else releases[0] if releases
            else {}
        )

        album = selected_release.get("title")
        release_date = selected_release.get("date")

        saved = save_candidate(
            recording_title,
            recording_artist,
            album=album,
            release_date=release_date,
            musicbrainz_recording_id=recording_id,
            musicbrainz_score=recording.get("score"),
        )

        candidate_result = {
            "title": recording_title,
            "artist": recording_artist,
            "musicbrainz_recording_id": recording_id,
            "status": saved["status"],
            "candidate_id": saved.get("candidate_id"),
            "track_id": saved.get("track_id"),
            "possible_library_matches": saved.get(
                "possible_library_matches", []
            ),
            "possible_candidate_matches": saved.get(
                "possible_candidate_matches", []
            ),
            "search_results_saved": 0,
            "pages_saved": 0,
            "videos_saved": 0,
            "videos_skipped_mismatch": 0,
            "videos_uncertain": 0,
        }

        result["candidates"].append(candidate_result)

        # An exact library match is already present; don't research it again.
        if saved["status"] == "already_in_library":
            continue

        candidate_id = saved.get("candidate_id")
        if not isinstance(candidate_id, int):
            result["errors"].append({
                "stage": "candidate_storage",
                "message": "Candidate storage returned no usable candidate ID.",
                "recording_id": recording_id,
            })
            continue

        musicbrainz_url = (
            f"https://musicbrainz.org/recording/{recording_id}"
        )
        save_candidate_evidence(
            candidate_id,
            "musicbrainz",
            musicbrainz_url,
            source_title=recording_title,
            source_text=(
                f"Artist: {recording_artist}; "
                f"MusicBrainz score: {recording.get('score')}"
            ),
        )

        # Search separately for each recording so evidence is associated
        # with the correct candidate rather than every result sharing one list.
        query = f'"{recording_title}" "{recording_artist}" music'

        try:
            web_results = search_web(
                query,
                max_results=web_result_limit,
            )
        except Exception as exc:
            result["errors"].append({
                "stage": "web_search",
                "recording_id": recording_id,
                "message": str(exc),
            })
            web_results = []

        pages_attempted = 0

        for item in web_results:
            evidence = save_candidate_evidence(
                candidate_id,
                "search_result",
                item["url"],
                source_title=item.get("title"),
                source_text=item.get("content"),
                source_engine=item.get("engine"),
            )

            if evidence["status"] == "saved":
                candidate_result["search_results_saved"] += 1

            if pages_attempted >= page_limit:
                continue

            pages_attempted += 1

            try:
                page = fetch_page(item["url"])
            except Exception as exc:
                result["errors"].append({
                    "stage": "page_retrieval",
                    "recording_id": recording_id,
                    "url": item["url"],
                    "message": str(exc),
                })
                continue

            page_evidence = save_candidate_evidence(
                candidate_id,
                "webpage",
                page["url"],
                source_title=page.get("title"),
                source_text=page.get("text"),
            )

            if page_evidence["status"] == "saved":
                candidate_result["pages_saved"] += 1

        try:
            videos = search_youtube(
                f'"{recording_title}" "{recording_artist}" official audio',
                max_results=youtube_limit,
            )
        except Exception as exc:
            result["errors"].append({
                "stage": "youtube_search",
                "recording_id": recording_id,
                "message": str(exc),
            })
            videos = []

        for video in videos:
            match_status = classify_video_match(
                recording_title,
                recording_artist,
                album,
                video.get("title"),
            )

            if match_status == "mismatch":
                candidate_result["videos_skipped_mismatch"] += 1
                continue

            if match_status == "uncertain":
                candidate_result["videos_uncertain"] += 1

            video_result = save_candidate_video(
                candidate_id,
                video["video_id"],
                video["title"],
                video["url"],
                channel=video.get("channel"),
                duration_seconds=video.get("duration_seconds"),
                thumbnail=video.get("thumbnail"),
                channel_is_verified=video.get("channel_is_verified"),
            )

            if video_result["status"] == "saved":
                candidate_result["videos_saved"] += 1

    if not result["candidates"] and result["errors"]:
        result["status"] = "error"

    return result


def research_from_taste(max_results_per_query=5, progress_callback=None):
    """Search the web using local-AI taste plans; results remain unverified."""

    _validate_limit(max_results_per_query, "max_results_per_query", 20)
    if progress_callback is not None and not callable(progress_callback):
        raise ValueError("progress_callback must be callable.")

    def report(message):
        if progress_callback is not None:
            progress_callback(message)

    report("Preparing a taste-based search plan with local Ollama…")
    plan = plan_research(progress_callback=progress_callback)
    result = {
        "status": "completed",
        "plan_status": plan["status"],
        "ai_message": plan.get("ai_message", ""),
        "summary": plan["summary"],
        "research_queries": plan["research_queries"],
        "unverified_leads": [],
        "errors": [],
    }
    seen_urls = set()

    total_queries = len(plan["research_queries"])
    for query_index, item in enumerate(plan["research_queries"], start=1):
        query = item["query"]
        report(f"Searching the web ({query_index}/{total_queries})…")
        try:
            search_results = search_web(
                query, max_results=max_results_per_query
            )
        except Exception as exc:
            result["errors"].append({
                "stage": "web_search",
                "query": query,
                "message": str(exc),
            })
            continue

        if not isinstance(search_results, list):
            continue

        for search_result in search_results:
            if not isinstance(search_result, dict):
                continue
            url = search_result.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            key = url.strip().casefold()
            if key in seen_urls:
                continue
            seen_urls.add(key)
            result["unverified_leads"].append({
                "query": query,
                "reason": item["reason"],
                "result": search_result,
            })

    if result["unverified_leads"]:
        original_leads = result["unverified_leads"]
        report(f"Classifying {len(original_leads)} live results with local Ollama…")
        classified = filter_search_results(
            [lead["result"] for lead in original_leads],
            contexts=[
                {"query": lead["query"], "reason": lead["reason"]}
                for lead in original_leads
            ],
        )
        result["unverified_leads"] = [
            {**lead, "result": classified[index]}
            for index, lead in enumerate(original_leads)
        ]

    if not result["unverified_leads"]:
        result["status"] = "error" if result["errors"] else "no_results"

    return result


def discover_from_taste(
    max_results_per_query=5,
    candidate_limit=8,
    progress_callback=None,
):
    """Research live taste leads, verify song identity, and save candidates.

    Ollama extraction is only a lead. A MusicBrainz result with a strong score
    and matching normalized title and artist is required before persistence.
    """
    _validate_limit(max_results_per_query, "max_results_per_query", 20)
    _validate_limit(candidate_limit, "candidate_limit", 12)
    if progress_callback is not None and not callable(progress_callback):
        raise ValueError("progress_callback must be callable.")

    def report(message):
        if progress_callback is not None:
            progress_callback(message)

    research = research_from_taste(
        max_results_per_query, progress_callback=progress_callback
    )
    result = {
        "status": research["status"],
        "plan_status": research.get("plan_status"),
        "ai_message": research.get("ai_message", ""),
        "research_summary": research.get("summary", ""),
        "research_queries": research.get("research_queries", []),
        "leads_seen": len(research.get("unverified_leads", [])),
        "candidates_saved": 0,
        "already_present": 0,
        "uncertain": [],
        "errors": list(research.get("errors", [])),
    }
    report("Extracting named songs and artists with local Ollama…")
    extracted = extract_discovery_candidates(research.get("unverified_leads", []))
    result["suggestions_checked"] = len(extracted)
    seen = set()

    for suggestion_index, suggestion in enumerate(extracted, start=1):
        if result["candidates_saved"] >= candidate_limit:
            break
        key = (normalize_text(suggestion["title"]), normalize_text(suggestion["artist"]))
        if key in seen:
            continue
        seen.add(key)
        report(
            f"Verifying song identity with MusicBrainz "
            f"({suggestion_index}/{len(extracted)})…"
        )
        try:
            recordings = search_recordings(
                suggestion["title"], suggestion["artist"], limit=5
            )
        except Exception as exc:
            result["errors"].append({
                "stage": "musicbrainz_verification",
                "title": suggestion["title"],
                "artist": suggestion["artist"],
                "message": str(exc),
            })
            continue

        matches = [
            recording for recording in recordings
            if isinstance(recording, dict)
            and isinstance(recording.get("title"), str)
            and isinstance(recording.get("artist"), str)
            and normalize_text(recording.get("title")) == key[0]
            and normalize_text(recording.get("artist")) == key[1]
            and isinstance(recording.get("score"), int)
            and not isinstance(recording.get("score"), bool)
            and recording["score"] >= 80
            and isinstance(recording.get("id"), str)
            and recording["id"].strip()
        ]
        if not matches:
            result["uncertain"].append({
                "title": suggestion["title"],
                "artist": suggestion["artist"],
                "source_url": suggestion.get("source_url", ""),
                "connection": suggestion.get("connection", ""),
                "reason": "No strong exact MusicBrainz identity match; left out of recommendations.",
            })
            continue

        recording = max(matches, key=lambda item: item["score"])
        releases = [item for item in recording.get("releases", []) if isinstance(item, dict)]
        dated_releases = [item for item in releases if isinstance(item.get("date"), str)]
        release = dated_releases[0] if dated_releases else (releases[0] if releases else {})
        saved = save_candidate(
            recording["title"], recording["artist"],
            album=release.get("title"), release_date=release.get("date"),
            musicbrainz_recording_id=recording["id"],
            musicbrainz_score=recording["score"],
        )
        if saved["status"] in ("already_in_library", "already_saved"):
            result["already_present"] += 1
            continue
        candidate_id = saved.get("candidate_id")
        if not isinstance(candidate_id, int):
            result["already_present"] += 1
            continue

        save_candidate_evidence(
            candidate_id, "musicbrainz",
            f"https://musicbrainz.org/recording/{recording['id']}",
            source_title=recording["title"],
            source_text=(
                f"Verified recording match (score {recording['score']}). "
                f"Discovery connection ({suggestion['style']}): "
                f"{suggestion['connection']}"
            ),
        )
        source_url = suggestion.get("source_url")
        if isinstance(source_url, str) and source_url.startswith(("http://", "https://")):
            save_candidate_evidence(
                candidate_id, "search_result", source_url,
                source_title=suggestion.get("source_title"),
                source_text=suggestion.get("source_text"),
            )
        result["candidates_saved"] += 1

    if result["candidates_saved"] or result["already_present"]:
        result["status"] = "completed"
    elif result["uncertain"] and result["status"] == "completed":
        result["status"] = "review_needed"
    return result
