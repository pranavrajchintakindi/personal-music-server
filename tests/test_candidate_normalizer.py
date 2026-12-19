import unittest

from music_discovery import candidate_normalizer as normalizer


class CandidateNormalizerTests(unittest.TestCase):
    def test_normalizes_case_whitespace_and_punctuation(self):
        values = [
            normalizer.normalize_title("Viva La Vida"),
            normalizer.normalize_title(" VIVA   LA VIDA "),
            normalizer.normalize_title("Viva-La-Vida"),
        ]

        self.assertEqual(values, ["viva la vida"] * 3)

    def test_preserves_meaningful_version_labels(self):
        studio = normalizer.normalize_title("Viva La Vida")
        live = normalizer.normalize_title("Viva La Vida (Live)")
        acoustic = normalizer.normalize_title("Viva La Vida Acoustic")

        self.assertNotEqual(studio, live)
        self.assertNotEqual(studio, acoustic)

    def test_preserves_unicode_and_accents(self):
        self.assertEqual(
            normalizer.normalize_title("夜に駆ける"),
            "夜に駆ける",
        )
        self.assertEqual(
            normalizer.normalize_artist("Beyoncé"),
            "beyoncé",
        )

    def test_normalizes_unicode_compatibility_characters(self):
        self.assertEqual(
            normalizer.normalize_title("Ｃｏｌｄｐｌａｙ"),
            "coldplay",
        )

    def test_normalizes_candidate(self):
        result = normalizer.normalize_candidate(
            "  Viva La Vida  ",
            "  Coldplay  ",
        )

        self.assertEqual(result, {
            "title": "Viva La Vida",
            "artist": "Coldplay",
            "normalized_title": "viva la vida",
            "normalized_artist": "coldplay",
        })

    def test_rejects_empty_metadata(self):
        for title, artist in (
            ("", "Artist"),
            ("   ", "Artist"),
            ("Song", ""),
            ("Song", "   "),
            (None, "Artist"),
            ("Song", None),
            (123, "Artist"),
        ):
            with self.subTest(title=title, artist=artist):
                with self.assertRaises(ValueError):
                    normalizer.normalize_candidate(title, artist)

    def test_rejects_punctuation_only_title(self):
        with self.assertRaises(ValueError):
            normalizer.normalize_candidate("!!!", "Artist")

    def test_rejects_punctuation_only_artist(self):
        with self.assertRaises(ValueError):
            normalizer.normalize_candidate("Song", "---")

    def test_rejects_non_string_values(self):
        for value in (None, 123, [], {}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalizer.normalize_text(value)


if __name__ == "__main__":
    unittest.main()
