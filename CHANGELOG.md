# Changelog

## Unreleased

- Show the saved media type and day cutoff in automatic status, and distinguish
  a due schedule from a run blocked by authorization or playback.
- When real automatic resets are not authorized, offer **Authorize…** on the
  status screen and show a separate confirmation of the saved filter. Confirm
  when approval was saved without starting a run or changing the schedule.
- Clarify that confirming a manual reset does not grant automatic permission,
  and that resets mark entries unwatched rather than deleting media.
- Label the saved age cutoff separately from the repeat interval and the
  number marked unwatched. Make clear that history is not an undo feature.

## 0.0.10

- Show the next automatic due time, the current reason for waiting, and the last automatic run and mode.
- The status screen is read-only. Approval, the shared interval, and reset behavior are unchanged.

## 0.0.9

- Fix the label for the read-only Automatic maintenance status dialog. Checking status does not authorize any resets.
- Keep the status labels separate from settings labels in English and German. Existing settings, approvals, history and scheduling behavior are unchanged.

## 0.0.8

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
