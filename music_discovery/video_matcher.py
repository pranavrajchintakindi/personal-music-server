"""Conservatively compare YouTube video titles with music recordings."""

import re
import unicodedata


VERSION_GROUPS = {
    "live": {"live", "concert", "ライブ"},
    "studio": {"studio", "スタジオ"},
    "acoustic": {"acoustic", "unplugged", "アコースティック"},
    "remix": {"remix", "remixed", "リミックス"},
    "remaster": {"remaster", "remastered", "リマスター"},
    "instrumental": {"instrumental", "インスト"},
    "karaoke": {"karaoke", "カラオケ"},
    "cover": {"cover", "カバー"},
}


def _tokens(value):
    if not isinstance(value, str):
        return set()

    normalized = unicodedata.normalize("NFKC", value).casefold()
    return set(re.findall(r"[^\W_]+", normalized, flags=re.UNICODE))


def _version_types(*values):
    tokens = set()
    for value in values:
        tokens.update(_tokens(value))

    return {
        version
        for version, labels in VERSION_GROUPS.items()
        if tokens.intersection(labels)
    }


def classify_video_match(
    recording_title,
    recording_artist,
    release_title,
    video_title,
):
    """Return match, mismatch, or uncertain.

    A match means the broad version labels are compatible. It does not
    prove that two live recordings are the same performance.
    """

    if not all(
        isinstance(value, str) and value.strip()
        for value in (recording_title, recording_artist, video_title)
    ):
        return "uncertain"

    video_tokens = _tokens(video_title)
    title_tokens = _tokens(recording_title)
    artist_tokens = _tokens(recording_artist)

    if not title_tokens or not artist_tokens:
        return "uncertain"

    if not title_tokens.issubset(video_tokens):
        return "mismatch"

    if not artist_tokens.issubset(video_tokens):
        return "mismatch"

    # A featured artist signals a potentially different collaboration version.
    if re.search(r"\b(?:feat(?:uring)?|ft)\b", video_title, re.IGNORECASE):
        return "uncertain"

    recording_versions = _version_types(release_title)
    video_versions = _version_types(video_title)

    if recording_versions and video_versions:
        if recording_versions != video_versions:
            return "mismatch"
        return "match"

    if recording_versions or video_versions:
        return "uncertain"

    return "match"
