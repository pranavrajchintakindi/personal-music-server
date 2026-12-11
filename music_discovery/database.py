
import sqlite3
from pathlib import Path

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DATABASE_PATH = DATA_DIR / "music_discovery.db"


def get_connection():
    """Create and return a SQLite database connection."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def initialize_database():
    """Create the music discovery database tables."""

    with get_connection() as connection:

        # Music library and discovered tracks
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                artist TEXT,
                album TEXT,
                genre TEXT,
                file_path TEXT UNIQUE,
                status TEXT NOT NULL DEFAULT 'discovered'
                    CHECK (status IN ('library', 'discovered', 'downloaded')),
                music_origin TEXT DEFAULT 'unknown'
                    CHECK (music_origin IN ('human', 'ai', 'unknown')),
                creator TEXT,
                artist_verified INTEGER NOT NULL DEFAULT 0
                    CHECK (artist_verified IN (0, 1)),
                musicbrainz_recording_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # User feedback about tracks
        connection.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                feedback_type TEXT NOT NULL
                    CHECK (feedback_type IN ('like', 'dislike', 'skip', 'save')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(id)
                    ON DELETE CASCADE
            )
        """)

        # Music discovery and recommendation history
        connection.execute("""
            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER,
                suggested_title TEXT NOT NULL,
                suggested_artist TEXT,
                source TEXT,
                decision TEXT NOT NULL DEFAULT 'pending'
                    CHECK (decision IN ('pending', 'accepted', 'rejected')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(id)
                    ON DELETE SET NULL
            )
        """)

        # Useful indexes for searching
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_tracks_title
            ON tracks(title)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_feedback_track
            ON feedback(track_id)
        """)


if __name__ == "__main__":
    initialize_database()
    print("Music Discovery database initialized successfully.")
    print(f"Database location: {DATABASE_PATH}")
