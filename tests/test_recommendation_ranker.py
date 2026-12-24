import unittest
from datetime import date

from music_discovery.recommendation_ranker import rank_candidates


class RecommendationRankerTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 20)
        self.profile = {
            "baseline": {
                "tracks": [
                    {
                        "id": 1,
                        "title": "Viva la Vida",
                        "artist": "Coldplay",
                    },
                    {
                        "id": 2,
                        "title": "Yellow",
                        "artist": "Coldplay",
                    },
                    {
                        "id": 3,
                        "title": "Numb",
                        "artist": "Linkin Park",
                    },
                ],
                "artists": [
                    {"artist": "Coldplay", "track_count": 2},
                    {"artist": "Linkin Park", "track_count": 1},
                ],
            }
        }
        self.candidates = [
            {
                "id": 10,
                "title": "New Coldplay Song",
                "artist": "Coldplay",
                "release_date": "2026-11-01",
                "musicbrainz_score": 100,
                "evidence_count": 3,
                "video_count": 1,
            },
            {
                "id": 11,
                "title": "New Linkin Park Song",
                "artist": "Linkin Park",
                "release_date": "2026-09",
                "musicbrainz_score": 95,
                "evidence_count": 2,
                "video_count": 0,
            },
            {
                "id": 12,
                "title": "New Artist Song",
                "artist": "Unknown Artist",
                "release_date": "2026-08-15",
                "musicbrainz_score": 90,
                "evidence_count": 1,
                "video_count": 2,
            },
            {
                "id": 13,
                "title": "Older Discovery",
                "artist": "Another Artist",
                "release_date": "2022-04-01",
            },
        ]

    def rank(self, candidates=None, **kwargs):
        return rank_candidates(
            self.candidates if candidates is None else candidates,
            self.profile,
            today=self.today,
            **kwargs,
        )

    def test_excludes_exact_musicbrainz_recording_already_in_library(self):
        self.profile["baseline"]["tracks"][0][
            "musicbrainz_recording_id"
        ] = "recording-123"

        candidates = [{
            "id": 30,
            "title": "Different Display Title",
            "artist": "Different Display Artist",
            "musicbrainz_recording_id": "recording-123",
            "release_date": "2026-11-01",
        }]

        result = self.rank(candidates)

        self.assertEqual(result["returned_count"], 0)

    def test_returns_recent_and_discovery_groups(self):
        result = self.rank()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["recent_releases"]), 3)
        self.assertEqual(len(result["discoveries"]), 1)
        self.assertEqual(result["returned_count"], 4)

    def test_recent_releases_are_sorted_by_taste_then_date(self):
        result = self.rank()
        recent = result["recent_releases"]

        self.assertEqual(
            [item["candidate_id"] for item in recent],
            [10, 11, 12],
        )

    def test_missing_release_date_is_not_recent(self):
        candidates = [{
            "id": 20,
            "title": "Unknown Date Song",
            "artist": "Unknown Artist",
        }]

        result = self.rank(candidates)

        self.assertEqual(result["recent_releases"], [])
        self.assertEqual(len(result["discoveries"]), 1)

    def test_candidates_without_ids_are_not_lost_between_groups(self):
        candidates = [
            {
                "title": "Recent Song",
                "artist": "Recent Artist",
                "release_date": "2026-11-01",
            },
            {
                "title": "Older Song",
                "artist": "Older Artist",
                "release_date": "2022-04-01",
            },
        ]

        result = self.rank(candidates)

        self.assertEqual(len(result["recent_releases"]), 1)
        self.assertEqual(len(result["discoveries"]), 1)
        self.assertEqual(result["discoveries"][0]["title"], "Older Song")

    def test_excludes_song_already_in_library(self):
        candidates = [{
            "id": 20,
            "title": "Viva-la-Vida!",
            "artist": "COLDPLAY",
            "release_date": "2026-11-01",
        }]

        result = self.rank(candidates)

        self.assertEqual(result["returned_count"], 0)

    def test_excludes_rejected_and_duplicate_candidates(self):
        candidates = [
            {
                "id": 20,
                "title": "Rejected Song",
                "artist": "Artist A",
                "candidate_status": "rejected",
                "release_date": "2026-11-01",
            },
            {
                "id": 21,
                "title": "Duplicate Song",
                "artist": "Artist B",
                "candidate_status": "duplicate",
                "release_date": "2026-11-01",
            },
        ]

        self.assertEqual(self.rank(candidates)["returned_count"], 0)

    def test_deduplicates_same_title_and_artist(self):
        candidates = [
            {
                "id": 20,
                "title": "Same Song",
                "artist": "Same Artist",
                "release_date": "2026-11-01",
            },
            {
                "id": 21,
                "title": "Same-Song!",
                "artist": "SAME ARTIST",
                "release_date": "2026-10-01",
            },
        ]

        result = self.rank(candidates)

        self.assertEqual(result["returned_count"], 1)

    def test_discovery_prefers_different_artists(self):
        candidates = [
            {
                "id": 20,
                "title": "Song One",
                "artist": "New Artist",
            },
            {
                "id": 21,
                "title": "Song Two",
                "artist": "New Artist",
            },
            {
                "id": 22,
                "title": "Song Three",
                "artist": "Other Artist",
            },
        ]

        result = self.rank(
            candidates,
            limit=2,
            recent_limit=0,
            discovery_limit=2,
        )

        self.assertEqual(
            {item["artist"] for item in result["discoveries"]},
            {"New Artist", "Other Artist"},
        )

    def test_taste_score_and_confidence_are_separate(self):
        result = self.rank()
        coldplay = result["recent_releases"][0]

        self.assertGreater(coldplay["taste_score"], 0)
        self.assertEqual(coldplay["taste_match"], "known_artist")
        self.assertEqual(coldplay["confidence"]["musicbrainz_score"], 100)
        self.assertEqual(coldplay["confidence"]["evidence_count"], 3)
        self.assertIn(
            "This artist is represented in your music library.",
            coldplay["reasons"],
        )
        self.assertIn(
            "Released within the last two years.",
            coldplay["reasons"],
        )

    def test_unknown_artist_is_not_a_negative_match(self):
        result = self.rank()
        unknown = next(
            item for item in result["recent_releases"]
            if item["artist"] == "Unknown Artist"
        )

        self.assertEqual(unknown["taste_score"], 0)
        self.assertEqual(unknown["taste_match"], "unknown")

    def test_feedback_changes_artist_affinity_and_explanation(self):
        self.profile["feedback"] = {"records": [
            {"artist": "Coldplay", "feedback_type": "dislike"},
            {"artist": "Coldplay", "feedback_type": "dislike"},
        ]}
        result = self.rank()
        coldplay = next(
            item for item in result["recent_releases"]
            if item["artist"] == "Coldplay"
        )

        self.assertLess(coldplay["taste_score"], 40)
        self.assertTrue(any("feedback lowered" in reason for reason in coldplay["reasons"]))

    def test_saved_download_can_influence_artist_affinity(self):
        self.profile["feedback"] = {"records": [
            {"artist": "Unknown Artist", "feedback_type": "save"},
        ]}
        result = self.rank()
        candidate = next(
            item for item in result["recent_releases"]
            if item["artist"] == "Unknown Artist"
        )

        self.assertEqual(candidate["taste_match"], "feedback_artist")
        self.assertTrue(any("saved music" in reason for reason in candidate["reasons"]))

    def test_invalid_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            self.rank(limit=-1)

        with self.assertRaises(ValueError):
            self.rank(limit=9)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            self.rank(candidates="not a list")

        with self.assertRaises(ValueError):
            rank_candidates([], [], today=self.today)

    def test_old_release_does_not_enter_recent_group(self):
        candidates = [{
            "id": 20,
            "title": "Old Song",
            "artist": "Old Artist",
            "release_date": "2022-01-01",
        }]

        result = self.rank(candidates)

        self.assertEqual(result["recent_releases"], [])
        self.assertEqual(len(result["discoveries"]), 1)


if __name__ == "__main__":
    unittest.main()
