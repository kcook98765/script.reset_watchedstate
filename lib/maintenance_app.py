"""Kodi entry point and shared, journal-before-write maintenance engine."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
import sys
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from lib.maintenance_history import Journal
from lib import maintenance_rpc as remote
from lib.maintenance_status import describe_status

ADDON = "script.reset_watchedstate"
SCOPES = {0: ("movie",), 1: ("episode",), 2: ("movie", "episode")}


def profile(addon):
    translated = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    if not translated:
        raise OSError("Kodi did not supply an add-on profile")
    path = Path(translated)
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def lease(path):
    # Separate database exclusively coordinates processes. Locks are released
    # by SQLite when an invocation exits or is killed; no stale lockfile TTL.
    db = sqlite3.connect(str(path / "maintenance-lease.sqlite3"), timeout=0)
    try:
        db.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        db.close()
        if getattr(exc, "sqlite_errorcode", None) in (5, 6) or str(exc) == "database is locked":
            yield False
            return
        raise
    try:
        yield True
    finally:
        db.close()


def policy(addon):
    scope = addon.getSettingInt("mediascope")
    days = addon.getSettingInt("numberofdays")
    return scope, days


def fingerprint(selection):
    return json.dumps({"v": 1, "scope": selection[0], "days": selection[1]},
                      sort_keys=True, separators=(",", ":"))


def allowed(addon, selection, automatic):
    if not addon.getSettingBool("active") or addon.getSettingBool("dryrun") or policy(addon) != selection:
        return False
    if automatic:
        return (addon.getSettingBool("auto_enabled")
                and addon.getSettingString("auto_write_policy") == fingerprint(selection))
    return True


def revoke_changed_policy(addon):
    stored = addon.getSettingString("auto_write_policy")
    if stored not in ("", "unset") and (not addon.getSettingBool("auto_enabled") or
                   stored != fingerprint(policy(addon))):
        addon.setSettingString("auto_write_policy", "unset")


def defer_playback(addon):
    return addon.getSettingBool("auto_defer_playback") and xbmc.Player().isPlaying()


AUTOMATIC_STATUS = {
    "inactive": 32102,
    "disabled": 32103,
    "invalid": 32104,
    "needs_approval": 32105,
    "playback": 32106,
    "dry_run": 32107,
    "approved": 32108,
}


def automatic_status(addon):
    """Read live eligibility without consuming a due event or showing UI."""
    if not addon.getSettingBool("active"):
        return "inactive"
    if not addon.getSettingBool("auto_enabled"):
        return "disabled"
    selection = policy(addon)
    if selection[0] not in SCOPES or not 0 <= selection[1] <= 36500:
        return "invalid"
    dry = addon.getSettingBool("dryrun")
    if not dry and not allowed(addon, selection, True):
        return "needs_approval"
    if defer_playback(addon):
        return "playback"
    return "dry_run" if dry else "approved"


def automatic_ready(addon):
    return automatic_status(addon) in ("dry_run", "approved")


def still_same(old, new, cutoff):
    # Do not reset an ID that was reused, a title that changed, or a replay
    # even if its new last-played date still happens to precede the cutoff.
    def identity(item):
        return (item.get("kind"), item.get("id"), item.get("label"), item.get("file"),
                item.get("uniqueid"), item.get("playcount"), item.get("lastplayed"))
    if not isinstance(new, dict) or identity(old) != identity(new):
        return False
    try:
        when = datetime.fromisoformat(new["lastplayed"])
        return when.tzinfo is None and when < cutoff and type(new.get("playcount")) is int and new["playcount"] > 0
    except (KeyError, TypeError, ValueError):
        return False


def preview(items):
    return "\n".join(f"{item['label']} ({item['lastplayed']})" for item in items)


def run(trigger="manual", background=False):
    addon = xbmcaddon.Addon(ADDON)
    lang = addon.getLocalizedString
    title = addon.getAddonInfo("name")
    automatic = trigger in ("startup", "scheduled")
    dialog = None if automatic else xbmcgui.Dialog()
    if not addon.getSettingBool("active") or (automatic and not addon.getSettingBool("auto_enabled")):
        if dialog is not None:
            dialog.ok(title, lang(32001))
        return "blocked"
    if automatic and defer_playback(addon):
        return "deferred"
    scope_number, days = selection = policy(addon)
    scope = SCOPES.get(scope_number)
    if scope is None or not 0 <= days <= 36500:
        if dialog is not None:
            dialog.ok(title, lang(32017 if scope is None else 32015))
        return "blocked"
    dry = addon.getSettingBool("dryrun")
    revoke_changed_policy(addon)
    if automatic and not dry and not allowed(addon, selection, True):
        return "blocked"
    try:
        base = profile(addon)
        with lease(base) as acquired:
            if not acquired:
                if dialog is not None:
                    dialog.ok(title, lang(32071))
                return "busy"
            return _execute(addon, dialog, base, trigger, automatic, background, selection, scope, days, dry)
    except (OSError, ValueError, sqlite3.Error, remote.RPCError):
        xbmc.log("Reset Watchedstate: maintenance could not complete safely", xbmc.LOGERROR)
        if dialog is not None:
            dialog.ok(title, lang(32072))
        return "failed"


def _execute(addon, dialog, base, trigger, automatic, background, selection, scope, days, dry):
    lang = addon.getLocalizedString
    title = addon.getAddonInfo("name")
    journal = Journal(base / "maintenance-history.sqlite3")
    journal.reconcile()
    run_id = journal.start(trigger, dry, scope, days)
    started = time.time_ns()
    cancel_path = base / "cancel-request"
    monitor = xbmc.Monitor()
    progress = None
    counts = {"success": 0, "skipped": 0, "failed": 0, "uncertain": 0}
    finish = "failed"
    write_attempted = False
    try:
        cutoff = datetime.now() - timedelta(days=days)
        items = remote.collect(scope, cutoff)
        # Candidates (including those never attempted after cancellation) are
        # distinct from a durable write intent marked pending immediately before the RPC.
        registered = [(item, journal.add(run_id, item, status="candidate")) for item in items]
        if dry:
            if dialog is not None:
                dialog.textviewer(lang(32002).format(len(items)), preview(items))
            finish = "completed"
            return "completed"
        if dialog is not None and items:
            if any(item["kind"] == "episode" for item in items):
                dialog.textviewer(lang(32016).format(len(items)), preview(items))
            if not dialog.yesno(title, lang(32006).format(len(items), days)):
                finish = "cancelled"
                return "cancelled"
            progress = xbmcgui.DialogProgressBG() if background else xbmcgui.DialogProgress()
            progress.create(title, lang(32070).format(0, len(items), len(items)))
        for index, (item, key) in enumerate(registered):
            if monitor.abortRequested() or (progress is not None and not background and progress.iscanceled()):
                finish = "cancelled"
                break
            try:
                if cancel_path.stat().st_mtime_ns >= started:
                    finish = "cancelled"
                    break
            except FileNotFoundError:
                pass
            if automatic and defer_playback(addon):
                finish = "interrupted" if write_attempted else "deferred"
                break
            if not allowed(addon, selection, automatic):
                finish = "cancelled"
                break
            if progress is not None:
                message = lang(32070).format(index, len(items), len(items) - index)
                if background:
                    progress.update(int(index * 100 / len(items)), title, message)
                else:
                    progress.update(int(index * 100 / len(items)), message)
            try:
                current = remote.get_current(item)
            except remote.RPCError:
                journal.mark(key, "skipped", error="read_failed")
                counts["skipped"] += 1
                continue
            if not still_same(item, current, cutoff):
                journal.mark(key, "skipped", error="changed")
                counts["skipped"] += 1
                continue
            # Do not call a write if the journal cannot save the pending state.
            journal.mark(key, "pending")
            if (monitor.abortRequested() or not allowed(addon, selection, automatic)
                    or (automatic and defer_playback(addon))):
                journal.mark(key, "skipped", error="safety_changed")
                counts["skipped"] += 1
                if automatic and defer_playback(addon):
                    finish = "interrupted" if write_attempted else "deferred"
                else:
                    finish = "cancelled"
                break
            try:
                write_attempted = True
                remote.reset(item)
                observed = remote.get_current(item)
                if observed.get("playcount") != 0 or observed.get("lastplayed") not in ("", None):
                    journal.mark(key, "uncertain", observed=observed, error="verify_failed")
                    counts["uncertain"] += 1
                else:
                    journal.mark(key, "success", observed=observed)
                    counts["success"] += 1
            except remote.RPCError:
                journal.mark(key, "uncertain", error="write_unverified")
                counts["uncertain"] += 1
        else:
            finish = "completed"
    finally:
        if finish == "completed" and counts["uncertain"]:
            finish = "partial"
        if progress is not None:
            progress.close()
        # If finishing itself fails, next invocation reconciles under the lease.
        journal.finish(run_id, finish)
        try:
            journal.cleanup(days=addon.getSettingInt("history_days"),
                            max_bytes=addon.getSettingInt("history_mb") * 1024 * 1024)
        except (OSError, sqlite3.Error):
            xbmc.log("Reset Watchedstate: automatic history cleanup could not run", xbmc.LOGWARNING)
    if dialog is not None and (not addon.getSettingBool("preventdialog") or
                               finish != "completed" or counts["skipped"] or counts["uncertain"]):
        dialog.ok(title, lang(32073).format(finish, counts["success"], counts["skipped"], counts["uncertain"]))
    return finish


def approve_automatic(addon, dialog, *, expected_selection=None):
    lang = addon.getLocalizedString
    title = addon.getAddonInfo("name")
    selection = policy(addon)
    if expected_selection is not None and selection != expected_selection:
        dialog.ok(title, lang(32136))
        return
    if (not addon.getSettingBool("auto_enabled") or not addon.getSettingBool("active")
            or addon.getSettingBool("dryrun") or selection[0] not in SCOPES or not 0 <= selection[1] <= 36500):
        dialog.ok(title, lang(32074))
        return
    if dialog.yesno(title, lang(32075).format(lang(32507 + selection[0]), selection[1])):
        if (selection == policy(addon) and addon.getSettingBool("active")
                and addon.getSettingBool("auto_enabled") and not addon.getSettingBool("dryrun")):
            value = fingerprint(selection)
            addon.setSettingString("auto_write_policy", value)
            if addon.getSettingString("auto_write_policy") == value:
                dialog.ok(title, lang(32134).format(lang(32507 + selection[0]), selection[1]))
            else:
                dialog.ok(title, lang(32135))
        else:
            dialog.ok(title, lang(32136))


def show_history(journal, dialog, lang, last_only=False):
    runs = journal.list_runs(limit=1 if last_only else 100)
    if not runs:
        dialog.ok(lang(32076), lang(32077))
        return
    labels = [lang(32078).format(row["started_at"], row["trigger"], row["status"],
                                  lang(32079) if row["dry_run"] else lang(32080)) for row in runs]
    index = 0 if last_only else dialog.select(lang(32076), labels)
    if index < 0:
        return
    row = runs[index]
    items = journal.list_items(row["run_id"])
    counts = {status: sum(i["status"] == status for i in items)
              for status in ("success", "skipped", "failed", "uncertain", "candidate", "pending")}
    scope = tuple(row["scope"])
    scope_label = next((lang(32507 + number) for number, kinds in SCOPES.items()
                        if kinds == scope), "/".join(scope))
    summary = lang(32081).format(scope_label, row["days"], len(items),
                                counts["success"], counts["skipped"], counts["failed"], counts["uncertain"])
    lines = [lang(32082).format(i.get("label", i["id"]), i["status"],
                               i.get("playcount", ""), i.get("lastplayed") or "—") +
             (("\n" + lang(32092).format(i["observed"].get("playcount", "—"),
                                               i["observed"].get("lastplayed") or "—"))
              if i.get("observed") else "") for i in items]
    dialog.textviewer(labels[index], summary + "\n\n" + lang(32139) + "\n\n" + "\n".join(lines))


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    command = args[0] if args else "run"
    if command in ("run", "background"):
        return run(background=command == "background")
    addon = xbmcaddon.Addon(ADDON)
    dialog = xbmcgui.Dialog()
    lang = addon.getLocalizedString
    if command == "menu":
        actions = ("run", "background", "last", "history", "authorize", "cancel", "cleanup", "settings", "automatic_status")
        labels = [lang(n) for n in range(32083, 32091)] + [lang(32101)]
        index = dialog.select(addon.getAddonInfo("name"), labels)
        if index >= 0:
            return main([actions[index]])
        return None
    if command == "settings":
        addon.openSettings()
    elif command == "automatic_status":
        status = automatic_status(addon)
        selection = policy(addon)
        message = describe_status(
            xbmcvfs.translatePath(addon.getAddonInfo("profile")),
            addon, AUTOMATIC_STATUS[status])
        if status == "needs_approval":
            # Keep the prompt short for TV skins. Details retains the complete
            # status text. Merely opening either dialog cannot grant permission.
            short = lang(32142).format(lang(32507 + selection[0]), selection[1])
            while True:
                choice = dialog.yesnocustom(lang(32101), short, lang(32143),
                                            nolabel=lang(32137), yeslabel=lang(32138))
                if choice == 2:
                    dialog.textviewer(lang(32101), message)
                    continue
                if choice == 1:
                    approve_automatic(addon, dialog, expected_selection=selection)
                break
        else:
            dialog.textviewer(lang(32101), message)
    elif command == "authorize":
        approve_automatic(addon, dialog)
    else:
        try:
            base = profile(addon)
            if command == "cancel":
                (base / "cancel-request").touch()
            elif command in ("history", "last"):
                show_history(Journal(base / "maintenance-history.sqlite3"), dialog, lang, command == "last")
            elif command == "cleanup" and dialog.yesno(lang(32076), lang(32091)):
                with lease(base) as acquired:
                    if acquired:
                        Journal(base / "maintenance-history.sqlite3").cleanup(days=0, max_bytes=1)
                    else:
                        dialog.ok(lang(32076), lang(32071))
        except (OSError, sqlite3.Error):
            dialog.ok(lang(32076), lang(32072))
    return None
