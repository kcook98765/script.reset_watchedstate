"""Reset watched movies through Kodi's local JSON-RPC API."""
from datetime import datetime, timedelta
import json

import xbmc
import xbmcaddon
import xbmcgui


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


def get_movies():
    result = rpc("VideoLibrary.GetMovies", {
        "properties": ["lastplayed", "playcount"],
        "sort": {"order": "ascending", "method": "label", "ignorearticle": True},
    })
    if not isinstance(result, dict) or not isinstance(result.get("movies", []), list):
        raise KodiRPCError("VideoLibrary.GetMovies")
    movies = result.get("movies", [])
    # Kodi omits the movies key for an empty library. Do not mistake an
    # incomplete nonempty result for a trustworthy preview.
    limits = result.get("limits", {})
    if not isinstance(limits, dict) or limits.get("total", len(movies)) != len(movies):
        raise KodiRPCError("VideoLibrary.GetMovies")
    return movies


def eligible_movies(movies, cutoff):
    eligible = []
    seen = set()
    for movie in movies:
        if not isinstance(movie, dict):
            continue
        count, movie_id = movie.get("playcount"), movie.get("movieid")
        last_played = movie.get("lastplayed")
        if (type(count) is not int or count < 1 or type(movie_id) is not int
                or movie_id < 1 or movie_id in seen or not last_played):
            continue
        try:
            parsed = datetime.fromisoformat(last_played)
        except (TypeError, ValueError):
            continue
        if parsed.tzinfo is not None or parsed >= cutoff:
            continue
        seen.add(movie_id)
        eligible.append((movie_id, str(movie.get("label") or movie_id), last_played))
    return eligible


def describe(movies):
    return "\n".join(f"{label} ({last_played})" for _, label, last_played in movies)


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

    cutoff = datetime.now() - timedelta(days=days)
    try:
        movies = eligible_movies(get_movies(), cutoff)
    except KodiRPCError:
        xbmc.log("Reset Watchedstate: could not read the movie library", xbmc.LOGERROR)
        dialog.ok(title, language(32012))
        return
    if not movies:
        if not hide_info:
            dialog.ok(title, language(32003))
        return

    if dry_run:
        dialog.textviewer(language(32002).format(len(movies)), describe(movies))
        return

    # Informational dialogs can be hidden, but never the write confirmation.
    if not dialog.yesno(title, language(32006).format(len(movies), days)):
        return
    try:
        # The library can change while the confirmation is onscreen. Do not
        # reset an item that was replayed, removed, or relabeled in the interim.
        current = set(eligible_movies(get_movies(), cutoff))
    except KodiRPCError:
        xbmc.log("Reset Watchedstate: could not recheck the movie library", xbmc.LOGERROR)
        dialog.ok(title, language(32012))
        return

    updated = failed = changed = 0
    for movie in movies:
        if movie not in current:
            changed += 1
            continue
        movie_id = movie[0]
        try:
            result = rpc("VideoLibrary.SetMovieDetails", {
                "movieid": movie_id, "playcount": 0, "lastplayed": "",
            })
            if result != "OK":
                raise KodiRPCError("VideoLibrary.SetMovieDetails")
        except KodiRPCError:
            failed += 1
            xbmc.log(f"Reset Watchedstate: reset failed for movie ID {movie_id}", xbmc.LOGERROR)
        else:
            updated += 1

    if not hide_info or failed or changed:
        dialog.ok(title, language(32004).format(updated, failed, changed))
