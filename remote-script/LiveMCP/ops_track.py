# トラック系 op。index は通常トラック(song.tracks)の添字。
# return / master を指すときは args["type"] に "return" / "master" を渡す。

from __future__ import absolute_import

from .ops_core import OpError, get_app, get_track, require_args, check_index


def _attr(obj, name, default=None):
    # Live は return/master の arm などで AttributeError ではなく RuntimeError を投げる
    try:
        return getattr(obj, name, default)
    except RuntimeError:
        return default


def _track_type(song, track, kind):
    if kind in ("return", "master"):
        return kind
    if _attr(track, "is_foldable", False):
        return "group"
    return "midi" if _attr(track, "has_midi_input", False) else "audio"


def _group_index(song, track):
    if not _attr(track, "is_grouped", False):
        return None
    g = _attr(track, "group_track", None)
    if g is None:
        return None
    for i, t in enumerate(song.tracks):
        if t == g:
            return i
    return None


def _describe(song, track, index, kind):
    return {
        "index": index,
        "name": track.name,
        "color_index": _attr(track, "color_index", None),
        "type": _track_type(song, track, kind),
        "is_grouped": bool(_attr(track, "is_grouped", False)),
        "group_index": _group_index(song, track) if kind == "track" else None,
        "mute": _attr(track, "mute", None),
        "solo": _attr(track, "solo", None),
        "arm": _attr(track, "arm", None),
        "devices": [d.name for d in track.devices],
    }


def op_tracks_list(cs, args):
    song = cs.song()
    out = [_describe(song, t, i, "track") for i, t in enumerate(song.tracks)]
    out += [_describe(song, t, i, "return") for i, t in enumerate(song.return_tracks)]
    out.append(_describe(song, song.master_track, 0, "master"))
    return {"tracks": out}


def op_track_create(cs, args):
    song = cs.song()
    ttype = args.get("type", "midi")
    index = args.get("index", -1)
    if ttype in ("midi", "audio"):
        if ttype == "midi":
            song.create_midi_track(index)
        else:
            song.create_audio_track(index)
        new_index = index if index >= 0 else len(song.tracks) - 1
        new = song.tracks[new_index]
        kind = "track"
    elif ttype == "return":
        song.create_return_track()
        new_index = len(song.return_tracks) - 1
        new = song.return_tracks[new_index]
        kind = "return"
    else:
        raise OpError("type は midi / audio / return のどれかです: %r" % (ttype,))
    if args.get("name") is not None:
        new.name = args["name"]
    if args.get("color_index") is not None:
        new.color_index = args["color_index"]
    return _describe(song, new, new_index, kind)


def op_track_delete(cs, args):
    require_args(args, "index")
    song = cs.song()
    track = check_index(song.tracks, args["index"], "tracks")
    name = track.name
    song.delete_track(args["index"])
    return {"deleted": args["index"], "name": name, "track_count": len(song.tracks)}


_SIMPLE = ("name", "color_index", "mute", "solo", "arm")


def op_track_set(cs, args):
    require_args(args, "index")
    song = cs.song()
    kind = args.get("type", "track")
    track = get_track(song, args["index"], kind)
    changed = []
    for key in _SIMPLE:
        if key in args:
            if not hasattr(track, key):
                raise OpError("このトラックに %s はありません" % key)
            setattr(track, key, args[key])
            changed.append(key)
    mixer = None
    if any(k in args for k in ("volume", "pan", "sends")):
        mixer = track.mixer_device
    if "volume" in args:
        mixer.volume.value = args["volume"]
        changed.append("volume")
    if "pan" in args:
        mixer.panning.value = args["pan"]
        changed.append("pan")
    if "sends" in args:
        sends = args["sends"]
        if not isinstance(sends, list):
            raise OpError("sends は配列にしてください")
        if len(sends) > len(mixer.sends):
            raise OpError("sends が多すぎます (%d > %d)" % (len(sends), len(mixer.sends)))
        for i, v in enumerate(sends):
            if v is not None:
                mixer.sends[i].value = v
        changed.append("sends")
    return {"index": args["index"], "type": kind, "changed": changed}


def op_track_select(cs, args):
    require_args(args, "index")
    song = cs.song()
    track = get_track(song, args["index"], args.get("type", "track"))
    song.view.selected_track = track
    get_app().view.focus_view("Session")
    return {"selected": track.name}


def op_selection_read(cs, args):
    song = cs.song()
    items = []
    groups = (("track", list(song.tracks)), ("return", list(song.return_tracks)),
              ("master", [song.master_track]))
    for kind, tracks in groups:
        for i, t in enumerate(tracks):
            items.append({"index": i, "type": kind, "name": t.name,
                          "selected": bool(getattr(t, "is_part_of_selection", False))})
    return {"tracks": items,
            "selected": [it for it in items if it["selected"]]}


OPS = {
    "tracks.list": op_tracks_list,
    "track.create": op_track_create,
    "track.delete": op_track_delete,
    "track.set": op_track_set,
    "track.select": op_track_select,
    "selection.read": op_selection_read,
}
