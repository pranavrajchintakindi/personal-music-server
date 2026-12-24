import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mutagen.id3 import ID3, TIT2, TPE1

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "music_discovery"))
from music_discovery import tagging_writer


class TaggingWriterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "test.db"

        with sqlite3.connect(self.db_path) as connection:
            connection.executescript("""
                CREATE TABLE tracks (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    artist TEXT,
                    album TEXT,
                    genre TEXT,
                    file_path TEXT,
                    music_origin TEXT DEFAULT 'unknown',
                    creator TEXT,
                    updated_at TEXT
                );

                CREATE TABLE tagging_candidates (
                    id INTEGER PRIMARY KEY,
                    track_id INTEGER NOT NULL,
                    review_status TEXT DEFAULT 'pending',
                    title TEXT,
                    artist TEXT,
                    album TEXT,
                    release_date TEXT,
                    genre TEXT,
                    written_at TEXT,
                    updated_at TEXT
                );
            """)

        self.root_patch = patch.object(tagging_writer, "MUSIC_ROOT", self.root)
        self.root_patch.start()

        self.connection_patch = patch.object(
            tagging_writer, "get_connection", side_effect=self.connect
        )
        self.connection_patch.start()

    def tearDown(self):
        self.connection_patch.stop()
        self.root_patch.stop()
        self.temp.cleanup()

    def connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def add_candidate(self, candidate_id, filename):
        path = self.root / filename
        ID3().save(path)

        with self.connect() as connection:
            connection.execute("""
                INSERT INTO tracks (id, title, file_path)
                VALUES (?, 'Downloaded track', ?)
            """, (candidate_id, str(path)))

            connection.execute("""
                INSERT INTO tagging_candidates
                    (id, track_id, title, artist, album, release_date, genre)
                VALUES (?, ?, 'Reviewed title', 'Reviewed artist',
                        'Reviewed album', '2026-04-15', 'Pop')
            """, (candidate_id, candidate_id))

        return path

    def get_rows(self, candidate_id):
        with self.connect() as connection:
            track = connection.execute(
                "SELECT * FROM tracks WHERE id = ?", (candidate_id,)
            ).fetchone()
            candidate = connection.execute(
                "SELECT * FROM tagging_candidates WHERE id = ?",
                (candidate_id,),
            ).fetchone()
        return track, candidate

    def test_origin_controls_artist_and_database_metadata(self):
        cases = [
            ("human", "Reviewed artist", None),
            ("ai", "AI Artist", "Reviewed artist"),
            ("unknown", "Reviewed artist", None),
        ]

        for candidate_id, (origin, expected_artist, expected_creator) in enumerate(
            cases, start=1
        ):
            with self.subTest(origin=origin):
                path = self.add_candidate(candidate_id, f"{candidate_id}.mp3")

                result = tagging_writer.write_approved_candidate(
                    candidate_id, music_origin=origin
                )

                tags = ID3(path)
                track, candidate = self.get_rows(candidate_id)

                self.assertEqual(str(tags["TPE1"]), expected_artist)
                self.assertEqual(str(tags["TIT2"]), "Reviewed title")
                self.assertEqual(track["artist"], expected_artist)
                self.assertEqual(track["music_origin"], origin)
                self.assertEqual(track["creator"], expected_creator)
                self.assertEqual(candidate["review_status"], "approved")
                self.assertEqual(result["music_origin"], origin)
                self.assertTrue(Path(result["backup_path"]).is_file())

    def test_invalid_origin_is_rejected_without_approval(self):
        path = self.add_candidate(1, "invalid.mp3")
        original = path.read_bytes()

        with self.assertRaises(ValueError):
            tagging_writer.write_approved_candidate(1, music_origin="maybe")

        _, candidate = self.get_rows(1)
        self.assertEqual(candidate["review_status"], "pending")
        self.assertEqual(path.read_bytes(), original)

    def test_file_outside_music_root_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        path = outside / "outside.mp3"
        ID3().save(path)

        with self.connect() as connection:
            connection.execute("""
                INSERT INTO tracks (id, title, file_path)
                VALUES (1, 'Downloaded track', ?)
            """, (str(path),))
            connection.execute("""
                INSERT INTO tagging_candidates
                    (id, track_id, title, artist)
                VALUES (1, 1, 'Reviewed title', 'Reviewed artist')
            """)

        with self.assertRaises(FileNotFoundError):
            tagging_writer.write_approved_candidate(1)

        _, candidate = self.get_rows(1)
        self.assertEqual(candidate["review_status"], "pending")
        self.assertFalse(path.with_suffix(".mp3.before-tagging.bak").exists())


    def test_verification_failure_restores_original_and_keeps_pending(self):
        path = self.add_candidate(1, "verification-failure.mp3")
        original = path.read_bytes()
        real_id3 = tagging_writer.ID3
        calls = 0

        def fail_verification(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("Simulated verification failure")
            return real_id3(*args, **kwargs)

        with patch.object(tagging_writer, "ID3", side_effect=fail_verification):
            with self.assertRaisesRegex(RuntimeError, "Simulated verification failure"):
                tagging_writer.write_approved_candidate(1, music_origin="human")

        track, candidate = self.get_rows(1)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(candidate["review_status"], "pending")
        self.assertEqual(track["artist"], None)
        self.assertEqual(track["music_origin"], "unknown")
        self.assertTrue(path.with_suffix(".mp3.before-tagging.bak").is_file())


if __name__ == "__main__":
    unittest.main()
