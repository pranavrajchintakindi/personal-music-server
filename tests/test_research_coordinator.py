import unittest
from unittest.mock import patch

from music_discovery import research_coordinator


class ResearchCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.search_patcher = patch(
            "music_discovery.research_coordinator.search_web"
        )
        self.page_patcher = patch(
            "music_discovery.research_coordinator.fetch_page"
        )
        self.musicbrainz_patcher = patch(
            "music_discovery.research_coordinator.search_recordings"
        )
        self.youtube_patcher = patch(
            "music_discovery.research_coordinator.search_youtube"
        )
        self.save_candidate_patcher = patch(
            "music_discovery.research_coordinator.save_candidate"
        )
        self.save_evidence_patcher = patch(
            "music_discovery.research_coordinator.save_candidate_evidence"
        )
        self.save_video_patcher = patch(
            "music_discovery.research_coordinator.save_candidate_video"
        )

        self.search_web = self.search_patcher.start()
        self.fetch_page = self.page_patcher.start()
        self.search_recordings = self.musicbrainz_patcher.start()
        self.search_youtube = self.youtube_patcher.start()
        self.save_candidate = self.save_candidate_patcher.start()
        self.save_evidence = self.save_evidence_patcher.start()
        self.save_video = self.save_video_patcher.start()

        for patcher in (
            self.search_patcher,
            self.page_patcher,
            self.musicbrainz_patcher,
            self.youtube_patcher,
            self.save_candidate_patcher,
            self.save_evidence_patcher,
            self.save_video_patcher,
        ):
            self.addCleanup(patcher.stop)

        self.search_web.return_value = [
            {
                "title": "Viva La Vida - Coldplay",
                "url": "https://example.com/viva",
                "content": "Information about the song.",
                "engine": "example",
            }
        ]
        self.fetch_page.return_value = {
            "url": "https://example.com/viva",
            "title": "Viva La Vida",
            "text": "Coldplay released Viva La Vida.",
            "content_type": "text/html",
            "size_bytes": 100,
        }
        self.search_recordings.return_value = [
            {
                "id": "recording-1",
                "title": "Viva La Vida",
                "artist": "Coldplay",
                "score": 100,
                "releases": [
                    {
                        "id": "release-1",
                        "title": "Viva La Vida",
                        "date": "2008",
                    }
                ],
            }
        ]
        self.search_youtube.return_value = [
            {
                "video_id": "abcdefghijk",
                "title": "Coldplay - Viva La Vida",
                "channel": "Coldplay",
                "duration_seconds": 243,
                "thumbnail": "https://example.com/thumb.jpg",
                "url": "https://www.youtube.com/watch?v=abcdefghijk",
                "channel_is_verified": True,
            }
        ]
        self.save_candidate.return_value = {
            "status": "saved",
            "candidate_id": 7,
            "possible_library_matches": [],
            "possible_candidate_matches": [],
        }
        self.save_evidence.return_value = {
            "status": "saved",
            "evidence_id": 11,
        }
        self.save_video.return_value = {
            "status": "saved",
            "video_id": 13,
            "candidate_id": 7,
        }

    def test_researches_and_saves_a_candidate(self):
        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["candidate_id"], 7)
        self.assertEqual(result["candidates"][0]["videos_saved"], 1)
        self.save_candidate.assert_called_once_with(
            "Viva La Vida",
            "Coldplay",
            album="Viva La Vida",
            release_date="2008",
            musicbrainz_recording_id="recording-1",
            musicbrainz_score=100,
        )
        self.save_evidence.assert_called()
        self.save_video.assert_called_once()

    def test_prefers_dated_release_matching_recording_title(self):
        self.search_recordings.return_value[0]["releases"] = [
            {"id": "release-album", "title": "oh to be loved", "date": "2025-08-22"},
            {"id": "release-single", "title": "Viva La Vida", "date": "2008-05-25"},
        ]

        research_coordinator.research_song("Viva La Vida", "Coldplay")

        self.save_candidate.assert_called_once_with(
            "Viva La Vida",
            "Coldplay",
            album="Viva La Vida",
            release_date="2008-05-25",
            musicbrainz_recording_id="recording-1",
            musicbrainz_score=100,
        )

    def test_saves_search_evidence(self):
        research_coordinator.research_song("Viva La Vida", "Coldplay")

        self.save_evidence.assert_any_call(
            7,
            "search_result",
            "https://example.com/viva",
            source_title="Viva La Vida - Coldplay",
            source_text="Information about the song.",
            source_engine="example",
        )

    def test_saves_retrieved_webpage_evidence(self):
        research_coordinator.research_song("Viva La Vida", "Coldplay")

        self.save_evidence.assert_any_call(
            7,
            "webpage",
            "https://example.com/viva",
            source_title="Viva La Vida",
            source_text="Coldplay released Viva La Vida.",
        )

    def test_continues_when_page_retrieval_fails(self):
        self.fetch_page.side_effect = RuntimeError("Page unavailable")

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["candidates"]), 1)
        self.save_evidence.assert_any_call(
            7,
            "search_result",
            "https://example.com/viva",
            source_title="Viva La Vida - Coldplay",
            source_text="Information about the song.",
            source_engine="example",
        )

    def test_reports_existing_library_recording(self):
        self.save_candidate.return_value = {
            "status": "already_in_library",
            "track_id": 42,
        }

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(
            result["candidates"][0]["status"],
            "already_in_library",
        )
        self.assertEqual(result["candidates"][0]["track_id"], 42)
        self.save_video.assert_not_called()

    def test_reports_already_saved_candidate(self):
        self.save_candidate.return_value = {
            "status": "already_saved",
            "candidate_id": 7,
        }

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(
            result["candidates"][0]["status"],
            "already_saved",
        )
        self.assertEqual(result["candidates"][0]["candidate_id"], 7)

    def test_continues_when_web_search_fails(self):
        self.search_web.side_effect = RuntimeError("Search unavailable")

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["errors"][0]["stage"], "web_search")

    def test_continues_when_youtube_search_fails(self):
        self.search_youtube.side_effect = RuntimeError("YouTube unavailable")

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["candidates"][0]["videos_saved"], 0)
        self.assertEqual(result["errors"][0]["stage"], "youtube_search")

    def test_reports_no_musicbrainz_matches(self):
        self.search_recordings.return_value = []

        result = research_coordinator.research_song(
            "Unknown Song", "Unknown Artist"
        )

        self.assertEqual(result["status"], "no_matches")
        self.assertEqual(result["candidates"], [])
        self.save_candidate.assert_not_called()

    def test_validates_title_and_artist(self):
        with self.assertRaises(ValueError):
            research_coordinator.research_song("", "Coldplay")

        with self.assertRaises(ValueError):
            research_coordinator.research_song("Viva La Vida", "")


    def test_validates_research_limits(self):
        with self.assertRaises(ValueError):
            research_coordinator.research_song(
                "Viva La Vida", "Coldplay", metadata_limit=0
            )

        with self.assertRaises(ValueError):
            research_coordinator.research_song(
                "Viva La Vida", "Coldplay", web_result_limit=21
            )

        with self.assertRaises(ValueError):
            research_coordinator.research_song(
                "Viva La Vida", "Coldplay", page_limit=True
            )

        with self.assertRaises(ValueError):
            research_coordinator.research_song(
                "Viva La Vida", "Coldplay", youtube_limit=0
            )

    def test_reports_musicbrainz_failure(self):
        self.search_recordings.side_effect = RuntimeError(
            "MusicBrainz unavailable"
        )

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        self.assertEqual(result["status"], "error")
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["errors"][0]["stage"], "musicbrainz")
        self.save_candidate.assert_not_called()


    def test_skips_video_with_conflicting_version(self):
        self.search_recordings.return_value[0]["releases"][0]["title"] = (
            "Studio Version"
        )
        self.search_youtube.return_value[0]["title"] = (
            "Coldplay - Viva La Vida (Live)"
        )

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        candidate = result["candidates"][0]
        self.assertEqual(candidate["videos_skipped_mismatch"], 1)
        self.assertEqual(candidate["videos_saved"], 0)
        self.save_video.assert_not_called()

    def test_keeps_video_with_uncertain_version(self):
        self.search_youtube.return_value[0]["title"] = (
            "Coldplay - Viva La Vida (Live)"
        )

        result = research_coordinator.research_song(
            "Viva La Vida", "Coldplay"
        )

        candidate = result["candidates"][0]
        self.assertEqual(candidate["videos_uncertain"], 1)
        self.assertEqual(candidate["videos_saved"], 1)
        self.save_video.assert_called_once()


if __name__ == "__main__":
    unittest.main()
