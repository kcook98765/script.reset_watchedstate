"""Unit tests for the local history database, no Kodi or network required."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from lib.maintenance_history import Journal


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "profile" / "history.sqlite"
        self.journal = Journal(self.path)
        self.item = {"kind": "movie", "id": 1, "label": "Demo Movie",
                     "playcount": 5, "lastplayed": "2020-01-01 09:34:56"}

    def test_durable_state_and_report_counts(self):
        run = self.journal.start("manual", False, ("movie", "episode"), 90)
        item_id = self.journal.add(run, self.item)
        fresh = Journal(self.path)
        before = fresh.list_items(run)[0]
        self.assertEqual((before["status"], before["playcount"], before["lastplayed"]),
                         ("pending", 5, self.item["lastplayed"]))
        with self.assertRaises(ValueError):
            fresh.finish(run, "completed")
        fresh.mark(item_id, "success", {"playcount": 0, "lastplayed": ""})
        fresh.add(run, {**self.item, "kind": "episode"}, "skipped")
        fresh.finish(run, "partial")
        row = self.journal.list_runs()[0]
        self.assertEqual(row["scope"], ["movie", "episode"])
        self.assertEqual((row["counts"]["success"], row["skipped"], row["pending"]), (1, 1, 0))
        self.assertEqual(self.journal.list_items(run)[0]["observed"], {"playcount": 0, "lastplayed": ""})
        with self.assertRaises(ValueError):
            fresh.mark(item_id, "uncertain")

    def test_trigger_and_arming(self):
        startup = self.journal.start("startup", False, "movie", 15)
        self.journal.finish(startup, "deferred")
        scheduled = self.journal.start("scheduled", False, "movie", 15)
        key = self.journal.add(scheduled, self.item, "candidate")
        self.journal.mark(key, "pending")
        self.assertEqual(Journal(self.path).list_items(scheduled, limit=1)[0]["status"], "pending")
        self.assertEqual(self.journal.list_items(scheduled, limit=0), [])
        self.journal.mark(key, "uncertain", error="write_unverified")
        self.journal.finish(scheduled, "partial")
        self.assertEqual(self.journal.list_items(scheduled)[0]["error"], "write_unverified")
        self.assertEqual([row["trigger"] for row in self.journal.list_runs(limit=2)],
                         ["scheduled", "startup"])

    def test_dry_run_is_not_a_write(self):
        run = self.journal.start("automatic", True, "movie", 15)
        with self.assertRaises(ValueError):
            self.journal.add(run, self.item)
        key = self.journal.add(run, self.item, "candidate")
        with self.assertRaises(ValueError):
            self.journal.mark(key, "pending")
        self.journal.finish(run, "completed")
        row = self.journal.list_runs()[0]
        self.assertTrue(row["dry_run"])
        self.assertEqual((row["candidate"], row["success"]), (1, 0))

    def test_unverified_write_is_uncertain_after_interrupt(self):
        run = self.journal.start("manual", False, "movie", 5)
        successful = self.journal.add(run, self.item)
        self.journal.mark(successful, "success", {"playcount": 0})
        self.journal.add(run, {**self.item, "id": 2})
        self.journal.add(run, {**self.item, "id": 3}, "candidate")
        self.assertEqual(Journal(self.path).reconcile(), 1)
        row = self.journal.list_runs()[0]
        self.assertEqual((row["status"], row["success"], row["uncertain"], row["candidate"]),
                         ("interrupted", 1, 1, 1))
        self.assertEqual(self.journal.reconcile(), 0)

    def test_sanitizes_paths_metadata_and_errors_at_rest(self):
        sensitive = "test-secret-never-persist"
        run = self.journal.start("manual", False, "movie", 5)
        key = self.journal.add(run, {**self.item, "file": f"smb://usr:{sensitive}@private/fixture",
                                     "label": f"http://host/?token={sensitive}",
                                     "title": f"https%3A%2F%2Fhost%2F{sensitive}",
                                     "uniqueid": {"provider": sensitive}})
        self.journal.mark(key, "failed", {"playcount": 3, "lastplayed": sensitive, "file": sensitive}, sensitive)
        self.assertNotIn(sensitive.encode(), self.path.read_bytes())
        row = self.journal.list_items(run)[0]
        self.assertEqual((row["label"], row["title"], row["error"], row["observed"]),
                         ("movie 1", None, "error", {"playcount": 3}))
        self.assertEqual(len(row["file_fingerprint"]), 64)
        self.assertEqual(len(row["uniqueid_fingerprint"]), 64)

    def test_retention_keeps_pending_and_uncertain_and_cascades(self):
        resolved = self.journal.start("manual", True, "movie", 5)
        self.journal.add(resolved, self.item, "candidate")
        self.journal.finish(resolved, "completed")
        uncertain = self.journal.start("manual", False, "movie", 5)
        self.journal.add(uncertain, self.item)
        self.journal.reconcile(uncertain)
        pending = self.journal.start("manual", False, "movie", 5)
        self.journal.add(pending, self.item)
        with sqlite3.connect(self.path) as conn:
            conn.execute("UPDATE runs SET finished_at='2020-01-01' WHERE finished_at IS NOT NULL")
        self.assertEqual(self.journal.cleanup(), 1)
        self.assertEqual(self.journal.list_items(resolved), [])
        self.assertEqual(self.journal.cleanup(max_bytes=0), 0)
        self.assertEqual([row["run_id"] for row in self.journal.list_runs()], [pending, uncertain])

    def test_size_policy_reclaims_resolved_runs(self):
        run = self.journal.start("manual", True, "movie", 5)
        for idx in range(1, 150):
            self.journal.add(run, {**self.item, "id": idx, "title": "x" * 250}, "candidate")
        self.journal.finish(run, "completed")
        initial = self.path.stat().st_size
        self.assertEqual(self.journal.cleanup(max_bytes=initial - 4096), 1)
        self.assertLess(self.path.stat().st_size, initial)
