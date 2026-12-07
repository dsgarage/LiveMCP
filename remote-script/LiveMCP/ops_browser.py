# ブラウザ検索・ロード。
# BrowserItem.uri は実機未確認なので hasattr で分岐し、無ければ経路文字列
# ("instruments/Operator" 形式)で照合する。

from __future__ import absolute_import

from . import ops_track
from .ops_core import OpError, get_app

DEFAULT_ROOTS = ("instruments", "audio_effects", "midi_effects", "drums", "sounds",
                 "samples", "plugins", "user_library")
MAX_VISITS = 20000  # 1 フレームで終えるための走査ノード数の上限


def _roots(browser, names):
    out = []
    for n in names:
        if hasattr(browser, n):
            out.append((n, getattr(browser, n)))
    return out


def _walk(node, path, depth, max_depth, state):
    """(item, path) を順に出す。state['visits'] が MAX_VISITS を超えたら打ち切り。"""
    if depth > max_depth:
        return
    children = getattr(node, "children", None)
    if children is None:
        return
    for child in children:
        if state["visits"] >= MAX_VISITS:
            state["cut"] = True
            return
        state["visits"] += 1
        cpath = path + "/" + str(child.name)
        yield child, cpath
        for x in _walk(child, cpath, depth + 1, max_depth, state):
            yield x
        if state.get("cut"):
            return


def _entry(item, path):
    return {
        "name": item.name,
        "uri": getattr(item, "uri", None) if hasattr(item, "uri") else None,
        "path": path,
        "is_loadable": bool(getattr(item, "is_loadable", False)),
    }


def op_browser_search(cs, args):
    query = args.get("query")
    if not isinstance(query, str) or not query:
        raise OpError("query が要ります")
    max_results = int(args.get("max_results", 50))
    max_depth = int(args.get("max_depth", 4))
    browser = get_app().browser
    names = args.get("roots") or DEFAULT_ROOTS
    q = query.lower()
    results = []
    state = {"visits": 0, "cut": False}
    truncated = False
    for rname, root in _roots(browser, names):
        for item, path in _walk(root, rname, 1, max_depth, state):
            if getattr(item, "is_loadable", False) and q in str(item.name).lower():
                results.append(_entry(item, path))
                if len(results) >= max_results:
                    truncated = True
                    break
        if truncated or state["cut"]:
            break
    return {"results": results, "count": len(results),
            "truncated": truncated or state["cut"],
            "has_uri": any(r["uri"] is not None for r in results)}


def _find(browser, key, by_name, roots=None):
    state = {"visits": 0, "cut": False}
    partial = None
    for rname, root in _roots(browser, roots or DEFAULT_ROOTS):
        for item, path in _walk(root, rname, 1, 8, state):
            if not getattr(item, "is_loadable", False):
                continue
            if by_name:
                nm = str(item.name).lower()
                if nm == key.lower():
                    return item
                if partial is None and key.lower() in nm:
                    partial = item
            else:
                if (hasattr(item, "uri") and item.uri == key) or path == key:
                    return item
    return partial


def op_browser_load(cs, args):
    key = args.get("uri")
    by_name = False
    if key is None:
        key = args.get("name")
        by_name = True
    if not key:
        raise OpError("uri か name が要ります")
    if "track_index" not in args:
        raise OpError("track_index が要ります")
    browser = get_app().browser
    if not hasattr(browser, "load_item"):
        raise OpError("この Live の browser に load_item がありません")
    # 全 root を順に歩くと samples / sounds で走査上限に達するので、探す root を絞る
    roots = args.get("roots")
    if not roots and not by_name:
        head = key.split("#", 1)[0].split(":")[-1].lower() if key.startswith("query:") else key.split("/", 1)[0]
        roots = [head] if head in DEFAULT_ROOTS else None
    item = _find(browser, key, by_name, roots)
    if item is None:
        raise OpError("見つかりません: %s" % key)
    ops_track.op_track_select(cs, {"index": args["track_index"], "type": args.get("type", "track")})
    browser.load_item(item)
    return {"loaded": item.name}


OPS = {
    "browser.search": op_browser_search,
    "browser.load": op_browser_load,
}
