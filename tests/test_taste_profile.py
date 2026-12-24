import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_discovery import database, taste_profile


class TasteProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "test.db"
        self.data_dir_patcher = patch.object(database, "DATA_DIR", Path(self.temp_dir.name))
        self.database_path_patcher = patch.object(database, "DATABASE_PATH", self.database_path)
        self.path_patcher = patch.object(taste_profile, "DATABASE_PATH", self.database_path)
        self.data_dir_patcher.start()
        self.database_path_patcher.start()
        self.path_patcher.start()
        self.addCleanup(self.data_dir_patcher.stop)
        self.addCleanup(self.database_path_patcher.stop)
        self.addCleanup(self.path_patcher.stop)
        database.initialize_database()

    def test_explicit_download_save_is_a_taste_signal_while_origin_is_unknown(self):
        with database.get_connection() as connection:
            cursor = connection.execute("""
                INSERT INTO tracks (title, artist, file_path, status, music_origin)
                VALUES ('Downloaded Song', 'New Artist', '/music/new.mp3',
                        'downloaded', 'unknown')
            """)
            connection.execute(
                "INSERT INTO feedback (track_id, feedback_type) VALUES (?, 'save')",
                (cursor.lastrowid,),
            )

        profile = taste_profile.build_taste_profile()

        self.assertEqual(profile["baseline"]["eligible_track_count"], 0)
        self.assertEqual(profile["feedback"]["counts"], {"save": 1})
        self.assertEqual(profile["feedback"]["records"][0]["artist"], "New Artist")


if __name__ == "__main__":
    unittest.main()
