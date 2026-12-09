"""Kodi service entry point for opt-in scheduled maintenance."""

import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from lib.maintenance_app import automatic_ready, revoke_changed_policy, run
from lib.maintenance_scheduler import AttemptState, read_schedule, run_loop
from lib.maintenance_status import Observer


class SettingsMonitor(xbmc.Monitor):
    def onSettingsChanged(self):
        revoke_changed_policy(xbmcaddon.Addon("script.reset_watchedstate"))


def main():
    addon_id = "script.reset_watchedstate"
    addon = xbmcaddon.Addon(addon_id)
    profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    if not profile:
        xbmc.log("[reset_watchedstate] No addon profile; scheduler disabled", xbmc.LOGWARNING)
        return
    observer = Observer(profile)
    try:
        run_loop(
            monitor=SettingsMonitor(),
            settings=lambda: read_schedule(xbmcaddon.Addon(addon_id)),
            playing=lambda: xbmc.Player().isPlaying(),
            attempt=run,
            ready=lambda: automatic_ready(xbmcaddon.Addon(addon_id)),
            state=AttemptState(os.path.join(profile, "maintenance-schedule.json")),
            notify=lambda: xbmcgui.Dialog().notification(
                addon.getAddonInfo("name"), addon.getLocalizedString(32050)
            ),
            observe=observer.write,
            log=lambda message: xbmc.log("[reset_watchedstate] " + message, xbmc.LOGWARNING),
        )
    finally:
        observer.clear()



if __name__ == "__main__":
    main()
