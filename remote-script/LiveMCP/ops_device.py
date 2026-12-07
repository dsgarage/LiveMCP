# デバイス系 op。track は song.tracks の index(return / master は type 引数)。
# Track.delete_device は実機未確認なので hasattr で分岐する。

from __future__ import absolute_import

from .ops_core import OpError, check_index, get_track, require_args


def _track(cs, args):
    require_args(args, "track")
    return get_track(cs.song(), args["track"], args.get("type", "track"))


def _device(cs, args):
    track = _track(cs, args)
    require_args(args, "device")
    return track, check_index(track.devices, args["device"], "devices")


def op_device_list(cs, args):
    track = _track(cs, args)
    out = []
    for i, d in enumerate(track.devices):
        out.append({
            "index": i,
            "name": d.name,
            "class_name": getattr(d, "class_name", None),
            "is_active": getattr(d, "is_active", None),
            "parameter_count": len(d.parameters),
        })
    return {"devices": out}


def _param_info(i, p):
    info = {
        "index": i,
        "name": p.name,
        "value": p.value,
        "min": p.min,
        "max": p.max,
        "is_quantized": bool(getattr(p, "is_quantized", False)),
    }
    if info["is_quantized"] and hasattr(p, "value_items"):
        info["value_items"] = list(p.value_items)
    return info


def op_device_params(cs, args):
    _, dev = _device(cs, args)
    return {"params": [_param_info(i, p) for i, p in enumerate(dev.parameters)]}


def _find_param(params, key):
    if isinstance(key, bool):
        raise OpError("param は index(整数)か名前(文字列)にしてください")
    if isinstance(key, int):
        return key, check_index(params, key, "parameters")
    if not isinstance(key, str):
        raise OpError("param は index(整数)か名前(文字列)にしてください")
    for i, p in enumerate(params):
        if p.name == key:
            return i, p
    low = key.lower()
    for i, p in enumerate(params):
        if str(p.name).lower() == low:
            return i, p
    raise OpError("パラメータが見つかりません: %s" % key)


def op_device_set_param(cs, args):
    require_args(args, "param", "value")
    _, dev = _device(cs, args)
    i, p = _find_param(dev.parameters, args["param"])
    v = args["value"]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise OpError("value は数値にしてください: %r" % (v,))
    if v < p.min or v > p.max:
        raise OpError("value が範囲外です: %r (%s .. %s)" % (v, p.min, p.max))
    p.value = v
    return {"param": i, "name": p.name, "value": p.value}


def op_device_delete(cs, args):
    track, dev = _device(cs, args)
    if not hasattr(track, "delete_device"):
        raise OpError("この Live の Track に delete_device がありません")
    name = dev.name
    track.delete_device(args["device"])
    return {"deleted": args["device"], "name": name, "device_count": len(track.devices)}


OPS = {
    "device.list": op_device_list,
    "device.params": op_device_params,
    "device.set_param": op_device_set_param,
    "device.delete": op_device_delete,
}
