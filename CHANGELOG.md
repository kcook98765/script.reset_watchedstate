# Changelog

## 0.0.8 (unreleased)

- Keep a pending automatic startup run eligible until the add-on can safely start it.
- Make automatic maintenance status and common reasons for waiting visible in the maintenance menu.
- Document setup order, dry-run verification, playback deferral, and how manual background runs differ from unattended runs.

## 0.0.7
- Replace the inherited icon with original artwork. No changes to reset logic, settings, or history.

## 0.0.6
- Filter watched candidates in Kodi and recheck exact age and identity before writes (#4).
- Add progress, cancellation and default-off automatic maintenance with global dry run and scoped approval (#5).
- Keep local before-state history, verified outcomes and bounded cleanup. No undo (#6, #8).
- Qualify with disposable Kodi Omega profiles and keep final publication separate (#7).
