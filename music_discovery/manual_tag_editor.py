"""Safe manual editing of metadata on existing library MP3 files."""

import re
import shutil
from datetime import datetime
from pathlib import Path

from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1, TALB, TDRC, TCON

from database import get_connection

MUSIC_ROOT = Path("/srv/music").resolve()
FRAMES = {
    "title": "TIT2",
    "artist": "TPE1",
    "album": "TALB",
    "year": "TDRC",
    "genre": "TCON",
}


def _get_track(track_id):
    with get_connection() as connection:
        row = connection.execute(
            """SELECT id, file_path FROM tracks
               WHERE id = ? AND status IN ('library', 'downloaded')""",
            (track_id,),
        ).fetchone()

    if row is None or not row["file_path"]:
        raise ValueError("Song not found in the music library.")

    path = Path(row["file_path"])

    if path.is_symlink():
        raise ValueError("Refusing to edit a symbolic link.")

    resolved = path.resolve()

    if (
        not resolved.is_relative_to(MUSIC_ROOT)
        or resolved.parent != MUSIC_ROOT
        or resolved.suffix.lower() != ".mp3"
        or not resolved.is_file()
    ):
        raise ValueError("Song is not a valid MP3 directly inside the music library.")

    return resolved


def _read_tags(path):
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()

    return {
        field: str(tags.get(frame, "")) if tags.get(frame) else ""
        for field, frame in FRAMES.items()
    }


def get_track_tags(track_id):
    path = _get_track(track_id)
    return {
        "track_id": track_id,
        "filename": path.name,
        "tags": _read_tags(path),
    }


def save_track_tags(track_id, metadata):
    if not isinstance(metadata, dict) or set(metadata) != set(FRAMES):
        raise ValueError("All five metadata fields are required.")

    values = {}
    for field in FRAMES:
        value = metadata[field]
        if not isinstance(value, str):
            raise ValueError(f"{field.title()} must be text.")
        value = value.strip()
        if len(value) > 500:
            raise ValueError("Metadata fields must be 500 characters or fewer.")
        values[field] = value

    if not values["title"] or not values["artist"]:
        raise ValueError("Title and Artist are required.")

    if values["year"] and not re.fullmatch(r"\d{4}", values["year"]):
        raise ValueError("Year must be four digits, or left blank.")

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT file_path FROM tracks
               WHERE id = ? AND status IN ('library', 'downloaded')""",
            (track_id,),
        ).fetchone()

        if row is None or not row["file_path"]:
            raise ValueError("Song not found in the music library.")

        path = Path(row["file_path"])
        if path.is_symlink():
            raise ValueError("Refusing to edit a symbolic link.")

        path = path.resolve()
        if (
            not path.is_relative_to(MUSIC_ROOT)
            or path.parent != MUSIC_ROOT
            or path.suffix.lower() != ".mp3"
            or not path.is_file()
        ):
            raise ValueError("Song is not a valid MP3 directly inside the music library.")

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = path.with_name(path.name + f".before-edit-{stamp}.bak")

        # Exclusive creation prevents overwriting any existing backup.
        with backup.open("xb") as destination:
            with path.open("rb") as source:
                shutil.copyfileobj(source, destination)
        shutil.copystat(path, backup)

        try:
            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                tags = ID3()

            for frame in FRAMES.values():
                tags.delall(frame)

            tags.add(TIT2(encoding=3, text=values["title"]))
            tags.add(TPE1(encoding=3, text=values["artist"]))

            if values["album"]:
                tags.add(TALB(encoding=3, text=values["album"]))
            if values["year"]:
                tags.add(TDRC(encoding=3, text=values["year"]))
            if values["genre"]:
                tags.add(TCON(encoding=3, text=values["genre"]))

            tags.save(path, v2_version=4)

            verified = _read_tags(path)
            if verified != values:
                raise RuntimeError(
                    f"Tag verification failed. Read back: {verified}"
                )

            connection.execute(
                """UPDATE tracks
                   SET title = ?, artist = ?, album = ?, genre = ?,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (
                    values["title"],
                    values["artist"],
                    values["album"] or None,
                    values["genre"] or None,
                    track_id,
                ),
            )

        except Exception:
            shutil.copy2(backup, path)
            raise

    return {
        "track_id": track_id,
        "filename": path.name,
        "backup_path": str(backup),
        "written": values,
    }
