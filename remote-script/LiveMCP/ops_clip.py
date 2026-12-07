# クリップ / シーン / トランスポート系 op。
# Clip のノート API(get_notes_extended / add_new_notes / remove_notes_extended)は
# 実機未確認なので hasattr で分岐し、無ければ分かりやすいエラーを返す。

from __future__ import absolute_import

import Live

from .ops_core import OpError, check_index, require_args


def _slot(song, args):
    require_args(args, "track", "slot")
    track = check_index(song.tracks, args["track"], "tracks")
    if not hasattr(track, "clip_slots"):
        raise OpError("このトラックにクリップスロットがありません")
    return check_index(track.clip_slots, args["slot"], "clip_slots")


def _clip(song, args):
    slot = _slot(song, args)
    if not slot.has_clip:
        raise OpError("スロットにクリップがありません")
    return slot.clip


def _need(clip, *names):
    missing = [n for n in names if not hasattr(clip, n)]
    if missing:
        raise OpError("この Live の Clip に %s がありません(Live 11 以前では使えません)"
                      % ", ".join(missing))


def op_clip_create_midi(cs, args):
    song = cs.song()
    slot = _slot(song, args)
    length = float(args.get("length", 4.0))
    if slot.has_clip:
        raise OpError("スロットに既にクリップがあります")
    slot.create_clip(length)
    return {"created": True, "length": slot.clip.length}


def _note_dict(n):
    return {
        "pitch": n.pitch, "start_time": n.start_time, "duration": n.duration,
        "velocity": n.velocity, "mute": bool(getattr(n, "mute", False)),
    }


def op_clip_get_notes(cs, args):
    clip = _clip(cs.song(), args)
    _need(clip, "get_notes_extended")
    span = float(args.get("time_span", clip.length))
    notes = clip.get_notes_extended(int(args.get("from_pitch", 0)), int(args.get("pitch_span", 128)),
                                    float(args.get("from_time", 0.0)), span)
    return {"notes": [_note_dict(n) for n in notes]}


def _make_notes(notes):
    spec = getattr(getattr(Live, "Clip", None), "MidiNoteSpecification", None)
    out = []
    for n in notes:
        d = {"pitch": int(n["pitch"]), "start_time": float(n["start_time"]),
             "duration": float(n["duration"]), "velocity": float(n.get("velocity", 100)),
             "mute": bool(n.get("mute", False))}
        out.append(d)
    return spec, out


def op_clip_set_notes(cs, args):
    clip = _clip(cs.song(), args)
    _need(clip, "add_new_notes")
    notes = args.get("notes")
    if not isinstance(notes, list):
        raise OpError("notes は配列にしてください")
    for i, n in enumerate(notes):
        if not isinstance(n, dict) or not all(k in n for k in ("pitch", "start_time", "duration")):
            raise OpError("notes[%d] には pitch / start_time / duration が要ります" % i)
    if args.get("replace"):
        _need(clip, "remove_notes_extended")
        end = max([clip.length] + [float(n["start_time"]) + float(n["duration"]) for n in notes])
        clip.remove_notes_extended(0, 128, 0.0, end)
    spec, dicts = _make_notes(notes)
    if dicts:
        if spec is not None:
            try:
                clip.add_new_notes(tuple(spec(**d) for d in dicts))
            except TypeError:
                clip.add_new_notes(tuple(dicts))
        else:
            clip.add_new_notes(tuple(dicts))
    return {"added": len(dicts), "replaced": bool(args.get("replace"))}


def op_clip_set(cs, args):
    clip = _clip(cs.song(), args)
    changed = []
    for key in ("name", "color_index", "looping"):
        if key in args:
            setattr(clip, key, args[key])
            changed.append(key)
    if "loop_start" in args and "loop_end" in args:
        # 新しい終端が現在の開始より後ろなら終端 -> 開始の順で(範囲の逆転エラーを避ける)
        if args["loop_end"] > clip.loop_start:
            clip.loop_end = args["loop_end"]
            clip.loop_start = args["loop_start"]
        else:
            clip.loop_start = args["loop_start"]
            clip.loop_end = args["loop_end"]
        changed += ["loop_start", "loop_end"]
    else:
        for key in ("loop_start", "loop_end"):
            if key in args:
                setattr(clip, key, args[key])
                changed.append(key)
    return {"changed": changed}


def op_clip_delete(cs, args):
    slot = _slot(cs.song(), args)
    if not slot.has_clip:
        raise OpError("スロットにクリップがありません")
    slot.delete_clip()
    return {"deleted": True}


def op_clip_fire(cs, args):
    _slot(cs.song(), args).fire()
    return {"fired": True}


def op_clip_stop(cs, args):
    slot = _slot(cs.song(), args)
    if slot.has_clip:
        slot.clip.stop()
    else:
        slot.stop()
    return {"stopped": True}


# ---- scene ----

def op_scene_create(cs, args):
    song = cs.song()
    index = args.get("index", -1)
    song.create_scene(index)
    i = index if index >= 0 else len(song.scenes) - 1
    scene = song.scenes[i]
    if args.get("name") is not None:
        scene.name = args["name"]
    return {"index": i, "name": scene.name}


def op_scene_delete(cs, args):
    require_args(args, "index")
    song = cs.song()
    check_index(song.scenes, args["index"], "scenes")
    song.delete_scene(args["index"])
    return {"deleted": args["index"], "scene_count": len(song.scenes)}


def op_scene_fire(cs, args):
    require_args(args, "index")
    check_index(cs.song().scenes, args["index"], "scenes").fire()
    return {"fired": args["index"]}


def op_scene_set(cs, args):
    require_args(args, "index")
    scene = check_index(cs.song().scenes, args["index"], "scenes")
    changed = []
    for key in ("name", "color_index"):
        if key in args:
            setattr(scene, key, args[key])
            changed.append(key)
    return {"changed": changed}


# ---- transport ----

def _transport_state(song):
    return {"is_playing": song.is_playing, "tempo": song.tempo,
            "metronome": song.metronome, "record_mode": song.record_mode,
            "current_song_time": song.current_song_time}


def op_transport_play(cs, args):
    song = cs.song()
    song.start_playing()
    return _transport_state(song)


def op_transport_stop(cs, args):
    song = cs.song()
    song.stop_playing()
    return _transport_state(song)


def _prop_op(prop, arg):
    def fn(cs, args):
        song = cs.song()
        if arg in args:
            setattr(song, prop, args[arg])
        return _transport_state(song)
    return fn


OPS = {
    "clip.create_midi": op_clip_create_midi,
    "clip.get_notes": op_clip_get_notes,
    "clip.set_notes": op_clip_set_notes,
    "clip.set": op_clip_set,
    "clip.delete": op_clip_delete,
    "clip.fire": op_clip_fire,
    "clip.stop": op_clip_stop,
    "scene.create": op_scene_create,
    "scene.delete": op_scene_delete,
    "scene.fire": op_scene_fire,
    "scene.set": op_scene_set,
    "transport.play": op_transport_play,
    "transport.stop": op_transport_stop,
    "transport.tempo": _prop_op("tempo", "tempo"),
    "transport.metronome": _prop_op("metronome", "enabled"),
    "transport.record": _prop_op("record_mode", "enabled"),
    "transport.current_song_time": _prop_op("current_song_time", "time"),
}
