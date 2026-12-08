"""Offline tests for selection, preview and guarded writes."""
from datetime import datetime
import importlib
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


def movie(movie_id, played="2010-01-01 12:00:00", count=1):
    return {"movieid": movie_id, "lastplayed": played,
            "playcount": count, "label": f"Movie {movie_id}"}


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.settings = {"active": True, "dryrun": True, "preventdialog": False, "numberofdays": 365, "mediascope": 0}
        self.calls = []
        self.library = [movie(1), movie(2, "2026-12-07 12:00:00"),
                        movie(3, count=0), movie(4, None), movie(5, "bad timestamp")]
        self.episodes = [{"episodeid": 1, "label": "Pilot", "showtitle": "Show",
                          "season": 1, "episode": 2, "playcount": 1,
                          "lastplayed": "2010-01-02 12:00:00"},
                         {"episodeid": 2, "label": "Recent", "playcount": 1,
                          "lastplayed": "2026-12-07 12:00:00"},
                         {"episodeid": 3, "label": "Unwatched", "playcount": 0,
                          "lastplayed": "2010-01-02 12:00:00"}]
        self.episode_error = False
        self.reply = "OK"
        self.dialog = Mock()
        self.dialog.yesno.return_value = True
        self.addon = Mock()
        self.addon.getSettings.return_value = SimpleNamespace(
            getBool=self.settings.__getitem__, getInt=self.settings.__getitem__)
        self.addon.getLocalizedString.side_effect = {
            32002: "{} items; no changes", 32004: "{} reset, {} failed, {} skipped",
            32006: "{} items older than {} days", 32016: "Review {} items",
        }.get
        self.xbmc = SimpleNamespace(executeJSONRPC=self.handle_rpc, LOGERROR=4, log=Mock())
        self.modules = patch.dict(sys.modules, {
            "xbmc": self.xbmc, "xbmcaddon": SimpleNamespace(Addon=lambda _: self.addon),
            "xbmcgui": SimpleNamespace(Dialog=lambda: self.dialog)})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.mod = importlib.import_module("lib.reset_watchedstate")
        self.mod = importlib.reload(self.mod)
        frozen = Mock(wraps=datetime)
        frozen.now.return_value = datetime(2026, 12, 8, 12)
        self.addCleanup(patch.stopall)
        patch.object(self.mod, "datetime", frozen).start()

    def handle_rpc(self, raw):
        request = json.loads(raw)
        self.calls.append(request)
        if request["method"] == "VideoLibrary.GetMovies":
            response = {"result": {"movies": self.library}} if self.library is not None else {"result": {}}
        elif request["method"] == "VideoLibrary.GetEpisodes":
            response = ({"error": {"code": -32603}} if self.episode_error
                        else {"result": {"episodes": self.episodes}})
        elif isinstance(self.reply, dict):
            response = self.reply
        else:
            response = {"result": self.reply}
        return json.dumps(response)

    def writes(self):
        return [call["params"] for call in self.calls
                if call["method"] in ("VideoLibrary.SetMovieDetails", "VideoLibrary.SetEpisodeDetails")]

    def test_preview_selects_only_old_watched_movie_and_does_not_write(self):
        self.mod.main()
        self.assertEqual(self.writes(), [])
        self.dialog.yesno.assert_not_called()
        self.dialog.textviewer.assert_called_once_with(
            "1 items; no changes", "Movie 1 (2010-01-01 12:00:00)")

    def test_disabled_addon_does_not_read_or_write(self):
        self.settings["active"] = False
        self.mod.main()
        self.assertEqual(self.calls, [])

    def test_three_year_age_boundary(self):
        self.settings["numberofdays"] = 1095
        self.library = [movie(1, "2023-12-10 00:00:00"),
                        movie(2, "2023-12-09 12:00:00"),
                        movie(3, "2023-12-09 11:59:59")]
        self.mod.main()
        self.dialog.textviewer.assert_called_once_with(
            "1 items; no changes", "Movie 3 (2023-12-09 11:59:59)")

    def test_cancel_blocks_write_even_when_informational_dialogs_hidden(self):
        self.settings.update(dryrun=False, preventdialog=True)
        self.dialog.yesno.return_value = False
        self.mod.main()
        self.dialog.yesno.assert_called_once()
        self.assertEqual(self.writes(), [])

    def test_confirmed_reset_is_exact_and_read_again_first(self):
        self.settings["dryrun"] = False
        self.mod.main()
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.writes(), [{"movieid": 1, "playcount": 0, "lastplayed": ""}])

    def test_replayed_movie_is_skipped_after_confirmation(self):
        self.settings["dryrun"] = False
        def replay(*_):
            self.library[0]["lastplayed"] = "2026-12-08 11:59:59"
            return True
        self.dialog.yesno.side_effect = replay
        self.mod.main()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.dialog.ok.call_args.args[-1], "0 reset, 0 failed, 1 skipped")

    def test_write_error_is_reported_as_failure(self):
        self.settings["dryrun"] = False
        self.reply = {"error": {"code": -32602}}
        self.mod.main()
        self.assertEqual(self.dialog.ok.call_args.args[-1], "0 reset, 1 failed, 0 skipped")

    def test_empty_is_no_op_and_does_not_prompt_to_write(self):
        self.library = None
        self.settings["dryrun"] = False
        self.mod.main()
        self.dialog.yesno.assert_not_called()
        self.assertEqual(self.writes(), [])

    def test_read_failure_is_no_op(self):
        self.xbmc.executeJSONRPC = lambda _: '{"error": {"code": -32603}}'
        self.settings["dryrun"] = False
        self.mod.main()
        self.dialog.yesno.assert_not_called()
        self.assertEqual(self.calls, [])
        self.xbmc.log.assert_called_once()

    def test_invalid_days_does_not_read_or_write(self):
        self.settings["numberofdays"] = -1
        self.mod.main()
        self.assertEqual(self.calls, [])

    def test_truncated_movie_list_is_a_read_error(self):
        self.xbmc.executeJSONRPC = lambda _: json.dumps(
            {"result": {"limits": {"total": 2}, "movies": [movie(1)]}})
        with self.assertRaises(self.mod.KodiRPCError):
            self.mod.get_library("movie")

    def test_movies_default_never_reads_episodes(self):
        self.mod.main()
        self.assertTrue(self.calls)
        self.assertTrue(all(c["method"] == "VideoLibrary.GetMovies" for c in self.calls))

    def test_episode_only_preview_shows_episode_identity_and_never_writes(self):
        self.settings["mediascope"] = 1
        self.mod.main()
        self.dialog.textviewer.assert_called_once_with(
            "1 items; no changes", "Show · S01E02 · Pilot (2010-01-02 12:00:00)")
        self.assertEqual([c["method"] for c in self.calls], ["VideoLibrary.GetEpisodes"])
        self.assertEqual(self.writes(), [])

    def test_combined_resets_route_overlapping_ids_to_the_right_methods(self):
        self.settings.update(mediascope=2, dryrun=False, preventdialog=True)
        self.mod.main()
        self.assertEqual(self.writes(), [
            {"movieid": 1, "playcount": 0, "lastplayed": ""},
            {"episodeid": 1, "playcount": 0, "lastplayed": ""},
        ])
        self.assertEqual([c["method"] for c in self.calls[-2:]],
                         ["VideoLibrary.SetMovieDetails", "VideoLibrary.SetEpisodeDetails"])
        self.assertEqual([c[0] for c in self.dialog.mock_calls], ["textviewer", "yesno"])

    def test_episode_read_failure_blocks_even_movie_writes_in_combined_mode(self):
        self.settings.update(mediascope=2, dryrun=False)
        self.episode_error = True
        self.mod.main()
        self.dialog.yesno.assert_not_called()
        self.assertEqual(self.writes(), [])

    def test_episode_replayed_while_confirming_is_skipped(self):
        self.settings.update(mediascope=1, dryrun=False)
        def replay(*_):
            self.episodes[0]["lastplayed"] = "2026-12-08 11:59:59"
            return True
        self.dialog.yesno.side_effect = replay
        self.mod.main()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.dialog.ok.call_args.args[-1], "0 reset, 0 failed, 1 skipped")

    def test_episode_cancel_after_preview_writes_nothing(self):
        self.settings.update(mediascope=1, dryrun=False)
        self.dialog.yesno.return_value = False
        self.mod.main()
        self.assertEqual([c[0] for c in self.dialog.mock_calls], ["textviewer", "yesno"])
        self.assertEqual(self.writes(), [])

    def test_invalid_media_choice_never_reads_or_writes(self):
        self.settings["mediascope"] = 99
        self.mod.main()
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
