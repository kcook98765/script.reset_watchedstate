import tempfile
import unittest
from pathlib import Path

from lib.maintenance_scheduler import AttemptState, POLL_SECONDS, Schedule, run_loop


class Clock:
    def __init__(self, duration, start=100_000, step=None):
        self.elapsed = 0
        self.duration = duration
        self.start = start
        self.step = step
        self.waits = []

    def abortRequested(self):
        return self.elapsed >= self.duration

    def waitForAbort(self, seconds):
        self.waits.append(seconds)
        self.elapsed += self.step or seconds
        return self.abortRequested()


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = AttemptState(Path(tmp.name) / "schedule.json")
        self.attempts = []
        self.notifications = []
        self.logs = []

    def run_schedule(self, clock, config=None, playing=lambda: False, statuses=(), ready=lambda: True):
        statuses = iter(statuses)

        def attempt(trigger, background):
            self.attempts.append((clock.elapsed, trigger, background))
            self.assertEqual(self.state.load(), clock.start + clock.elapsed)
            return next(statuses, "completed")

        run_loop(
            clock, config or (lambda: Schedule(True, True, 30, 3600, True, True)),
            playing, attempt, self.state, lambda: self.notifications.append(clock.elapsed),
            self.logs.append, wall_time=lambda: clock.start + clock.elapsed,
            monotonic=lambda: clock.elapsed, ready=ready,
        )
        self.assertTrue(all(0 < seconds <= POLL_SECONDS for seconds in clock.waits))

    def test_playback_defers_startup_without_consuming_it(self):
        clock = Clock(90)
        self.run_schedule(clock, playing=lambda: clock.elapsed < 60)
        self.assertEqual(self.attempts, [(60, "startup", True)])
        self.assertEqual(self.notifications, [60])
        self.assertEqual(self.state.load(), 100_060)

    def test_busy_and_deferred_retry_same_trigger(self):
        self.run_schedule(Clock(95), statuses=("busy", "deferred", "completed"))
        self.assertEqual(self.attempts, [
            (30, "startup", True), (45, "startup", True), (60, "startup", True),
        ])
        self.assertEqual(self.notifications, [60])

    def test_restart_does_not_repeat_and_uses_original_attempt_for_repeat(self):
        self.state.save(99_970)
        self.run_schedule(Clock(3700))
        self.assertEqual(self.attempts, [(3570, "scheduled", True)])

    def test_first_run_without_startup_uses_interval(self):
        self.run_schedule(Clock(3700), lambda: Schedule(True, False, 30, 3600, True, False))
        self.assertEqual(self.attempts, [(3600, "scheduled", True)])
        self.assertEqual(self.notifications, [])

    def test_late_activation_and_authorization_preserve_startup_due_event(self):
        clock = Clock(140)
        self.run_schedule(clock, lambda: Schedule(clock.elapsed >= 60, True, 30, 3600, True, True),
                          ready=lambda: clock.elapsed >= 105)
        self.assertEqual(self.attempts, [(105, "startup", True)])
        self.assertEqual(self.state.load(), 100_105)

    def test_unapproved_startup_does_not_write_timestamp_or_notify(self):
        self.run_schedule(Clock(120), ready=lambda: False)
        self.assertEqual(self.attempts, [])
        self.assertIsNone(self.state.load())
        self.assertEqual(self.notifications, [])

    def test_blocked_after_preflight_rolls_back_and_retries(self):
        self.run_schedule(Clock(75), statuses=("blocked", "completed"))
        self.assertEqual(self.attempts, [(30, "startup", True), (45, "startup", True)])
        self.assertEqual(self.notifications, [45])
        self.assertEqual(self.state.load(), 100_045)

    def test_interval_due_event_waits_for_approval(self):
        self.state.save(96_300)
        clock = Clock(120)
        self.run_schedule(clock, lambda: Schedule(True, False, 30, 3600, True, True),
                          ready=lambda: clock.elapsed >= 75)
        self.assertEqual(self.attempts, [(75, "scheduled", True)])

    def test_interruption_after_write_does_not_replay_startup(self):
        self.run_schedule(Clock(75), statuses=("interrupted",))
        self.assertEqual(self.attempts, [(30, "startup", True)])
        self.assertEqual(self.state.load(), 100_030)
        self.assertEqual(self.notifications, [])

    def test_deferred_attempt_restores_timestamp_on_shutdown(self):
        self.state.save(99_000)
        self.run_schedule(Clock(31), statuses=("deferred",))
        self.assertEqual(self.state.load(), 99_000)

    def test_corrupt_state_fails_closed(self):
        self.state.path.write_text('{"last_attempt": NaN}', encoding="utf-8")
        self.run_schedule(Clock(45))
        self.assertEqual(self.attempts, [])
        self.assertTrue(self.logs)

    def test_backwards_clock_normalizes_timestamp_without_invoking_engine(self):
        self.state.save(103_000)
        self.run_schedule(Clock(60))
        self.assertEqual(self.state.load(), 100_000)
        self.assertEqual(self.attempts, [])

    def test_abort_before_startup_delay(self):
        self.run_schedule(Clock(15))
        self.assertEqual(self.attempts, [])
        self.assertIsNone(self.state.load())


if __name__ == "__main__":
    unittest.main()
