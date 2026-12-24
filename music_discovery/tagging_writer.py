"""Safely write reviewed metadata proposals into MP3 ID3 tags."""

import re
import shutil
from pathlib import Path

from mutagen.id3 import (
    ID3,
    ID3NoHeaderError,
    TIT2,
    TPE1,
    TALB,
    TDRC,
    TCON,
)

from database import get_connection


MUSIC_ROOT = Path("/srv/music").resolve()


def write_approved_candidate(candidate_id, metadata=None, music_origin="unknown"):
    """Write and verify reviewed tags before updating the track and approval state."""
    if music_origin not in ("human", "ai", "unknown"):
        raise ValueError("Music origin must be human, ai, or unknown")

    backup = None
    path = None

    try:
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            candidate = connection.execute(
                """
                SELECT c.id, c.track_id, c.review_status, c.title, c.artist,
                       c.album, c.release_date, c.genre, t.file_path
                FROM tagging_candidates c
                JOIN tracks t ON t.id = c.track_id
                WHERE c.id = ?
                """,
                (candidate_id,),
            ).fetchone()

            if candidate is None:
                raise ValueError(f"Candidate {candidate_id} not found")
            if candidate["review_status"] != "pending":
                raise ValueError("Only pending candidates can be written")

            values = {
                "title": candidate["title"],
                "artist": candidate["artist"],
                "album": candidate["album"],
                "release_date": candidate["release_date"],
                "genre": candidate["genre"],
            }

            if metadata is not None:
                if not isinstance(metadata, dict):
                    raise ValueError("Metadata must be a dictionary")
                unknown = set(metadata) - set(values)
                if unknown:
                    raise ValueError(f"Unsupported metadata fields: {sorted(unknown)}")
                for field, value in metadata.items():
                    if value is not None and not isinstance(value, str):
                        raise ValueError(f"{field} must be text")
                    values[field] = value.strip() or None if value is not None else None

            if not values["title"] or not values["artist"]:
                raise ValueError("Candidate must have both title and artist")

            path = Path(candidate["file_path"])
            if (
                path.is_symlink()
                or path.suffix.lower() != ".mp3"
                or path.resolve().parent != MUSIC_ROOT
                or not path.is_file()
            ):
                raise FileNotFoundError(
                    f"MP3 file is missing or outside the music directory: {path}"
                )

            backup = path.with_suffix(path.suffix + ".before-tagging.bak")
            if backup.exists():
                raise FileExistsError(f"Backup already exists: {backup}")
            shutil.copy2(path, backup)

            tag_artist = "AI Artist" if music_origin == "ai" else values["artist"]

            try:
                try:
                    tags = ID3(path)
                except ID3NoHeaderError:
                    tags = ID3()

                for frame in ("TIT2", "TPE1", "TALB", "TDRC", "TCON"):
                    tags.delall(frame)

                tags.add(TIT2(encoding=3, text=values["title"]))
                tags.add(TPE1(encoding=3, text=tag_artist))

                if values["album"]:
                    tags.add(TALB(encoding=3, text=values["album"]))
                if values["release_date"]:
                    year_match = re.match(r"^\d{4}", values["release_date"])
                    if year_match:
                        tags.add(TDRC(encoding=3, text=year_match.group(0)))
                if values["genre"]:
                    tags.add(TCON(encoding=3, text=values["genre"]))

                tags.save(path, v2_version=4)
                verified = ID3(path)

                expected = {
                    "TIT2": values["title"],
                    "TPE1": tag_artist,
                    "TALB": values["album"],
                    "TDRC": (
                        re.match(r"^\d{4}", values["release_date"]).group(0)
                        if values["release_date"]
                        and re.match(r"^\d{4}", values["release_date"])
                        else None
                    ),
                    "TCON": values["genre"],
                }

                for frame, value in expected.items():
                    if value is None:
                        if verified.get(frame) is not None:
                            raise RuntimeError(
                                f"Verification failed: {frame} should be absent"
                            )
                    elif value not in str(verified.get(frame, "")):
                        raise RuntimeError(
                            f"Verification failed for {frame}: expected {value!r}"
                        )
            except Exception:
                shutil.copy2(backup, path)
                raise

            connection.execute(
                """
                UPDATE tracks
                SET title = ?, artist = ?, album = ?, genre = ?,
                    music_origin = ?,
                    creator = CASE WHEN ? = 'ai' THEN ? ELSE creator END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    values["title"], tag_artist, values["album"], values["genre"],
                    music_origin, music_origin, values["artist"], candidate["track_id"],
                ),
            )

            result = connection.execute(
                """
                UPDATE tagging_candidates
                SET review_status = 'approved',
                    written_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND review_status = 'pending'
                """,
                (candidate_id,),
            )
            if result.rowcount != 1:
                raise RuntimeError("Candidate approval failed.")

            output = {
                "track_path": str(path),
                "backup_path": str(backup),
                "written": expected,
                "music_origin": music_origin,
            }

        print(f"Tags successfully written and verified: {path}")
        print(f"Backup created: {backup}")
        print(f"Track origin saved as: {music_origin}")
        return output

    except Exception:
        if backup is not None and path is not None and backup.exists():
            shutil.copy2(backup, path)
        raise

if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: PYTHONPATH=music_discovery python3 "
            "music_discovery/tagging_writer.py CANDIDATE_ID"
        )

    write_approved_candidate(int(sys.argv[1]))
