# Reset Watchedstate

An unofficial Kodi Omega port of DaVukovic’s Reset Watchedstate. This is a
manually run Program add-on for movies and TV episodes. Movies-only is the
default. It does not change files, resume points, items Kodi already reports
as unwatched, or whole TV shows in one operation.

1. Use a disposable library first, or back up your Kodi video library.
2. Open the add-on’s settings, enable **Activate**, enter the number of days
   since last play, and keep **Dry run** enabled. Set **Media to check** to
   **TV episodes only** or **Movies and TV episodes** if you want episodes.
3. Run the add-on. It lists matching watched items and the dates Kodi
   reports. Episodes include the show, season, and episode when available.
   An item must have a positive play count, a valid last-played timestamp,
   and be strictly older than the chosen cutoff.
4. To apply the reset, disable **Dry run**, run the add-on again, and confirm.
   If episodes match, review the list before the confirmation prompt. The
   confirmation is mandatory even with informational messages hidden.
   The reset clears play count and last played through Kodi’s JSON-RPC.
   There is no add-on undo. Kodi’s Last Played is not a record of when you
   last completed a film: even partial playback can update it.

The add-on ID is unchanged. Installing this fork can replace the original
add-on, and an existing profile may retain its settings. Confirm Dry run
is enabled before using the fork against an existing library. Leave
automatic updates off for this add-on if you need to keep a particular build.

## Development

Run `python3 -B -m unittest discover -s tests -v` for offline tests. Test any
actual reset on a disposable Kodi profile, never on a production library.

Original author: DaVukovic (DaVu). Changes in this fork are licensed under
GPL-2.0-only; see [LICENSE.txt](LICENSE.txt).
