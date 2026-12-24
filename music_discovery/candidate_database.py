"""Separate SQLite storage for music discovery candidates and their evidence."""

from .database import get_connection


def initialize_candidate_database():
    """Create candidate tables without changing existing music tables."""

    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS discovery_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                normalized_title TEXT NOT NULL,
                normalized_artist TEXT NOT NULL,
                album TEXT,
                release_date TEXT,
                musicbrainz_recording_id TEXT UNIQUE,
                musicbrainz_score INTEGER,
                candidate_status TEXT NOT NULL DEFAULT 'new'
                    CHECK (
                        candidate_status IN (
                            'new', 'reviewed', 'accepted',
                            'rejected', 'duplicate'
                        )
                    ),
                duplicate_of_candidate_id INTEGER,
                duplicate_of_track_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (duplicate_of_candidate_id)
                    REFERENCES discovery_candidates(id)
                    ON DELETE SET NULL,
                FOREIGN KEY (duplicate_of_track_id)
                    REFERENCES tracks(id)
                    ON DELETE SET NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS candidate_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id INTEGER NOT NULL,
                source_type TEXT NOT NULL
                    CHECK (
                        source_type IN (
                            'search_result', 'webpage', 'musicbrainz'
                        )
                    ),
                source_url TEXT,
                source_title TEXT,
                source_text TEXT,
                source_engine TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (candidate_id)
                    REFERENCES discovery_candidates(id)
                    ON DELETE CASCADE,
                UNIQUE (candidate_id, source_type, source_url)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS candidate_videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id INTEGER NOT NULL,
                video_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                channel TEXT,
                duration_seconds INTEGER,
                thumbnail TEXT,
                url TEXT NOT NULL,
                channel_is_verified INTEGER
                    CHECK (
                        channel_is_verified IN (0, 1)
                        OR channel_is_verified IS NULL
                    ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (candidate_id)
                    REFERENCES discovery_candidates(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS candidate_feedback (
                candidate_id INTEGER PRIMARY KEY,
                feedback_type TEXT NOT NULL
                    CHECK (feedback_type IN ('like', 'dislike')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (candidate_id)
                    REFERENCES discovery_candidates(id)
                    ON DELETE CASCADE
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_candidates_status
            ON discovery_candidates(candidate_status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_candidate_evidence_candidate
            ON candidate_evidence(candidate_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_candidate_videos_candidate
            ON candidate_videos(candidate_id)
        """)


if __name__ == "__main__":
    initialize_candidate_database()
    print("Discovery candidate database tables initialized.")
