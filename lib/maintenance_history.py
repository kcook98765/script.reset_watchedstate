"""Private local watched-state audit history. Mutations require the engine lease."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
import re
import sqlite3
from urllib.parse import unquote

STATES = ("pending", "candidate", "skipped", "failed", "uncertain", "success")
KINDS = ("movie", "episode")
ERRORS = ("changed", "missing", "rpc", "read", "write", "verify", "interrupted", "cancelled",
          "journal", "error", "unverified", "conflict", "read_failed", "safety_changed",
          "verify_failed", "write_unverified")
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT,
    trigger TEXT NOT NULL, dry_run INTEGER NOT NULL, scope TEXT NOT NULL,
    days INTEGER NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    item_key INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, id INTEGER NOT NULL, label TEXT NOT NULL, title TEXT, showtitle TEXT,
    season INTEGER, episode INTEGER, playcount INTEGER NOT NULL, lastplayed TEXT NOT NULL,
    file_fingerprint TEXT, uniqueid_fingerprint TEXT, status TEXT NOT NULL, observed TEXT, error TEXT,
    UNIQUE(run_id, kind, id)
);
"""


def _stamp(moment=None):
    return (moment or datetime.now(timezone.utc)).isoformat(timespec="microseconds")


def _text(value):
    if not isinstance(value, str):
        return None
    probe = unquote(value)
    if (re.search(r"[\\/]|\w+:[^\s]+@|\b(?:password|token|api[_-]?key)\s*=", probe, re.I)
            or any(ord(char) < 32 for char in value)):
        return None
    return value[:256] or None


def _int(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def _date(value):
    if isinstance(value, str) and len(value) <= 40:
        try:
            return datetime.fromisoformat(value).isoformat(sep=" ")
        except ValueError:
            pass
    return None


def _hash(value):
    return sha256(value.encode("utf-8", errors="replace")).hexdigest()


class Journal:
    """Each mutation is a FULL-synchronous transaction; write to Kodi only after it returns."""

    def __init__(self, path):
        self.path = os.fspath(path)
        if not self.path or self.path == ":memory:":
            raise ValueError("Persistent history database required")
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, mode=0o700, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self._db() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Unrecognized history schema")
            if not version:
                db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\nPRAGMA user_version=1; COMMIT;")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db

    def start(self, trigger, dry_run, scope, days):
        kinds = (scope,) if isinstance(scope, str) else tuple(scope)
        if (trigger not in ("manual", "automatic", "startup", "scheduled") or not kinds or any(kind not in KINDS for kind in kinds)
                or _int(days) is None or days > 36500):
            raise ValueError("Invalid history run")
        with self._db() as db:
            return db.execute(
                "INSERT INTO runs(started_at, trigger, dry_run, scope, days, status) "
                "VALUES(?, ?, ?, ?, ?, 'running')",
                (_stamp(), trigger, bool(dry_run), json.dumps(list(dict.fromkeys(kinds))), days),
            ).lastrowid

    def add(self, run_id, item, status="pending"):
        kind, media_id = item.get("kind"), _int(item.get("id"))
        count, lastplayed = _int(item.get("playcount")), _date(item.get("lastplayed"))
        if kind not in KINDS or not media_id or count is None or not lastplayed or status not in STATES:
            raise ValueError("Invalid watched-state before record")
        path, uniqueids = item.get("file"), item.get("uniqueid")
        safe_ids = {key: val for key, val in uniqueids.items() if isinstance(key, str) and isinstance(val, str)
                    } if isinstance(uniqueids, dict) else {}
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT status, dry_run FROM runs WHERE id=?", (run_id,)).fetchone()
            if (not run or run["status"] != "running"
                    or (run["dry_run"] and status in ("pending", "success", "uncertain"))):
                raise ValueError("Cannot add that item to this history run")
            return db.execute(
                "INSERT INTO items(run_id, kind, id, label, title, showtitle, season, episode, "
                "playcount, lastplayed, file_fingerprint, uniqueid_fingerprint, status) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, kind, media_id, _text(item.get("label")) or f"{kind} {media_id}",
                 _text(item.get("title")), _text(item.get("showtitle")),
                 _int(item.get("season")), _int(item.get("episode")), count, lastplayed,
                 _hash(path) if isinstance(path, str) and path else None,
                 _hash(json.dumps(safe_ids, sort_keys=True)) if safe_ids else None, status),
            ).lastrowid

    def mark(self, item_key, status, observed=None, error=None):
        if status not in STATES:
            raise ValueError("Invalid history item status")
        state = None
        if isinstance(observed, dict):
            clean = {"playcount": _int(observed.get("playcount")),
                     "lastplayed": "" if observed.get("lastplayed") == "" else _date(observed.get("lastplayed"))}
            state = json.dumps({key: val for key, val in clean.items() if val is not None})
        code = (error if isinstance(error, str) and error in ERRORS else "error") if error else None
        with self._db() as db:
            written = db.execute(
                "UPDATE items SET status=?, observed=?, error=? WHERE item_key=? "
                "AND EXISTS (SELECT 1 FROM runs WHERE runs.id=items.run_id AND status='running' "
                "AND (dry_run=0 OR ? NOT IN ('pending', 'success', 'uncertain')))",
                (status, state, code, item_key, status),
            ).rowcount
            if written != 1:
                raise ValueError("History item is not writable")

    def finish(self, run_id, status):
        if status not in ("completed", "complete", "success", "failed", "partial", "cancelled",
                          "canceled", "dry_run", "interrupted", "skipped", "uncertain", "deferred"):
            raise ValueError("Invalid terminal history status")
        with self._db() as db:
            written = db.execute(
                "UPDATE runs SET finished_at=?, status=? WHERE id=? AND status='running' AND NOT EXISTS "
                "(SELECT 1 FROM items WHERE run_id=runs.id AND status='pending')",
                (_stamp(), status, run_id),
            ).rowcount
            if written != 1:
                raise ValueError("History run is not active or has pending items")

    def reconcile(self, run_id=None):
        """Run only under the engine lease; an unobserved write is never a success."""
        where = "status='running'"
        args = ()
        if run_id is not None:
            where += " AND id=?"
            args = (run_id,)
        with self._db() as db:
            db.execute(
                "UPDATE items SET status='uncertain', error='interrupted' WHERE status='pending' "
                "AND run_id IN (SELECT id FROM runs WHERE " + where + ")", args,
            )
            return db.execute("UPDATE runs SET status='interrupted', finished_at=? WHERE " + where,
                              (_stamp(), *args)).rowcount

    def list_runs(self, limit=50):
        if _int(limit) is None:
            raise ValueError("Invalid history limit")
        with self._db() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
            for row in rows:
                counts = {status: 0 for status in STATES}
                counts.update(dict(db.execute("SELECT status, COUNT(*) FROM items WHERE run_id=? GROUP BY status",
                                              (row["id"],)).fetchall()))
                row.update(counts, counts=counts, run_id=row["id"],
                           dry_run=bool(row["dry_run"]), scope=json.loads(row["scope"]))
        return rows

    def list_items(self, run_id, limit=None):
        if limit is not None and _int(limit) is None:
            raise ValueError("Invalid history limit")
        query = "SELECT * FROM items WHERE run_id=? ORDER BY item_key"
        params = (run_id,) if limit is None else (run_id, limit)
        with self._db() as db:
            rows = [dict(row) for row in db.execute(query if limit is None else query + " LIMIT ?", params)]
        for row in rows:
            row["observed"] = json.loads(row["observed"]) if row["observed"] else None
        return rows

    def cleanup(self, days=90, max_bytes=50 * 1024 * 1024):
        """Retire only finished, resolved runs. The journal can exceed its budget."""
        if _int(days) is None or days > 36500 or _int(max_bytes) is None:
            raise ValueError("Invalid history retention")
        cutoff = _stamp(datetime.now(timezone.utc) - timedelta(days=days))
        resolved = ("finished_at IS NOT NULL AND status!='running' AND NOT EXISTS "
                    "(SELECT 1 FROM items WHERE items.run_id=runs.id AND items.status IN ('pending','uncertain'))")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            removed = (db.execute("DELETE FROM runs WHERE " + resolved + " AND finished_at < ?", (cutoff,)).rowcount
                       if days else 0)
            size = db.execute("PRAGMA page_size").fetchone()[0]
            while True:
                pages = db.execute("PRAGMA page_count").fetchone()[0]
                spare = db.execute("PRAGMA freelist_count").fetchone()[0]
                if not max_bytes or (pages - spare) * size <= max_bytes:
                    break
                batch = db.execute("DELETE FROM runs WHERE id IN (SELECT id FROM runs WHERE " + resolved
                                   + " ORDER BY finished_at, id LIMIT 1)").rowcount
                if not batch:
                    break
                removed += batch
            db.commit()
            if removed and (spare or (max_bytes and pages * size > max_bytes)):
                db.execute("VACUUM")
            return removed
