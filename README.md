# Reset Watchedstate

An unofficial Kodi Omega fork of DaVukovic’s Reset Watchedstate. The add-on
clears play count and last-played date for watched movies and TV episodes
through Kodi JSON-RPC. Movies only is the default. It does not alter media,
resume points, already-unwatched entries, or entire TV shows at once.

## Run manually

1. Try a disposable Kodi profile first, or back up the Kodi video library.
2. Enable **Activate** in the add-on settings, select movies, TV episodes, or
   both, and choose the number of days since last play.
3. Leave **Dry run** enabled and open the add-on to review matches. Only a
   positive play count and valid Last Played value strictly before the cutoff
   qualify. Even partial playback may update Kodi’s Last Played value.
4. To reset, turn **Dry run** off, open the add-on, and confirm. The confirmation
   is required even with informational messages hidden. A replay or other
   change while confirmation is open can cause the item to be skipped.

The usual shortcut still runs maintenance. In settings, choose **Maintenance history → Open maintenance menu**. A skin can also open the menu with
`RunScript(script.reset_watchedstate,menu)` or history directly with
`RunScript(script.reset_watchedstate,history)`. The menu supports background
progress and an explicit **Stop the current run** action. A cancellation takes
effect at a safe boundary and does not reverse already completed resets.

## Optional automatic maintenance

Automation is **off by default**, including after an upgrade. For an EasyTV
setup that should recycle older watched episodes, use:

- **TV episodes only**, **21 days**
- **Automatic maintenance** enabled, **Run at Kodi startup** enabled
- Startup delay **30 seconds**, repeat every **24 hours**
- **Defer while media is playing** on, routine notifications off
- **Dry run** on at first; check **Maintenance history** after a run

Dry run blocks all watched-state changes even after previously authorizing
automatic writes. When ready for real automatic resets, turn dry run off,
open the add-on menu, and choose **Authorize automatic resets**. The approval
is for the chosen scope and age only; changing either requires fresh
authorization. Manual write confirmation remains separate. Automatic runs do
not use blocking dialogs.

## History, costs and compatibility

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

## Development

Run `python3 -B -m unittest discover -s tests -v` for offline tests. Do not
qualify actual resets on a personal library. See the [0.0.6 tracker](https://github.com/kcook98765/script.reset_watchedstate/issues/3).

The 0.0.7 icon is [original artwork](artwork/README.md). The Settings
screenshots show the same interface used by 0.0.7.

Original author: DaVukovic (DaVu). This fork is licensed GPL-2.0-only; see
[LICENSE.txt](LICENSE.txt).
