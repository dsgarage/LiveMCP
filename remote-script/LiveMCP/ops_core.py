# 共通部品と基本 op(ping / state / dir / get / set / call / undo / dialog / view)。

from __future__ import absolute_import

import math
import re

import Live

VERSION = "0.1.0"


class OpError(Exception):
    """利用者に見せてよい失敗(スタックトレース不要)。"""


# ---- JSON 変換 ----

def to_json(v, _depth=0):
    if _depth > 6:
        return repr(v)
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else repr(v)
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    if isinstance(v, dict):
        return dict((str(k), to_json(x, _depth + 1)) for k, x in v.items())
    if isinstance(v, (list, tuple, set, frozenset)):
        return [to_json(x, _depth + 1) for x in v]
    # Live のベクタ(Live.Base.Vector など)は list にする。他の Live オブジェクトは repr
    if "Vector" in type(v).__name__:
        try:
            return [to_json(x, _depth + 1) for x in v]
        except Exception:
            pass
    return repr(v)


# ---- path 解決(eval 禁止。getattr と [] だけ) ----

_SEG = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)((?:\[\d+\])*)$")
_IDX = re.compile(r"\[(\d+)\]")


def get_app():
    return Live.Application.get_application()


def resolve_path(cs, path):
    if not isinstance(path, str) or not path.strip():
        raise OpError("path が空です")
    segs = path.strip().split(".")
    root = segs[0]
    if root == "song":
        obj = cs.song()
    elif root in ("app", "application"):
        obj = get_app()
    else:
        raise OpError("path は song または app で始めてください: %r" % path)
    for seg in segs[1:]:
        m = _SEG.match(seg)
        if not m:
            raise OpError("path のトークンが不正です: %r (in %r)" % (seg, path))
        name, idxs = m.group(1), m.group(2)
        try:
            obj = getattr(obj, name)
        except AttributeError:
            raise OpError("%r に属性 %r がありません (in %r)" % (type(obj).__name__, name, path))
        for im in _IDX.finditer(idxs):
            i = int(im.group(1))
            try:
                n = len(obj)
            except TypeError:
                raise OpError("%r は添字を使えません (in %r)" % (name, path))
            if i >= n:
                raise OpError("添字が範囲外です: %s[%d] (長さ %d)" % (name, i, n))
            obj = obj[i]
    return obj


def check_index(seq, i, label):
    if not isinstance(i, int) or isinstance(i, bool):
        raise OpError("%s の index は整数にしてください: %r" % (label, i))
    if i < 0 or i >= len(seq):
        raise OpError("%s の index が範囲外です: %d (0..%d)" % (label, i, len(seq) - 1))
    return seq[i]


def get_track(song, index, ttype="track"):
    """ttype: track(通常) / return / master"""
    if ttype == "master":
        return song.master_track
    if ttype == "return":
        return check_index(song.return_tracks, index, "return_tracks")
    if ttype in ("track", None):
        return check_index(song.tracks, index, "tracks")
    raise OpError("type は track / return / master のどれかです: %r" % (ttype,))


def require_args(args, *names):
    for n in names:
        if n not in args:
            raise OpError("引数 %s が要ります" % n)


# ---- 基本 op ----

def op_ping(cs, args):
    song = cs.song()
    app = get_app()
    return {
        "version": VERSION,
        "live_version": "%d.%d.%d" % (app.get_major_version(), app.get_minor_version(),
                                       app.get_bugfix_version()),
        "file_path": song.file_path,
        "track_count": len(song.tracks),
        "can_undo": song.can_undo,
    }


def op_state(cs, args):
    song = cs.song()
    sel = None
    try:
        sel = song.view.selected_track.name
    except Exception:
        pass
    return {
        "track_count": len(song.tracks),
        "return_count": len(song.return_tracks),
        "scene_count": len(song.scenes),
        "can_undo": song.can_undo,
        "can_redo": song.can_redo,
        "file_path": song.file_path,
        "tempo": song.tempo,
        "is_playing": song.is_playing,
        "selected_track": sel,
    }


def op_dir(cs, args):
    require_args(args, "path")
    obj = resolve_path(cs, args["path"])
    include_private = bool(args.get("include_private", False))
    return {"members": sorted(m for m in dir(obj) if include_private or not m.startswith("_"))}


def op_get(cs, args):
    require_args(args, "path", "prop")
    obj = resolve_path(cs, args["path"])
    prop = args["prop"]
    if not isinstance(prop, str) or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", prop):
        raise OpError("prop が不正です: %r" % (prop,))
    try:
        v = getattr(obj, prop)
    except AttributeError:
        raise OpError("%r に属性 %r がありません" % (type(obj).__name__, prop))
    if callable(v) and not hasattr(v, "__len__"):
        raise OpError("%s はメソッドです。call を使ってください" % prop)
    return v


def op_set(cs, args):
    require_args(args, "path", "prop", "value")
    obj = resolve_path(cs, args["path"])
    prop = args["prop"]
    if not isinstance(prop, str) or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", prop):
        raise OpError("prop が不正です: %r" % (prop,))
    if not hasattr(obj, prop):
        raise OpError("%r に属性 %r がありません" % (type(obj).__name__, prop))
    setattr(obj, prop, args["value"])
    return {"prop": prop, "value": getattr(obj, prop)}


def op_call(cs, args):
    require_args(args, "path", "method")
    obj = resolve_path(cs, args["path"])
    method = args["method"]
    if not isinstance(method, str) or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", method):
        raise OpError("method が不正です: %r" % (method,))
    fn = getattr(obj, method, None)
    if fn is None or not callable(fn):
        raise OpError("%r にメソッド %r がありません" % (type(obj).__name__, method))
    call_args = args.get("args") or []
    if not isinstance(call_args, list):
        raise OpError("args は配列にしてください")
    return fn(*call_args)


def op_message(cs, args):
    text = str(args.get("text", ""))
    cs.show_message(text)
    return {"shown": text}


def op_undo(cs, args):
    song = cs.song()
    song.undo()
    return {"can_undo": song.can_undo, "can_redo": song.can_redo, "track_count": len(song.tracks)}


def op_redo(cs, args):
    song = cs.song()
    song.redo()
    return {"can_undo": song.can_undo, "can_redo": song.can_redo, "track_count": len(song.tracks)}


def _safe(fn):
    try:
        return fn()
    except Exception as e:
        return "<error: %s: %s>" % (type(e).__name__, e)


def op_dialog_read(cs, args):
    app = get_app()
    count = _safe(lambda: app.open_dialog_count)
    message = _safe(lambda: app.current_dialog_message)
    if count == 0:
        message = ""
    return {
        "open_dialog_count": count,
        "message": message,
        "button_count": _safe(lambda: app.current_dialog_button_count),
    }


def op_dialog_press(cs, args):
    require_args(args, "index")
    app = get_app()
    app.press_current_dialog_button(args["index"])
    return {"pressed": args["index"], "open_dialog_count": _safe(lambda: app.open_dialog_count)}


def op_view_focus(cs, args):
    require_args(args, "name")
    get_app().view.focus_view(args["name"])
    return {"focused": args["name"]}


def op_view_is_visible(cs, args):
    require_args(args, "name")
    return {"name": args["name"], "visible": get_app().view.is_view_visible(args["name"])}


OPS = {
    "ping": op_ping,
    "state": op_state,
    "dir": op_dir,
    "get": op_get,
    "set": op_set,
    "call": op_call,
    "message": op_message,
    "undo": op_undo,
    "redo": op_redo,
    "dialog.read": op_dialog_read,
    "dialog.press": op_dialog_press,
    "view.focus": op_view_focus,
    "view.is_visible": op_view_is_visible,
}
