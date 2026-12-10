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

### Quick setup: preview first, then authorize

1. Open **Configure → Options**. Enable **Activate** and leave **Dry run**
   on. For example, choose **TV episodes only** and set **Watched age cutoff
   (days)** to **21**.
2. Under **Automatic maintenance**, enable automatic maintenance. If you
   want a run when Kodi starts, enable **Run at Kodi startup**. Start with a
   **30-second** delay and a **24-hour** repeat interval. Keep **Defer while
   media is playing** on. Select **OK** to save the settings.
3. Open **Configure → Maintenance history → Open maintenance menu**. In
   **Browse maintenance history**, look for a **Dry run** with a **startup**
   or **scheduled** trigger. **Run now** can preview the filter sooner but is
   a manual run and does not test the schedule.
4. If the preview matches what you want, turn **Dry run** off and select
   **OK**. Open **Automatic maintenance status** from the maintenance menu
   and choose **Authorize…**. Review the saved media type and cutoff, then
   select **Yes**. Cancel if either value is wrong. Opening status or
   choosing **Details** does not grant approval.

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

### If a run doesn’t appear

- **Not authorized:** A manual confirmation does not grant automatic
  permission. Approve the saved filter once, not every run. Changing the
  media type or age cutoff requires fresh approval. No restart is needed.
- **Not due:** Automatic dry runs and real runs share the repeat interval.
  If a preview finished at 7:00 PM and the interval is one hour, the normal
  repeat is due at 8:00 PM or later. Approving at 7:05 PM does not restart
  that clock or force a run. **Details** shows the next eligible time.
- **Due but waiting:** Kodi must remain open. The service checks roughly
  every 15 seconds, and playback can delay a run when deferral is on.
  Wait for playback to stop and check status again. Notifications are
  optional; **Browse maintenance history** shows whether a run completed.
- **Testing startup:** To test the startup trigger specifically, wait at
  least five minutes after the last recorded automatic attempt, fully quit
  and reopen Kodi, then allow for the startup delay and a service check
  with playback stopped. You don’t need to restart just to apply settings.

Avoid installing **0.0.8**, which had a misleading label for the status action.
Use **Authorize automatic resets** in the maintenance menu if you prefer the
separate command to the status shortcut.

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
