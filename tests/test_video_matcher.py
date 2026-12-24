import unittest

from music_discovery.video_matcher import classify_video_match


class VideoMatcherTests(unittest.TestCase):

    def test_matches_studio_recording(self):
        self.assertEqual(
            classify_video_match(
                "Viva La Vida", "Coldplay", "Viva La Vida",
                "Coldplay - Viva La Vida (Official Video)"
            ),
            "match",
        )

    def test_matches_same_version_type(self):
        self.assertEqual(
            classify_video_match(
                "Viva La Vida", "Coldplay", "Live at Wembley",
                "Coldplay - Viva La Vida (Live)"
            ),
            "match",
        )

    def test_treats_featured_collaboration_as_uncertain(self):
        self.assertEqual(
            classify_video_match(
                "her", "JVKE", "her",
                'JVKE - "her" (feat. ZVC)',
            ),
            "uncertain",
        )

    def test_detects_live_studio_conflict(self):
        self.assertEqual(
            classify_video_match(
                "Viva La Vida", "Coldplay", "Studio Version",
                "Coldplay - Viva La Vida (Live)"
            ),
            "mismatch",
        )

    def test_detects_acoustic_conflict(self):
        self.assertEqual(
            classify_video_match(
                "Song", "Artist", "Song (Acoustic)",
                "Artist - Song (Remastered)"
            ),
            "mismatch",
        )

    def test_missing_version_information_is_uncertain(self):
        self.assertEqual(
            classify_video_match(
                "Song", "Artist", "Song (Live)",
                "Artist - Song"
            ),
            "uncertain",
        )

    def test_rejects_wrong_song(self):
        self.assertEqual(
            classify_video_match(
                "Viva La Vida", "Coldplay", "Studio Version",
                "Coldplay - Yellow"
            ),
            "mismatch",
        )

    def test_rejects_wrong_artist(self):
        self.assertEqual(
            classify_video_match(
                "Viva La Vida", "Coldplay", "Studio Version",
                "Another Artist - Viva La Vida"
            ),
            "mismatch",
        )

    def test_missing_metadata_is_uncertain(self):
        self.assertEqual(
            classify_video_match("", "Coldplay", None, "Viva La Vida"),
            "uncertain",
        )

    def test_matches_japanese_title_and_artist(self):
        self.assertEqual(
            classify_video_match(
                "夜に駆ける", "YOASOBI", None,
                "YOASOBI「夜に駆ける」Official Music Video",
            ),
            "match",
        )

    def test_japanese_version_label_is_detected(self):
        self.assertEqual(
            classify_video_match(
                "夜に駆ける", "YOASOBI", None,
                "YOASOBI「夜に駆ける」ライブ",
            ),
            "uncertain",
        )


if __name__ == "__main__":
    unittest.main()
