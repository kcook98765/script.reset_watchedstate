"""Cooperative, restart-aware scheduling for Kodi's background service."""

import json
import math
import os
from pathlib import Path
import tempfile
import time
from dataclasses import dataclass

POLL_SECONDS = 15
RESTART_GUARD_SECONDS = 300
RETRY_STATUSES = frozenset(("blocked", "busy", "deferred"))


@dataclass(frozen=True)
class Schedule:
    enabled: bool
    startup: bool
    delay_seconds: int
    interval_seconds: int
    defer_playback: bool
    notify: bool


def read_schedule(addon):
    return Schedule(
        enabled=addon.getSettingBool("active") and addon.getSettingBool("auto_enabled"),
        startup=addon.getSettingBool("auto_startup"),
        delay_seconds=max(0, min(3600, addon.getSettingInt("auto_delay"))),
        interval_seconds=3600 * max(1, min(720, addon.getSettingInt("auto_interval_hours"))),
        defer_playback=addon.getSettingBool("auto_defer_playback"),
        notify=addon.getSettingBool("auto_notify"),
    )


class AttemptState:
    """Only a timestamp; no media information or authorization is persisted."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        value = json.loads(raw)["last_attempt"]
        if value is None:
            return None
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("Invalid last attempt timestamp")
        return value

    def save(self, timestamp):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, delete=False
            ) as stream:
                name = stream.name
                json.dump({"last_attempt": timestamp}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)


def schedule_timing(config, uptime, previous, now, startup_pending):
    elapsed = None if previous is None else max(0, now - previous)
    if startup_pending and (not config.startup or (
        elapsed is not None and elapsed < RESTART_GUARD_SECONDS
    )):
        startup_pending = False
    interval_remaining = config.interval_seconds - (uptime if elapsed is None else elapsed)
    remaining = max(config.delay_seconds - uptime, 0 if startup_pending else interval_remaining)
    trigger = ("startup" if startup_pending else "scheduled") if remaining <= 0 else None
    return startup_pending, now + max(0, remaining), trigger


def run_loop(monitor, settings, playing, attempt, state, notify, log,
             wall_time=time.time, monotonic=time.monotonic, ready=lambda: True,
             observe=lambda *args: None):
    """Run due work serially and wait interruptibly between observations.

    An attempt is persisted before calling the engine so a crash cannot cause
    immediate repeated execution. Ineligible work does not consume the event.
    Blocked, busy, or deferred responses restore the previous state if conditions
    changed after the preflight.
    """
    def report(*values):
        try:
            observe(*values)
        except Exception:  # Status-only reporting cannot interfere with maintenance.
            pass

    started = monotonic()
    startup_pending = True
    retry_baseline = None
    retry_pending = False
    while not monitor.abortRequested():
        try:
            if retry_pending:
                state.save(retry_baseline)
                retry_pending = False
            config = settings()
            if config.enabled:
                now = wall_time()
                uptime = monotonic() - started
                previous = state.load()
                if previous is not None and previous > now:
                    # A backward clock adjustment must not postpone runs forever.
                    state.save(now)
                    previous = now
                startup_pending, _, trigger = schedule_timing(
                    config, uptime, previous, now, startup_pending)
                report(started, startup_pending, False)
                if trigger and not (config.defer_playback and playing()) and ready():
                    if monitor.abortRequested():
                        return
                    state.save(now)
                    startup_pending = False
                    report(started, startup_pending, True)
                    try:
                        status = attempt(trigger, background=True)
                    except Exception:
                        log("Automatic maintenance failed before returning a status")
                    else:
                        if status in RETRY_STATUSES:
                            retry_baseline = previous
                            retry_pending = True
                            startup_pending = trigger == "startup"
                            state.save(previous)
                            retry_pending = False
                        elif config.notify and status == "completed":
                            notify()
                    finally:
                        report(started, startup_pending, False)
            else:
                report(started, startup_pending, False)
        except (OSError, ValueError, TypeError, KeyError):
            log("Automatic maintenance could not read or save its scheduling state")
        if monitor.waitForAbort(POLL_SECONDS):
            break
