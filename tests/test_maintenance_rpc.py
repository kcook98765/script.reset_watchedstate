"""Mock-only tests for the bounded Kodi JSON-RPC boundary."""

from datetime import datetime, timezone
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lib import maintenance_rpc as rpc


def movie(item_id=7, count=2, stamp="2026-12-08 22:15:30"):
    return {"movieid": item_id, "label": "A Movie", "title": "A Movie",
            "lastplayed": stamp, "playcount": count, "file": "file:///synthetic.mkv",
            "uniqueid": {"imdb": "synthetic"}}


def episode(item_id=7):
    raw = movie(item_id)
    raw["episodeid"] = raw.pop("movieid")
    raw.update(title="Opening", showtitle="The Show", season=0, episode=1)
    return raw


def page(plural, *rows):
    return {plural: list(rows), "limits": {"start": 0, "end": len(rows), "total": len(rows)}}


class MaintenanceRPC(unittest.TestCase):
    cutoff = datetime(2026, 12, 8, 22, 15, 30, 500000)

    def test_server_filter_and_exact_recheck(self):
        with patch.object(rpc, "rpc", return_value=page(
                "movies", movie(), movie(8, stamp="2026-12-08 22:15:30.5"),
                movie(9, stamp="2026-12-08 22:15:31"), movie(10, count=0),
                movie(11, stamp=""), movie())) as transport:
            items = rpc.collect("movie", self.cutoff)
        self.assertEqual([item["id"] for item in items], [7])
        self.assertEqual(items[0]["uniqueid"], {"imdb": "synthetic"})
        method, params = transport.call_args.args
        self.assertEqual(method, "VideoLibrary.GetMovies")
        self.assertEqual(params["filter"], {"and": [
            {"field": "playcount", "operator": "greaterthan", "value": "0"},
            {"field": "lastplayed", "operator": "before", "value": "2026-12-08 22:15:31"},
        ]})

    def test_whole_second_is_not_rounded_up(self):
        with patch.object(rpc, "rpc", return_value=page("movies", movie())) as transport:
            self.assertEqual(rpc.collect(0, self.cutoff.replace(microsecond=0)), [])
        self.assertEqual(transport.call_args.args[1]["filter"]["and"][1]["value"],
                         "2026-12-08 22:15:30")

    def test_fractional_cutoff_crosses_day_boundary(self):
        with patch.object(rpc, "rpc", return_value=page("movies")) as transport:
            rpc.collect("movie", datetime(2026, 12, 31, 23, 59, 59, 1))
        self.assertEqual(transport.call_args.args[1]["filter"]["and"][1]["value"],
                         "2027-01-01 00:00:00")

    def test_shared_ids_deduplicate_only_within_kind(self):
        with patch.object(rpc, "rpc", side_effect=[page("movies", movie()),
                                                   page("episodes", episode())]):
            items = rpc.collect(("movie", "episode", "movie"), self.cutoff)
        self.assertEqual([(item["kind"], item["id"]) for item in items],
                         [("movie", 7), ("episode", 7)])
        self.assertEqual(items[1]["label"], "The Show · S00E01 · Opening")

    def test_empty_result_may_omit_media_array(self):
        with patch.object(rpc, "rpc", return_value={"limits": {"start": 0, "end": 0, "total": 0}}):
            self.assertEqual(rpc.collect(0, self.cutoff), [])

    def test_incomplete_or_corrupt_collection_is_not_returned(self):
        bad_results = [
            None, {}, {"limits": {"start": 0, "end": 1, "total": 1}},
            {"movies": [movie()], "limits": {"start": 0, "end": 1, "total": 2}},
            page("movies", movie(True)), page("movies", movie(count=True)),
            page("movies", movie(stamp="not a timestamp")),
            page("movies", movie(stamp="2026-12-08 22:15:30+00:00")),
            page("movies", movie(), movie(count=3)),
        ]
        for response in bad_results:
            with self.subTest(response=response), patch.object(rpc, "rpc", return_value=response):
                with self.assertRaises(rpc.RPCError):
                    rpc.collect("movie", self.cutoff)

    def test_second_scope_failure_does_not_return_partial_success(self):
        with patch.object(rpc, "rpc", side_effect=[page("movies", movie()), {}]):
            with self.assertRaises(rpc.RPCError):
                rpc.collect("both", self.cutoff)

    def test_invalid_scope_and_aware_cutoff_do_not_contact_kodi(self):
        with patch.object(rpc, "rpc") as transport:
            for scope, cutoff in [("typo", self.cutoff), (0, self.cutoff.replace(tzinfo=timezone.utc))]:
                with self.assertRaises(rpc.RPCError):
                    rpc.collect(scope, cutoff)
            transport.assert_not_called()

    def test_current_uses_only_targeted_read_and_accepts_unwatched(self):
        with patch.object(rpc, "rpc", return_value={"moviedetails": movie(count=0, stamp="")}) as transport:
            value = rpc.get_current({"kind": "movie", "id": 7})
        self.assertEqual(value["playcount"], 0)
        self.assertEqual(value["lastplayed"], "")
        self.assertEqual(transport.call_args.args[0], "VideoLibrary.GetMovieDetails")
        self.assertEqual(transport.call_args.args[1]["movieid"], 7)

    def test_unknown_or_mismatched_current_fails_closed(self):
        for response in ({}, {"episodedetails": episode(8)}):
            with self.subTest(response=response), patch.object(rpc, "rpc", return_value=response):
                with self.assertRaises(rpc.RPCError):
                    rpc.get_current({"kind": "episode", "id": 7})

    def test_write_only_changes_playcount_and_lastplayed(self):
        with patch.object(rpc, "rpc", return_value="OK") as transport:
            rpc.reset({"kind": "episode", "id": 7, "resume": {"position": 3.0}})
        transport.assert_called_once_with("VideoLibrary.SetEpisodeDetails",
                                          {"episodeid": 7, "playcount": 0, "lastplayed": ""})

    def test_write_failure_is_not_retried(self):
        for result in (False, None, {}, "ok"):
            with self.subTest(result=result), patch.object(rpc, "rpc", return_value=result) as transport:
                with self.assertRaises(rpc.RPCError):
                    rpc.reset({"kind": "movie", "id": 7})
                self.assertEqual(transport.call_count, 1)

    def test_transport_rejects_malformed_or_error_envelopes(self):
        for response in ("not JSON", "[]", '{"jsonrpc":"2.0","result":"OK","id":3}',
                         '{"jsonrpc":"2.0","result":"OK","id":true}',
                         '{"jsonrpc":"2.0","error":{"code":-32602},"id":1}'):
            with self.subTest(response=response), patch.dict(sys.modules, {
                    "xbmc": SimpleNamespace(executeJSONRPC=lambda request: response)}):
                with self.assertRaises(rpc.RPCError):
                    rpc.reset({"kind": "movie", "id": 7})

    def test_transport_accepts_matching_envelope(self):
        def execute(request):
            request = json.loads(request)
            self.assertEqual(request["method"], "VideoLibrary.SetMovieDetails")
            return json.dumps({"jsonrpc": request["jsonrpc"], "id": request["id"], "result": "OK"})

        with patch.dict(sys.modules, {"xbmc": SimpleNamespace(executeJSONRPC=execute)}):
            rpc.reset({"kind": "movie", "id": 7})


if __name__ == "__main__":
    unittest.main()
