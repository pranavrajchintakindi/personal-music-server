"""Database support for safe, review-based music tagging."""

from database import get_connection


def initialize_tagging_database():
    """Create tagging tables without modifying existing project tables."""

    with get_connection() as connection:

        # Tracks that have been fingerprinted and identified.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tagging_scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN (
                        'pending', 'identified', 'no_match', 'error'
                    )),
                fingerprint_duration REAL,
                error_message TEXT,
                scanned_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(id)
                    ON DELETE CASCADE
            )
        """)

        # Multiple possible metadata matches can be stored per track.
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tagging_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                external_recording_id TEXT,
                match_score REAL,
                confidence_level TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (confidence_level IN (
                        'high', 'medium', 'low', 'unknown'
                    )),
                title TEXT,
                artist TEXT,
                album TEXT,
                release_date TEXT,
                genre TEXT,
                track_number TEXT,
                duration_ms INTEGER,
                review_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (review_status IN (
                        'pending', 'approved', 'rejected'
                    )),
                written_at TEXT,
                verified_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(id)
                    ON DELETE CASCADE,
                UNIQUE (track_id, source, external_recording_id)
            )
        """)

        # Record which service supplied the proposed metadata.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(tagging_candidates)"
            ).fetchall()
        }

        if "metadata_source" not in columns:
            connection.execute("""
                ALTER TABLE tagging_candidates
                ADD COLUMN metadata_source TEXT
            """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_tagging_scans_status
            ON tagging_scans(status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_tagging_candidates_review
            ON tagging_candidates(review_status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_tagging_candidates_track
            ON tagging_candidates(track_id)
        """)


if __name__ == "__main__":
    initialize_tagging_database()
    print("Tagging database tables initialized.")
