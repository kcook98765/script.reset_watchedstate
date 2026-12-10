# Reset Watchedstate

An unofficial Kodi Omega fork of DaVukovic’s Reset Watchedstate. The add-on
clears play count and last-played date for watched movies and TV episodes
through Kodi JSON-RPC. Movies only is the default. It does not alter media,
resume points, already-unwatched entries, or entire TV shows at once.

## Run manually

1. Try a disposable Kodi profile first, or back up the Kodi video library.
2. Open **Configure** on Reset Watchedstate’s add-on information screen.
   Enable **Activate**, select movies, TV episodes, or both, and set the age
   cutoff. Select **OK** to save
   and close the settings window. Back or Cancel is not a save.
3. Leave **Dry run** enabled and open the add-on to preview matches. Only
   watched items with a valid Last Played value strictly before the cutoff
   qualify. Even partial playback may update Kodi’s Last Played value.
4. To reset, turn **Dry run** off in settings and select **OK** to save. Open
   the add-on and confirm. Declining the prompt leaves the library unchanged. An item can be skipped if you replay it
   or its watched state changes before the reset.

The usual shortcut runs maintenance. For more options, choose **Maintenance
history → Open maintenance menu** in settings. **Run now** and **Run in
background** are both manual runs and work with automatic maintenance off.
The background option only changes how progress is shown. Both require
confirmation before any reset, even if **Hide informational messages** is on
or automatic writes are authorized. **Stop the current run** stops at a safe
boundary; it does not reverse completed resets. Skins can open the menu with
`RunScript(script.reset_watchedstate,menu)` or history directly with
`RunScript(script.reset_watchedstate,history)`.

## Optional automatic maintenance

**Activate** enables the add-on’s maintenance actions. **Enable automatic
maintenance** separately turns on unattended runs and is off by default.
**Run at Kodi startup** adds a run after the startup delay; **Repeat interval
(hours)** schedules later runs while Kodi is open. Turning off the startup
option does not turn off interval runs.

For an EasyTV setup that should recycle older watched episodes:

1. Turn on **Activate** and **Dry run**, choose **TV episodes only**, and set
   the cutoff to **21 days**.
2. Under **Automatic maintenance**, enable automatic maintenance and **Run at
   Kodi startup**. Start with a **30-second** delay and a **24-hour** repeat
   interval. Keep **Defer while media is playing** on to wait until playback
   ends. Select **OK** to save and close the settings window.
3. The service checks saved settings about every 15 seconds. No restart is
   needed to apply changes. To test startup itself, wait at least five minutes
   after any recent automatic attempt, fully quit and reopen Kodi, then allow
   for the startup delay and one service check. Check **Browse maintenance
   history** in the maintenance menu for a dry run marked **startup** or
   **scheduled**, rather than **manual**. The completion notification is
   optional; turning it off does not disable the run. A dry run changes no
   watched state, so there is nothing to restore.
4. Only when you’re happy with the preview, reopen settings, turn **Dry run**
   off, select **OK** to save, then choose **Authorize automatic resets** in the
   maintenance menu and confirm **Yes**. No restart is needed to apply
   authorization. Approval applies only to the current media scope and age
   cutoff. After changing either,
   authorize again or switch back to dry run. Approved automatic resets do
   not show a confirmation dialog; manual resets still do. If a preview just
   completed, authorizing does not force a second run: it follows your repeat
   schedule or the next eligible startup.

### Three numbers that mean different things

- **Options → Watched age cutoff (days)** is how old the last play must be.
  Finish editing the number, then select **OK** in the main settings window to
  save it. Choose and save the cutoff before opening the maintenance menu.
  The approval confirmation repeats the saved number; cancel it if that number
  is not the one you intended.
- **Automatic maintenance → Repeat interval (hours)** is how often the service
  can run. This does not change which items match.
- **Maintenance history → Applied cutoff** shows the day setting actually used
  for that run. **Marked unwatched** is a count of items, not days.

### What the approval message means

- **Confirming a manual run is not automatic approval.** The regular launch,
  **Run now**, and **Run in background** are all manual. They can reset
  matching items once, but they do not authorize future scheduled work or
  advance the automatic timer.
- If status says automatic changes are not approved, save your settings with
  **OK** (including turning **Dry run** off), then go to **Configure →
  Maintenance history → Open maintenance menu → Authorize automatic resets →
  Yes**. Open status again to verify. This is required once for the saved
  media type and number of days, not once per run or episode. Changing from
  145 to 120 days, for example, requires fresh approval; a restart does not.
- **Older than 145 days** is a stricter filter than **older than 120 days**,
  so it can match fewer watched items. A real run marks matches unwatched.
  It does not delete the videos or their Kodi library entries, and it leaves
  resume points alone.
- Authorization is not a Run Now button. An automatic preview and a real
  automatic run share the repeat interval. If the schedule is already due
  but waiting for approval, a later service check can run once eligible.
  A manual run or a startup delay setting cannot supply approval.

### If a startup run doesn’t appear

In **0.0.7**, a startup check with dry run off and no matching authorization
could be skipped without a history entry or notification, yet still count
against scheduling. A recorded attempt less than five minutes before Kodi
restarts suppresses the next startup run. To retry on 0.0.7, check the
settings above, leave dry run on (or explicitly authorize actual resets),
give the last automatic attempt at least five minutes before restarting,
then wait through the delay with playback stopped. **Run now** can verify
the filter independently, but it doesn’t test automatic scheduling.

Open **Configure → Maintenance history → Open maintenance menu →
Automatic maintenance status**. It reports whether a run is eligible or
waiting for approval, playback, or another prerequisite. In **0.0.10** it
also shows the estimated due time and the last automatic run, including
whether it was a dry run. A due time is not a guarantee: Kodi must remain
open, the service checks roughly every 15 seconds, and active playback can
defer the run. If the service has not reported yet, reopen status after a poll.
Opening status never runs maintenance or grants permission. If approval is
missing, choose **Authorize…** right there to review the saved filter, then
select **Yes** in the separate confirmation. **Close**, **Back**, or **No**
leaves approval unchanged. **Details** shows the schedule and last run. The
**Authorize automatic resets** menu item is
also available.

Dry and real runs share the same repeat interval. For example, a 7:00 PM
dry run with a one-hour interval normally makes the next repeat due at
8:00 PM or later, even if you authorize real resets at 7:05 PM. A startup
delay of one second still waits for the scheduler's next check. If you are
testing that case, keep playback stopped until you have a history result.

Avoid installing **0.0.8**: a label bug makes the read-only status command easy
to confuse with the separate authorization action.

Starting with **0.0.8**, a due startup run can wait for authorization,
playback to end, or another run to finish without using up its chance.
The five-minute restart guard still applies to recorded attempts. To verify
a run actually completed, check **Browse maintenance history**.

If it still doesn’t run, report the add-on and Kodi versions, device and OS,
whether dry run was on or automatic writes were authorized, startup delay
and interval, whether playback was active, and the last history entry or
status message if available. Redact private titles and paths.

## History, costs and compatibility

History retention and storage limit only trim the local record of completed
maintenance. History helps verify what was checked or changed; it is not an undo
feature. Back up the Kodi video database before any large real reset. This add-on
does not delete movies, episodes, their files or their library entries.

Kodi may refresh home widgets as each title's watched state changes. Real writes
are verified one item at a time; for a large cleanup, use a quieter time or let
automatic maintenance wait until playback ends.

The local journal records the original state before the reset and distinguishes
verified results, skipped items, partial or interrupted work, and uncertain
writes. If it cannot record the write intent, it will not write to Kodi.
History is local and may include private titles. It **does not provide undo**.
Resolved runs are retained for 90 days by default, with a soft 50 MB limit.
Use **Clear completed history** to remove resolved runs. Uncertain records
are retained, so the database can exceed the soft cap.

Kodi-side filtering reduces the list transported to the add-on. Exact
eligibility still runs locally, and candidates are rechecked individually
before writing. Real speed depends on hardware, library response and Kodi
database work. A small synthetic Omega test did not show a meaningful
advantage for batching writes; individual writes are retained.

The add-on ID is unchanged. Review existing settings when upgrading.
Kodi Lab is for qualification and not required at runtime. Native testing on
one platform is not proof of compatibility with all Kodi devices.

## Settings in Kodi Omega

These screenshots show an example TV-episode preview setup, not the defaults.
**Dry run** is on in the example, so no watched state is changed. Automatic
maintenance is off by default.

### Options

![Kodi Options tab with dry run enabled, TV episodes selected, and a 21-day cutoff](resources/screenshots/settings-general.png)

### Automatic maintenance

![Kodi Automatic maintenance tab showing startup, repeat interval, and playback deferral settings](resources/screenshots/settings-automation.png)

### Maintenance history

![Kodi Maintenance history tab showing the maintenance menu and history retention limits](resources/screenshots/settings-history.png)

### Automatic maintenance status

This **Details** example shows a scheduled run waiting because Dry run is off and automatic
resets have not been authorized for the selected scope and cutoff. The
status dialog is read-only. Turn on **Dry run** and select **OK** in settings
to preview without granting write permission.

![Kodi 21.3 status screen showing the saved filter, missing approval, next eligible time, and the last automatic run](resources/screenshots/automatic-maintenance-status.png)

## Development

Run `python3 -B -m unittest discover -s tests -v` for offline tests. Do not
qualify actual resets on a personal library. See the [0.0.6 tracker](https://github.com/kcook98765/script.reset_watchedstate/issues/3).

The add-on icon is [original artwork](artwork/README.md).

Original author: DaVukovic (DaVu). This fork is licensed GPL-2.0-only; see
[LICENSE.txt](LICENSE.txt).
