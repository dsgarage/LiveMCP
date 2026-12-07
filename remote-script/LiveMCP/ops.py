# op の振り分け。OPS は op 名 -> 関数(cs, args)。
# 1 リクエストは 1 フレーム内で終える(重い走査は各 op の limit で切る)。

from __future__ import absolute_import

import traceback

from . import ops_core, ops_track, ops_browser, ops_clip, ops_device

_MODULES = (ops_core, ops_track, ops_browser, ops_clip, ops_device)

OPS = {}
for _m in _MODULES:
    OPS.update(_m.OPS)


def _run_op(cs, op, args):
    fn = OPS.get(op)
    if fn is None:
        raise ops_core.OpError("未知の op: %r" % (op,))
    return fn(cs, args)


def _with_undo(cs, args, body):
    """args['undo_group'] が真なら begin/end_undo_step で囲む(例外時も end)。"""
    if not args.get("undo_group"):
        return body()
    song = cs.song()
    song.begin_undo_step()
    try:
        return body()
    finally:
        song.end_undo_step()


def op_batch(cs, args):
    items = args.get("ops")
    if not isinstance(items, list):
        raise ops_core.OpError("batch には ops の配列が要ります")

    def body():
        results = []
        for i, item in enumerate(items):
            if not isinstance(item, dict) or "op" not in item:
                raise ops_core.OpError("batch[%d]: op がありません" % i)
            if item["op"] == "batch":
                raise ops_core.OpError("batch[%d]: batch は入れ子にできません" % i)
            try:
                results.append(_run_op(cs, item["op"], item.get("args") or {}))
            except Exception as e:
                raise ops_core.OpError("batch[%d] %s: %s" % (i, item["op"], e))
        return results

    return _with_undo(cs, {"undo_group": args.get("undo_group")}, body)


OPS["batch"] = op_batch


def dispatch(cs, req):
    rid = req.get("id") if isinstance(req, dict) else None
    try:
        if not isinstance(req, dict):
            raise ops_core.OpError("リクエストは JSON オブジェクトにしてください")
        op = req.get("op")
        args = req.get("args")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ops_core.OpError("args はオブジェクトにしてください")
        result = _with_undo(cs, args, lambda: _run_op(cs, op, args)) if op != "batch" \
            else _run_op(cs, op, args)
        return {"id": rid, "ok": True, "result": ops_core.to_json(result)}
    except ops_core.OpError as e:
        return {"id": rid, "ok": False, "error": str(e)}
    except Exception as e:
        return {"id": rid, "ok": False, "error": "%s: %s" % (type(e).__name__, e),
                "trace": traceback.format_exc()}
