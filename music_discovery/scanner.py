
import argparse
from pathlib import Path

from mutagen import File as MutagenFile

from database import get_connection


MUSIC_DIRECTORY = Path("/srv/music")


def extract_metadata(file_path):
    """Read available metadata without modifying the MP3."""

    audio = MutagenFile(file_path, easy=True)
    metadata = {}

    if audio is not None and audio.tags:
        for field in ("title", "artist", "album", "genre"):
            values = audio.tags.get(field)

            if values:
                metadata[field] = str(values[0]).strip()

    if not metadata.get("title"):
        metadata["title"] = file_path.stem

    return {
        "title": metadata.get("title"),
        "artist": metadata.get("artist"),
        "album": metadata.get("album"),
        "genre": metadata.get("genre"),
    }


def scan_music_library(apply_changes=False):
    """Synchronize the MP3 library with SQLite."""

    # Safety check: never scan an unavailable music directory.
    if not MUSIC_DIRECTORY.is_dir():
        raise FileNotFoundError(
            f"Music directory not found: {MUSIC_DIRECTORY}"
        )

    music_directory = MUSIC_DIRECTORY.resolve()

    # Find MP3 files directly inside the music directory.
    # Ignore symbolic links to avoid scanning files outside it.
    mp3_files = sorted(
        path.resolve()
        for path in MUSIC_DIRECTORY.iterdir()
        if path.is_file()
        and not path.is_symlink()
        and path.suffix.lower() == ".mp3"
    )

    # Safety check: never delete records after an empty scan.
    if not mp3_files:
        raise RuntimeError(
            "No MP3 files found. Synchronization cancelled."
        )

    # Read all metadata before changing the database.
    # Any metadata-reading error stops synchronization.
    scanned_tracks = []

    for file_path in mp3_files:
        metadata = extract_metadata(file_path)
        scanned_tracks.append((file_path, metadata))

    current_paths = {str(path) for path in mp3_files}

    with get_connection() as connection:

        # Get database records that have a file path.
        all_existing_rows = connection.execute(
            """
            SELECT id, file_path, status
            FROM tracks
            WHERE file_path IS NOT NULL
            """
        ).fetchall()

        # Only synchronize records belonging to our local library.
        # Preserve discovered music and files outside /srv/music.
        existing_rows = [
            row for row in all_existing_rows
            if row["status"] in ("library", "downloaded")
            and Path(row["file_path"]).resolve().parent == music_directory
        ]

        existing_paths = {
            str(Path(row["file_path"]).resolve())
            for row in existing_rows
        }

        # Identify new MP3 files.
        new_tracks = [
            (path, metadata)
            for path, metadata in scanned_tracks
            if str(path) not in existing_paths
        ]

        # Identify local library records whose files no longer exist.
        stale_tracks = [
            row for row in existing_rows
            if str(Path(row["file_path"]).resolve()) not in current_paths
        ]

        print("\nMusic synchronization preview")
        print("-----------------------------")
        print(f"MP3 files found: {len(mp3_files)}")
        print(f"New tracks: {len(new_tracks)}")
        print(f"Existing tracks: {len(mp3_files) - len(new_tracks)}")
        print(f"Database records to delete: {len(stale_tracks)}")

        if stale_tracks:
            print("\nTracks that would be deleted:")
            for row in stale_tracks:
                print(f"  ID {row['id']}: {row['file_path']}")

        # Dry-run is the default. No changes are made.
        if not apply_changes:
            print("\nDRY RUN: No database changes were made.")
            print("Use --apply to perform synchronization.")
            return

        # Insert new tracks.
        for file_path, metadata in new_tracks:
            connection.execute(
                """
                INSERT OR IGNORE INTO tracks (
                    title, artist, album, genre,
                    file_path, status, music_origin
                )
                VALUES (?, ?, ?, ?, ?, 'library', 'unknown')
                """,
                (
                    metadata["title"],
                    metadata["artist"],
                    metadata["album"],
                    metadata["genre"],
                    str(file_path),
                ),
            )

        # Permanently delete records for missing local files.
        for row in stale_tracks:
            connection.execute(
                "DELETE FROM tracks WHERE id = ?",
                (row["id"],),
            )

        print("\nSynchronization applied successfully.")
        print(f"New tracks inserted: {len(new_tracks)}")
        print(f"Track records deleted: {len(stale_tracks)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Synchronize the music library with SQLite."
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply changes instead of performing a dry run.",
    )

    args = parser.parse_args()
    scan_music_library(apply_changes=args.apply)
