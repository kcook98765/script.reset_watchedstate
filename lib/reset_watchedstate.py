"""Reset watched movies or TV episodes through Kodi's local JSON-RPC API."""
from datetime import datetime, timedelta
import json

import xbmc
import xbmcaddon
import xbmcgui


# Settings values: 0 = movies, 1 = episodes, 2 = both.
SCOPES = {0: ("movie",), 1: ("episode",), 2: ("movie", "episode")}
MEDIA = {
    "movie": ("Movies", "movies", "Movie", "movieid", ()),
    "episode": ("Episodes", "episodes", "Episode", "episodeid",
                ("showtitle", "season", "episode", "title")),
}


class KodiRPCError(Exception):
    pass


def rpc(method, params):
    request = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    try:
        response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    except (TypeError, ValueError, RuntimeError) as error:
        raise KodiRPCError(method) from error
    if not isinstance(response, dict) or "error" in response or "result" not in response:
        raise KodiRPCError(method)
    return response["result"]


def get_library(kind):
    suffix, key, _, _, extra = MEDIA[kind]
    method = "VideoLibrary.Get" + suffix
    result = rpc(method, {
        "properties": ["lastplayed", "playcount", *extra],
        "sort": {"order": "ascending", "method": "label", "ignorearticle": True},
    })
    if not isinstance(result, dict) or not isinstance(result.get(key, []), list):
        raise KodiRPCError(method)
    entries = result.get(key, [])
    # Kodi can omit the media key for an empty library. In contrast, an
    # incomplete nonempty response is not a trustworthy preview.
    limits = result.get("limits", {})
    if not isinstance(limits, dict) or limits.get("total", len(entries)) != len(entries):
        raise KodiRPCError(method)
    return entries


def eligible_items(kind, entries, cutoff):
    eligible = []
    seen = set()
    id_key = MEDIA[kind][3]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        count, entry_id = entry.get("playcount"), entry.get(id_key)
        last_played = entry.get("lastplayed")
        if (type(count) is not int or count < 1 or type(entry_id) is not int
                or entry_id < 1 or entry_id in seen or not last_played):
            continue
        try:
            parsed = datetime.fromisoformat(last_played)
        except (TypeError, ValueError):
            continue
        if parsed.tzinfo is not None or parsed >= cutoff:
            continue
        label = str(entry.get("label") or entry_id)
        if kind == "episode":
            season, episode = entry.get("season"), entry.get("episode")
            parts = [entry.get("showtitle")]
            if type(season) is int and type(episode) is int and season >= 0 and episode >= 0:
                parts.append(f"S{season:02d}E{episode:02d}")
            label = str(entry.get("title") or label)
            label = " · ".join([*(str(part) for part in parts if part), label])
        seen.add(entry_id)
        # Kodi assigns movie and episode IDs independently.
        eligible.append((kind, entry_id, label, last_played))
    return eligible


def collect(scope, cutoff):
    return [item for kind in scope for item in eligible_items(kind, get_library(kind), cutoff)]


def describe(items):
    return "\n".join(f"{label} ({last_played})" for _, _, label, last_played in items)


def main():
    addon = xbmcaddon.Addon("script.reset_watchedstate")
    title = addon.getAddonInfo("name")
    language = addon.getLocalizedString
    dialog = xbmcgui.Dialog()

    # Use the settings API, not a parsed Kodi version string.
    settings = addon.getSettings() if hasattr(addon, "getSettings") else None
    get_bool = settings.getBool if settings is not None else addon.getSettingBool
    get_int = settings.getInt if settings is not None else addon.getSettingInt
    if not get_bool("active"):
        dialog.ok(title, language(32001))
        return
    dry_run = get_bool("dryrun")
    hide_info = get_bool("preventdialog")
    days = get_int("numberofdays")
    if not 0 <= days <= 36500:
        dialog.ok(title, language(32015))
        return
    scope = SCOPES.get(get_int("mediascope"))
    if scope is None:
        dialog.ok(title, language(32017))
        return

    cutoff = datetime.now() - timedelta(days=days)
    try:
        items = collect(scope, cutoff)
    except KodiRPCError:
        xbmc.log("Reset Watchedstate: could not read the selected video library", xbmc.LOGERROR)
        dialog.ok(title, language(32012))
        return
    if not items:
        if not hide_info:
            dialog.ok(title, language(32003))
        return

    if dry_run:
        dialog.textviewer(language(32002).format(len(items)), describe(items))
        return

    # Episode resets always show the exact list before the write confirmation.
    if any(kind == "episode" for kind, *_ in items):
        dialog.textviewer(language(32016).format(len(items)), describe(items))
    # Informational dialogs can be hidden, but never the write confirmation.
    if not dialog.yesno(title, language(32006).format(len(items), days)):
        return
    try:
        # The library can change while the confirmation is onscreen. Do not
        # reset an item that was replayed, removed, or relabeled in the interim.
        current = set(collect(scope, cutoff))
    except KodiRPCError:
        xbmc.log("Reset Watchedstate: could not recheck the selected video library", xbmc.LOGERROR)
        dialog.ok(title, language(32012))
        return

    updated = failed = changed = 0
    for item in items:
        if item not in current:
            changed += 1
            continue
        kind, entry_id, _, _ = item
        _, _, suffix, id_key, _ = MEDIA[kind]
        method = "VideoLibrary.Set" + suffix + "Details"
        try:
            result = rpc(method, {id_key: entry_id, "playcount": 0, "lastplayed": ""})
            if result != "OK":
                raise KodiRPCError(method)
        except KodiRPCError:
            failed += 1
            xbmc.log(f"Reset Watchedstate: reset failed for {kind} ID {entry_id}", xbmc.LOGERROR)
        else:
            updated += 1

    if not hide_info or failed or changed:
        dialog.ok(title, language(32004).format(updated, failed, changed))
