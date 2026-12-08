"""Read and reset play state through Kodi's local JSON-RPC interface."""

from datetime import datetime, timedelta
import json


SCOPES = {
    0: ("movie",), 1: ("episode",), 2: ("movie", "episode"),
    "movie": ("movie",), "episode": ("episode",), "both": ("movie", "episode"),
}
MEDIA = {
    "movie": ("Movie", "movies", "movieid", "moviedetails", ()),
    "episode": ("Episode", "episodes", "episodeid", "episodedetails",
                ("showtitle", "season", "episode")),
}
PROPERTIES = ("lastplayed", "playcount", "file", "title", "uniqueid")


class RPCError(Exception):
    """Kodi did not provide a complete, usable result or acknowledge a write."""


def rpc(method, params):
    import xbmc

    request = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
    try:
        response = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    except (TypeError, ValueError, RuntimeError) as error:
        raise RPCError(method) from error
    if (not isinstance(response, dict) or response.get("jsonrpc") != "2.0"
            or type(response.get("id")) is not int or response["id"] != 1
            or "error" in response or "result" not in response):
        raise RPCError(method)
    return response["result"]


def _parse_lastplayed(value, method):
    if not isinstance(value, str):
        raise RPCError(method)
    if not value:
        return None
    try:
        if len(value) < 19 or value[10] not in (" ", "T"):
            raise ValueError
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise RPCError(method) from None
    if parsed.tzinfo is not None:
        raise RPCError(method)
    return parsed


def _normalize(kind, raw, method):
    _, _, id_key, _, extra = MEDIA[kind]
    if not isinstance(raw, dict):
        raise RPCError(method)
    item_id, count = raw.get(id_key), raw.get("playcount")
    if type(item_id) is not int or item_id < 1 or type(count) is not int or count < 0:
        raise RPCError(method)
    lastplayed = raw.get("lastplayed")
    _parse_lastplayed(lastplayed, method)
    title, path, label = raw.get("title"), raw.get("file"), raw.get("label", "")
    uniqueid = raw.get("uniqueid", {})
    if (not all(isinstance(value, str) for value in (title, path, label))
            or not isinstance(uniqueid, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in uniqueid.items())):
        raise RPCError(method)
    item = dict(kind=kind, id=item_id, label=label or title or str(item_id),
                lastplayed=lastplayed, playcount=count, file=path, title=title,
                uniqueid=dict(uniqueid))
    if extra:
        show, season, episode = (raw.get(key) for key in extra)
        if not isinstance(show, str) or type(season) is not int or type(episode) is not int:
            raise RPCError(method)
        parts = [show] if show else []
        if season >= 0 and episode >= 0:
            parts.append(f"S{season:02d}E{episode:02d}")
        item.update(showtitle=show, season=season, episode=episode,
                    label=" · ".join([*parts, title or item["label"]]))
    return item


def _read_library(kind, cutoff, upper_bound):
    suffix, key, _, _, extra = MEDIA[kind]
    method = "VideoLibrary.Get" + suffix + "s"
    result = rpc(method, {
        "properties": [*PROPERTIES, *extra],
        "sort": {"order": "ascending", "method": "label", "ignorearticle": True},
        "filter": {"and": [
            {"field": "playcount", "operator": "greaterthan", "value": "0"},
            {"field": "lastplayed", "operator": "before", "value": upper_bound},
        ]},
    })
    if not isinstance(result, dict):
        raise RPCError(method)
    entries, limits = result.get(key, []), result.get("limits")
    if not isinstance(entries, list) or not isinstance(limits, dict):
        raise RPCError(method)
    actual = tuple(limits.get(k) for k in ("start", "end", "total"))
    if (not all(type(n) is int for n in actual)
            or actual != (0, len(entries), len(entries))):
        raise RPCError(method)
    seen = {}
    for raw in entries:
        item = _normalize(kind, raw, method)
        item_id = item["id"]
        if item_id in seen and seen[item_id] != item:
            raise RPCError(method)
        seen[item_id] = item
    for item in seen.values():
        parsed = _parse_lastplayed(item["lastplayed"], method)
        if item["playcount"] > 0 and parsed is not None and parsed < cutoff:
            yield item


def collect(scope, cutoff):
    """Return the complete, deduplicated snapshot or raise without returning any items."""
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is not None:
        raise RPCError("Expected a naive Kodi local cutoff")
    if type(scope) in (int, str):
        scope = SCOPES.get(scope, ())
    if (not isinstance(scope, (list, tuple)) or not scope
            or not all(isinstance(kind, str) and kind in MEDIA for kind in scope)):
        raise RPCError("Unknown media scope")
    try:
        ceiling = cutoff.replace(microsecond=0)
        if cutoff.microsecond:
            ceiling += timedelta(seconds=1)
    except OverflowError:
        raise RPCError("Invalid cutoff") from None
    upper_bound = ceiling.isoformat(sep=" ", timespec="seconds")
    return [item for kind in dict.fromkeys(scope)
            for item in _read_library(kind, cutoff, upper_bound)]


def _target(item):
    if not isinstance(item, dict):
        raise RPCError("Invalid media target")
    kind, item_id = item.get("kind"), item.get("id")
    if (not isinstance(kind, str) or kind not in MEDIA
            or type(item_id) is not int or item_id < 1):
        raise RPCError("Invalid media target")
    return kind, item_id


def get_current(item):
    """Read one item by ID; an unknown, removed or incomplete target is an error."""
    kind, item_id = _target(item)
    suffix, _, id_key, key, extra = MEDIA[kind]
    method = "VideoLibrary.Get" + suffix + "Details"
    result = rpc(method, {id_key: item_id, "properties": [*PROPERTIES, *extra]})
    if not isinstance(result, dict):
        raise RPCError(method)
    current = _normalize(kind, result.get(key), method)
    if current["id"] != item_id:
        raise RPCError(method)
    return current


def reset(item):
    """Send exactly one write, leaving all other fields (including resume) untouched."""
    kind, item_id = _target(item)
    suffix, _, id_key, _, _ = MEDIA[kind]
    method = "VideoLibrary.Set" + suffix + "Details"
    result = rpc(method, {id_key: item_id, "playcount": 0, "lastplayed": ""})
    if result != "OK":
        raise RPCError(method)
