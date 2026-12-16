"""Batch writer for the user's approved music metadata proposals."""

import shutil
import sys
from pathlib import Path

from mutagen.id3 import ID3, ID3NoHeaderError, TIT2, TPE1

from database import get_connection


SELECTED = {
    1: 2, 4: 3, 5: 4, 7: 7, 8: 9, 9: 19,
    11: 20, 12: 24, 13: 25, 14: 26, 15: 27,
    16: 28, 17: 43, 22: 45, 23: 46, 24: 48,
    25: 49, 26: 52, 27: 64, 28: 68, 29: 69,
    30: 74, 31: 75, 32: 77, 34: 78, 35: 81,
    36: 84, 37: 85, 38: 90, 39: 100, 41: 102,
    42: 104, 43: 105, 44: 106, 46: 107, 47: 109,
    49: 110, 50: 111, 52: 112, 55: 115, 56: 119,
    59: 120, 60: 121, 61: 122, 62: 123, 63: 129,
}

MANUAL = {
    2: ("39 Music!", "Mikito-P, Hatsune Miku", "human", None),
    3: ("エゴロック (long ver.)", "Ado", "human", None),
    6: ("私は最強", "Ado", "human", None),
    18: ("100 Years", "John Michael Howell", "human", None),
    19: ("Be Your Eyes", "John Michael Howell", "human", None),
    20: ("Fall For Me", "John Michael Howell", "human", None),
    21: ("Two Half Empty Cups", "John Michael Howell", "human", None),
    33: ("Rise Above", "Rainych, Illberg", "human", None),
    40: ("群青", "YOASOBI", "human", None),
    45: ("四季刻歌", "AI Artist", "ai", "綿飴"),
    48: ("ブリザード", "ロクデナシ", "human", None),
    51: ("今はいいんだよ。", "Kotoha", "human", "MIMI"),
    53: ("叫べなかった言葉", "Sora Echoes", "human", None),
    54: ("忘れじの言の葉", "AI Artist", "ai", "古代未来楽団"),
    57: ("Lemon", "AI Artist", "ai", "米津玄師"),
    58: ("千本桜", "AI Artist", "ai", "黒うさP"),
}

OVERRIDES = {
    15: ("Kirari", "藤井風"),
    26: ("Levels (Radio Edit)", "Avicii"),
    31: ("Overwhelmed (Ryan Mack Remix)", "Royal & the Serpent"),
    32: ("Rewrite the Stars", "James Arthur, Anne-Marie"),
    38: ("Take Me Home, Country Roads", "John Denver"),
    46: ("小さな恋のうた", "天月"),
}


def prepare(connection):
    tracks = {
        row["id"]: row
        for row in connection.execute(
            "SELECT id, file_path FROM tracks"
        ).fetchall()
    }

    if len(tracks) != 63:
        raise RuntimeError(f"Expected 63 tracks, found {len(tracks)}")

    target_ids = set(tracks) - {10}
    if set(SELECTED) | set(MANUAL) != target_ids:
        raise RuntimeError("Proposal lists do not cover exactly 62 tracks")
    if set(SELECTED) & set(MANUAL):
        raise RuntimeError("Candidate and manual proposals overlap")

    proposals = []

    for track_id in sorted(target_ids):
        track = tracks[track_id]
        path = Path(track["file_path"])
        backup = Path(str(path) + ".before-tagging.bak")

        if not path.is_file() or path.suffix.lower() != ".mp3":
            raise FileNotFoundError(f"MP3 missing: {path}")
        if backup.exists():
            raise FileExistsError(f"Backup already exists: {backup}")

        try:
            tags = ID3(path)
            if tags.get("TIT2") or tags.get("TPE1"):
                raise RuntimeError(f"Existing title/artist tags: {path}")
        except ID3NoHeaderError:
            pass

        if track_id in SELECTED:
            candidate_id = SELECTED[track_id]
            candidate = connection.execute(
                """
                SELECT * FROM tagging_candidates
                WHERE id = ? AND track_id = ?
                """,
                (candidate_id, track_id),
            ).fetchone()

            if not candidate or candidate["review_status"] != "pending":
                raise RuntimeError(
                    f"Candidate {candidate_id} is missing or not pending"
                )

            title, artist = candidate["title"], candidate["artist"]
            if track_id in OVERRIDES:
                title, artist = OVERRIDES[track_id]

            origin, creator = "human", None
            source = "acoustid_musicbrainz"
        else:
            title, artist, origin, creator = MANUAL[track_id]
            candidate_id = None
            source = "manual_filename"

        if not title or not artist:
            raise RuntimeError(f"Missing title or artist for track {track_id}")

        proposals.append({
            "track_id": track_id,
            "path": path,
            "title": title,
            "artist": artist,
            "origin": origin,
            "creator": creator,
            "candidate_id": candidate_id,
            "source": source,
        })

    return proposals


def main(apply=False):
    connection = get_connection()
    modified = []
    backups = []

    try:
        connection.execute("BEGIN IMMEDIATE")
        proposals = prepare(connection)

        print(f"{'APPLYING' if apply else 'DRY RUN'}: {len(proposals)} tracks")
        for item in proposals:
            print(
                f"{item['track_id']:>2}. {item['title']} — {item['artist']}"
                f" [{item['origin']}]"
            )

        if not apply:
            print("\nDry run complete. No files or database records changed.")
            return

        # Back up every target before changing any MP3.
        for item in proposals:
            backup = Path(str(item["path"]) + ".before-tagging.bak")
            shutil.copy2(item["path"], backup)
            backups.append((item["path"], backup))

        for item in proposals:
            path = item["path"]

            try:
                tags = ID3(path)
            except ID3NoHeaderError:
                tags = ID3()

            tags.add(TIT2(encoding=3, text=item["title"]))
            tags.add(TPE1(encoding=3, text=item["artist"]))
            tags.save(path, v2_version=4)
            modified.append(path)

            verified = ID3(path)
            if str(verified.get("TIT2")) != item["title"]:
                raise RuntimeError(f"Title verification failed: {path}")
            if str(verified.get("TPE1")) != item["artist"]:
                raise RuntimeError(f"Artist verification failed: {path}")

            connection.execute(
                """
                UPDATE tracks
                SET title = ?, artist = ?, music_origin = ?, creator = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    item["title"], item["artist"], item["origin"],
                    item["creator"], item["track_id"],
                ),
            )

            connection.execute(
                """
                UPDATE tagging_candidates
                SET review_status = 'rejected',
                    updated_at = CURRENT_TIMESTAMP
                WHERE track_id = ? AND review_status = 'pending'
                """,
                (item["track_id"],),
            )

            if item["candidate_id"] is not None:
                connection.execute(
                    """
                    UPDATE tagging_candidates
                    SET review_status = 'approved',
                        written_at = CURRENT_TIMESTAMP,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (item["candidate_id"],),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO tagging_candidates (
                        track_id, source, external_recording_id,
                        confidence_level, title, artist, review_status,
                        written_at, metadata_source
                    )
                    VALUES (?, 'manual_filename', ?, 'unknown', ?, ?,
                            'approved', CURRENT_TIMESTAMP, 'filename')
                    """,
                    (
                        item["track_id"],
                        f"manual:{item['track_id']}",
                        item["title"],
                        item["artist"],
                    ),
                )

        connection.commit()
        print("\nSUCCESS: all 62 tracks tagged and verified.")
        print(f"Backups created: {len(backups)}")

    except Exception:
        connection.rollback()
        for path, backup in backups:
            if path in modified and backup.exists():
                shutil.copy2(backup, path)
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--apply"):
        raise SystemExit("Usage: python3 tagging_batch.py [--apply]")
    main(apply=(len(sys.argv) == 2))
