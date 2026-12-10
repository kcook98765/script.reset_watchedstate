"""Read-only maintenance status; renderer data is telemetry, not a safety gate."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import time

import xbmcgui
from lib.maintenance_scheduler import AttemptState, read_schedule, schedule_timing

ELIGIBLE = (32107, 32108)

STATUSES = {"completed": 32122, "interrupted": 32123, "failed": 32124,
            "partial": 32125, "cancelled": 32126, "deferred": 32127,
            "blocked": 32128, "busy": 32129, "running": 32130}


class Observer:
    """Volatile, per-profile service timing, never saved to the user library."""

    def __init__(self, base, clock=time.monotonic):
        self.key = "ResetWatchedstate.Status." + sha256(str(Path(base)).encode()).hexdigest()
        self.clock = clock

    def write(self, started, pending, running):
        try:
            xbmcgui.Window(10000).setProperty(self.key, json.dumps(
                [started, self.clock(), pending, running], separators=(",", ":")))
        except Exception:  # UI telemetry must never change scheduler behavior.
            pass

    def clear(self):
        try:
            xbmcgui.Window(10000).clearProperty(self.key)
        except Exception:  # UI telemetry must never change scheduler behavior.
            pass

    def read(self):
        try:
            started, seen, pending, running = json.loads(
                xbmcgui.Window(10000).getProperty(self.key))
            now = self.clock()
            if not all(type(x) in (int, float) and math.isfinite(x) for x in (started, seen)):
                return None
            if not 0 <= started <= seen <= now or now - seen > 45:
                return None
            if type(pending) is not bool or type(running) is not bool:
                return None
            return now - started, pending, running
        except (RuntimeError, ValueError, TypeError, AttributeError):
            return None


def last_automatic(path):
    """Return only run metadata; never create, migrate, or write the journal."""
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
        return db.execute(
            "SELECT started_at, dry_run, status FROM runs "
            "WHERE trigger IN ('automatic','startup','scheduled') ORDER BY id DESC LIMIT 1"
        ).fetchone()


def format_time(moment):
    return moment.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def describe_status(base, addon, eligibility_label, *, now=time.time, clock=time.monotonic):
    lang = addon.getLocalizedString
    lines = [lang(eligibility_label)]
    scope = addon.getSettingInt("mediascope")
    days = addon.getSettingInt("numberofdays")
    if scope in (0, 1, 2) and 0 <= days <= 36500:
        lines.append(lang(32133).format(lang(32507 + scope), days))
    config = read_schedule(addon)
    status = Observer(base, clock).read() if base else None
    if not config.enabled or not addon.getSettingBool("active"):
        timing = lang(32110)
    elif not base or status is None:
        timing = lang(32111)
    else:
        uptime, pending, running = status
        if running:
            timing = lang(32112)
        else:
            try:
                previous = AttemptState(Path(base) / "maintenance-schedule.json").load()
                instant = now()
                _, due, trigger = schedule_timing(config, uptime, previous, instant, pending)
                if trigger:
                    timing = lang(32113 if eligibility_label in ELIGIBLE else 32131)
                else:
                    timing = lang(32114 if eligibility_label in ELIGIBLE else 32132).format(
                        format_time(datetime.fromtimestamp(due, timezone.utc)))
            except (OSError, ValueError, TypeError, KeyError, OverflowError):
                timing = lang(32115)
    lines.append(timing)
    try:
        previous_run = last_automatic(Path(base) / "maintenance-history.sqlite3") if base else None
        if previous_run:
            when, dry, result = previous_run
            label = STATUSES.get(result, 32121)
            mode = lang(32079 if dry else 32080)
            lines.append(lang(32116).format(format_time(datetime.fromisoformat(when)), mode, lang(label)))
        else:
            lines.append(lang(32117))
    except (OSError, ValueError, TypeError, sqlite3.Error, OverflowError):
        lines.append(lang(32118))
    return "\n\n".join(lines)
