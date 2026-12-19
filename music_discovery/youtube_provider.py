import json
import os
import re
import subprocess


DEFAULT_YTDLP = os.path.expanduser("~/.local/bin/yt-dlp")
DEFAULT_DENO = os.path.expanduser("~/.deno/bin/deno")

SEARCH_TIMEOUT = 60
MAX_RESULTS_LIMIT = 20
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")


class YouTubeProviderError(Exception):
    """Raised when YouTube search cannot return usable results."""


def search_youtube(query, max_results=10):
    """Search YouTube and return normalized video metadata without downloading."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError("YouTube search query must not be empty.")

    if len(query.strip()) > 200:
        raise ValueError("YouTube search query must not exceed 200 characters.")

    if (
        not isinstance(max_results, int)
        or isinstance(max_results, bool)
        or not 1 <= max_results <= MAX_RESULTS_LIMIT
    ):
        raise ValueError(
            f"max_results must be between 1 and {MAX_RESULTS_LIMIT}."
        )

    ytdlp = os.environ.get("YTDLP_PATH", DEFAULT_YTDLP)
    deno = os.environ.get("DENO_PATH", DEFAULT_DENO)

    command = [
        ytdlp,
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
    ]

    if os.path.isfile(deno) and os.access(deno, os.X_OK):
        command.extend(["--js-runtimes", f"deno:{deno}"])

    command.append(f"ytsearch{max_results}:{query.strip()}")

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=SEARCH_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise YouTubeProviderError("YouTube search timed out.") from exc
    except OSError as exc:
        raise YouTubeProviderError(f"Could not run yt-dlp: {exc}") from exc

    if result.returncode != 0:
        raise YouTubeProviderError("yt-dlp reported a YouTube search failure.")

    videos = []
    seen_ids = set()

    for line in (result.stdout or "").splitlines():
        try:
            item = json.loads(line)
        except (ValueError, TypeError):
            continue

        if not isinstance(item, dict):
            continue

        video_id = item.get("id")
        title = item.get("title")

        if not isinstance(video_id, str) or not VIDEO_ID_PATTERN.fullmatch(video_id):
            continue

        if not isinstance(title, str) or not title.strip():
            continue

        if video_id in seen_ids:
            continue

        duration = item.get("duration")
        if isinstance(duration, (int, float)) and not isinstance(duration, bool):
            seconds = int(duration)
            duration_text = f"{seconds // 60}:{seconds % 60:02d}"
        else:
            duration_text = item.get("duration_string") or "Unknown"

        thumbnails = item.get("thumbnails") or []
        thumbnail = ""
        if isinstance(thumbnails, list):
            for entry in reversed(thumbnails):
                if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                    thumbnail = entry["url"]
                    break

        seen_ids.add(video_id)

        videos.append({
            "video_id": video_id,
            "title": title.strip(),
            "channel": (
                item.get("channel")
                or item.get("uploader")
                or "Unknown channel"
            ),
            "duration": duration_text,
            "duration_seconds": duration,
            "thumbnail": thumbnail,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "channel_is_verified": item.get("channel_is_verified"),
        })

        if len(videos) >= max_results:
            break

    return videos
