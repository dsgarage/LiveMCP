# Live 無しで ops*.py を検証する。偽の Live / _Framework を sys.modules に差し込む。
# Python 3.9 でも動く書き方にしている。

import json
import os
import sys
import types
import unittest


def _install_fakes():
    live = types.ModuleType("Live")
    app_holder = {}

    class _AppModule(object):
        @staticmethod
        def get_application():
            return app_holder["app"]

    live.Application = _AppModule
    live._app_holder = app_holder
    sys.modules["Live"] = live

    fw = types.ModuleType("_Framework")
    cs_mod = types.ModuleType("_Framework.ControlSurface")

    class ControlSurface(object):
        def __init__(self, c_instance=None):
            self.messages = []

        def song(self):
            return self._song

        def show_message(self, t):
            self.messages.append(t)

        def log_message(self, t):
            pass

        def update_display(self):
            pass

        def disconnect(self):
            pass

        def component_guard(self):
            import contextlib
            return contextlib.nullcontext() if hasattr(contextlib, "nullcontext") else _Null()

    class _Null(object):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    cs_mod.ControlSurface = ControlSurface
    fw.ControlSurface = cs_mod
    sys.modules["_Framework"] = fw
    sys.modules["_Framework.ControlSurface"] = cs_mod
    return live


LIVE = _install_fakes()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import LiveMCP  # noqa: E402
from LiveMCP import ops, ops_core, ops_browser  # noqa: E402


class Vector(list):
    pass


class FakeParam(object):
    def __init__(self, v=0.0, name="P", lo=0.0, hi=1.0, items=None):
        self.value = v
        self.name = name
        self.min = lo
        self.max = hi
        self.is_quantized = items is not None
        if items is not None:
            self.value_items = tuple(items)


class FakeMixer(object):
    def __init__(self):
        self.volume = FakeParam(0.85)
        self.panning = FakeParam(0.0)
        self.sends = [FakeParam(0.0), FakeParam(0.0)]


class FakeDevice(object):
    def __init__(self, name):
        self.name = name
        self.class_name = "Operator"
        self.is_active = True
        self.parameters = Vector([FakeParam(0.5, "Device On"), FakeParam(0.2, "Filter Freq"),
                                  FakeParam(1, "Wave", 0, 2, ["Sine", "Saw", "Square"])])


class FakeTrack(object):
    def __init__(self, name, midi=False, foldable=False, group=None):
        self.name = name
        self.has_midi_input = midi
        self.is_foldable = foldable
        self.is_grouped = group is not None
        self.group_track = group
        self.color_index = 3
        self.mute = False
        self.solo = False
        self.arm = False
        self.mixer_device = FakeMixer()
        self.devices = Vector([FakeDevice("Operator")])
        self.clip_slots = Vector([FakeSlot(), FakeSlot()])
        self.is_part_of_selection = False

    def delete_device(self, i):
        del self.devices[i]


class FakeNote(object):
    def __init__(self, **kw):
        self.mute = False
        self.__dict__.update(kw)


class FakeClip(object):
    def __init__(self, length):
        self.length = length
        self.name = ""
        self.color_index = 0
        self.looping = False
        self.loop_start = 0.0
        self.loop_end = length
        self.notes = []
        self.removed = []
        self.stopped = False

    def get_notes_extended(self, fp, ps, ft, ts):
        return list(self.notes)

    def add_new_notes(self, notes):
        for n in notes:
            self.notes.append(FakeNote(**n) if isinstance(n, dict) else n)

    def remove_notes_extended(self, fp, ps, ft, ts):
        self.removed.append((fp, ps, ft, ts))
        self.notes = []

    def stop(self):
        self.stopped = True


class FakeSlot(object):
    def __init__(self):
        self.has_clip = False
        self.clip = None
        self.fired = False

    def create_clip(self, length):
        self.clip = FakeClip(length)
        self.has_clip = True

    def delete_clip(self):
        self.clip = None
        self.has_clip = False

    def fire(self):
        self.fired = True

    def stop(self):
        pass


class FakeScene(object):
    def __init__(self):
        self.name = ""
        self.fired = False

    def fire(self):
        self.fired = True


class FakeSongView(object):
    selected_track = None


class FakeSong(object):
    def __init__(self):
        self.calls = []
        self.group = FakeTrack("Grp", foldable=True)
        self.tracks = Vector([FakeTrack("Lead", midi=True), FakeTrack("Aud"),
                              self.group, FakeTrack("Kid", midi=True, group=self.group)])
        self.return_tracks = Vector([FakeTrack("A Reverb")])
        self.master_track = FakeTrack("Master")
        self.scenes = Vector([FakeScene()])
        self.view = FakeSongView()
        self.file_path = "/tmp/x.als"
        self.can_undo = True
        self.can_redo = False
        self.tempo = 120.0
        self.is_playing = False
        self.metronome = False
        self.record_mode = False
        self.current_song_time = 0.0

    def begin_undo_step(self):
        self.calls.append("begin")

    def end_undo_step(self):
        self.calls.append("end")

    def undo(self):
        self.calls.append("undo")

    def redo(self):
        self.calls.append("redo")

    def create_midi_track(self, i):
        t = FakeTrack("MIDI", midi=True)
        self.tracks.insert(len(self.tracks) if i < 0 else i, t)

    def create_audio_track(self, i):
        self.tracks.insert(len(self.tracks) if i < 0 else i, FakeTrack("Audio"))

    def create_return_track(self):
        self.return_tracks.append(FakeTrack("B Return"))

    def delete_track(self, i):
        del self.tracks[i]

    def create_scene(self, i):
        self.scenes.append(FakeScene())

    def delete_scene(self, i):
        del self.scenes[i]

    def start_playing(self):
        self.is_playing = True

    def stop_playing(self):
        self.is_playing = False


class FakeItem(object):
    def __init__(self, name, loadable=False, children=None, uri=None):
        self.name = name
        self.is_loadable = loadable
        self.children = Vector(children or [])
        if uri is not None:
            self.uri = uri


class FakeBrowser(object):
    def __init__(self):
        deep = FakeItem("d1", children=[FakeItem("d2", children=[FakeItem("d3", children=[
            FakeItem("d4", children=[FakeItem("Wavetable Deep", loadable=True)])])])])
        self.instruments = FakeItem("instruments", children=[
            FakeItem("Operator", loadable=True, uri="query:Operator"),
            FakeItem("Wavetable", loadable=True, uri="query:Wavetable"),
            FakeItem("Folder", children=[FakeItem("Wavetable Pad", loadable=True)]),
            deep,
        ])
        self.audio_effects = FakeItem("audio_effects", children=[
            FakeItem("EQ Eight", loadable=True)])
        self.loaded = []

    def load_item(self, item):
        self.loaded.append(item)


class FakeAppView(object):
    def __init__(self):
        self.focused = []

    def focus_view(self, n):
        self.focused.append(n)

    def is_view_visible(self, n):
        return True


class FakeApp(object):
    def __init__(self):
        self.browser = FakeBrowser()
        self.view = FakeAppView()
        self.open_dialog_count = 0
        self.current_dialog_message = "stale"
        self.current_dialog_button_count = 0
        self.pressed = []

    def get_major_version(self):
        return 12

    def get_minor_version(self):
        return 4

    def get_bugfix_version(self):
        return 16

    def press_current_dialog_button(self, i):
        self.pressed.append(i)


def make_cs():
    orig = LiveMCP.LiveMCP._open_socket
    LiveMCP.LiveMCP._open_socket = lambda self: None  # テストでは 3362 を開かない
    try:
        cs = LiveMCP.LiveMCP(None)
    finally:
        LiveMCP.LiveMCP._open_socket = orig
    cs._song = FakeSong()
    LIVE._app_holder["app"] = FakeApp()
    return cs


def call(cs, op, args=None, undo=False):
    a = dict(args or {})
    if undo:
        a["undo_group"] = True
    return ops.dispatch(cs, {"id": 7, "op": op, "args": a})


class ResolvePathTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_ok(self):
        r = ops_core.resolve_path
        self.assertIs(r(self.cs, "song"), self.cs._song)
        self.assertIs(r(self.cs, "app"), LIVE._app_holder["app"])
        self.assertIs(r(self.cs, "song.view"), self.cs._song.view)
        self.assertIs(r(self.cs, "app.browser"), LIVE._app_holder["app"].browser)
        t = self.cs._song.tracks[1]
        self.assertIs(r(self.cs, "song.tracks[1]"), t)
        self.assertIs(r(self.cs, "song.tracks[0].devices[0].parameters[1]"),
                      self.cs._song.tracks[0].devices[0].parameters[1])
        self.assertIs(r(self.cs, "song.tracks[0].clip_slots[1].clip"), None)

    def test_bad_tokens(self):
        for bad in ("", "x", "song.", "song..tracks", "song.__class__", "song._x",
                    "song.tracks[-1]", "song.tracks[a]", "song.tracks[0", "song.tracks(0)",
                    "song.tracks[0]; import os", "song[0]", "__import__('os')"):
            with self.assertRaises(ops_core.OpError, msg=bad):
                ops_core.resolve_path(self.cs, bad)

    def test_no_eval(self):
        # 式として評価されないこと(括弧・演算子はトークン不正で弾かれる)
        with self.assertRaises(ops_core.OpError):
            ops_core.resolve_path(self.cs, "song.tracks[0+1]")
        with self.assertRaises(ops_core.OpError):
            ops_core.resolve_path(self.cs, "song.tracks.__len__()")

    def test_out_of_range_and_missing(self):
        with self.assertRaises(ops_core.OpError) as c:
            ops_core.resolve_path(self.cs, "song.tracks[99]")
        self.assertIn("範囲外", str(c.exception))
        with self.assertRaises(ops_core.OpError):
            ops_core.resolve_path(self.cs, "song.nope")
        with self.assertRaises(ops_core.OpError):
            ops_core.resolve_path(self.cs, "song.tempo[0]")


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_unknown_op(self):
        r = call(self.cs, "nope")
        self.assertFalse(r["ok"])
        self.assertIn("未知の op", r["error"])
        self.assertEqual(r["id"], 7)

    def test_ok_and_json(self):
        r = call(self.cs, "ping")
        self.assertTrue(r["ok"])
        self.assertEqual(r["result"]["track_count"], 4)
        self.assertEqual(r["result"]["live_version"], "12.4.16")
        json.dumps(r)

    def test_undo_group_wraps(self):
        r = call(self.cs, "track.create", {"type": "midi"}, undo=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.cs._song.calls, ["begin", "end"])

    def test_undo_group_end_on_exception(self):
        r = call(self.cs, "track.delete", {"index": 99}, undo=True)
        self.assertFalse(r["ok"])
        self.assertEqual(self.cs._song.calls, ["begin", "end"])

    def test_no_undo_without_flag(self):
        call(self.cs, "ping")
        self.assertEqual(self.cs._song.calls, [])

    def test_unexpected_exception_has_trace(self):
        self.cs._song.tracks = None
        r = call(self.cs, "ping")
        self.assertFalse(r["ok"])
        self.assertIn("trace", r)

    def test_batch(self):
        r = call(self.cs, "batch", {"ops": [
            {"op": "track.create", "args": {"type": "audio", "name": "B1"}},
            {"op": "track.create", "args": {"type": "midi", "name": "B2"}},
        ], "undo_group": True})
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(r["result"]), 2)
        self.assertEqual(self.cs._song.calls, ["begin", "end"])
        self.assertEqual(len(self.cs._song.tracks), 6)

    def test_batch_error_stops_and_ends_undo(self):
        r = call(self.cs, "batch", {"ops": [
            {"op": "track.create", "args": {"type": "audio"}},
            {"op": "bogus"},
            {"op": "track.create", "args": {"type": "audio"}},
        ], "undo_group": True})
        self.assertFalse(r["ok"])
        self.assertIn("batch[1]", r["error"])
        self.assertEqual(self.cs._song.calls, ["begin", "end"])
        self.assertEqual(len(self.cs._song.tracks), 5)

    def test_batch_nested_rejected(self):
        r = call(self.cs, "batch", {"ops": [{"op": "batch", "args": {"ops": []}}]})
        self.assertFalse(r["ok"])

    def test_bad_request_shapes(self):
        self.assertFalse(ops.dispatch(self.cs, [1])["ok"])
        self.assertFalse(ops.dispatch(self.cs, {"op": "ping", "args": 3})["ok"])


class CoreOpsTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_dialog_read_zero(self):
        r = call(self.cs, "dialog.read")["result"]
        self.assertEqual(r["open_dialog_count"], 0)
        self.assertEqual(r["message"], "")  # count 0 のとき message は空

    def test_dialog_read_open(self):
        app = LIVE._app_holder["app"]
        app.open_dialog_count = 1
        app.current_dialog_message = "プロジェクトフォルダーの外です"
        app.current_dialog_button_count = 2
        r = call(self.cs, "dialog.read")["result"]
        self.assertEqual(r, {"open_dialog_count": 1, "message": "プロジェクトフォルダーの外です",
                             "button_count": 2})

    def test_dialog_read_exception_is_string(self):
        app = LIVE._app_holder["app"]

        class Boom(FakeApp):
            @property
            def open_dialog_count(self):
                raise RuntimeError("x")

            @open_dialog_count.setter
            def open_dialog_count(self, v):
                pass

        b = Boom()
        b.__class__ = Boom
        LIVE._app_holder["app"] = b
        r = call(self.cs, "dialog.read")
        self.assertTrue(r["ok"])
        self.assertIn("error", r["result"]["open_dialog_count"])

    def test_dialog_press(self):
        call(self.cs, "dialog.press", {"index": 1})
        self.assertEqual(LIVE._app_holder["app"].pressed, [1])

    def test_get_set_call_dir(self):
        self.assertEqual(call(self.cs, "get", {"path": "song", "prop": "tempo"})["result"], 120.0)
        call(self.cs, "set", {"path": "song", "prop": "tempo", "value": 100.0})
        self.assertEqual(self.cs._song.tempo, 100.0)
        r = call(self.cs, "call", {"path": "song", "method": "undo"})
        self.assertTrue(r["ok"])
        self.assertIn("undo", self.cs._song.calls)
        d = call(self.cs, "dir", {"path": "song.view"})["result"]["members"]
        self.assertIn("selected_track", d)
        self.assertFalse(call(self.cs, "get", {"path": "song", "prop": "__class__"})["ok"])
        self.assertFalse(call(self.cs, "call", {"path": "song", "method": "nope"})["ok"])

    def test_vector_to_list_and_repr(self):
        r = call(self.cs, "get", {"path": "song", "prop": "tracks"})
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["result"]), 4)
        self.assertTrue(all(isinstance(x, str) for x in r["result"]))  # Live オブジェクトは repr

    def test_to_json(self):
        self.assertEqual(ops_core.to_json((1, [2.5, None], {"a": True})), [1, [2.5, None], {"a": True}])
        self.assertEqual(ops_core.to_json(float("nan")), "nan")
        self.assertEqual(ops_core.to_json(Vector([1, 2])), [1, 2])
        self.assertIsInstance(ops_core.to_json(object()), str)
        json.dumps(ops_core.to_json({"x": Vector([object()])}))

    def test_message_and_view(self):
        call(self.cs, "message", {"text": "hi"})
        self.assertIn("hi", self.cs.messages)
        call(self.cs, "view.focus", {"name": "Session"})
        self.assertEqual(LIVE._app_holder["app"].view.focused, ["Session"])
        self.assertTrue(call(self.cs, "view.is_visible", {"name": "Browser"})["result"]["visible"])


class TrackOpsTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_tracks_list_types(self):
        ts = call(self.cs, "tracks.list")["result"]["tracks"]
        by = [(t["type"], t["name"]) for t in ts]
        self.assertEqual(by, [("midi", "Lead"), ("audio", "Aud"), ("group", "Grp"),
                              ("midi", "Kid"), ("return", "A Reverb"), ("master", "Master")])
        kid = ts[3]
        self.assertTrue(kid["is_grouped"])
        self.assertEqual(kid["group_index"], 2)
        self.assertEqual(ts[0]["group_index"], None)
        self.assertEqual(ts[0]["devices"], ["Operator"])

    def test_create_set_delete(self):
        r = call(self.cs, "track.create", {"type": "midi", "index": 1, "name": "N", "color_index": 5})
        self.assertEqual(r["result"]["index"], 1)
        self.assertEqual(self.cs._song.tracks[1].name, "N")
        self.assertEqual(self.cs._song.tracks[1].color_index, 5)
        self.assertFalse(call(self.cs, "track.create", {"type": "x"})["ok"])
        r = call(self.cs, "track.create", {"type": "return"})
        self.assertEqual(r["result"]["type"], "return")
        r = call(self.cs, "track.set", {"index": 0, "name": "Z", "mute": True, "volume": 0.5,
                                        "pan": -1.0, "sends": [0.1, None]})
        self.assertTrue(r["ok"], r)
        t = self.cs._song.tracks[0]
        self.assertEqual((t.name, t.mute, t.mixer_device.volume.value, t.mixer_device.panning.value),
                         ("Z", True, 0.5, -1.0))
        self.assertEqual(t.mixer_device.sends[0].value, 0.1)
        self.assertFalse(call(self.cs, "track.set", {"index": 0, "sends": [1, 2, 3]})["ok"])
        n = len(self.cs._song.tracks)
        call(self.cs, "track.delete", {"index": 0})
        self.assertEqual(len(self.cs._song.tracks), n - 1)

    def test_select_and_selection(self):
        r = call(self.cs, "track.select", {"index": 1})
        self.assertTrue(r["ok"])
        self.assertIs(self.cs._song.view.selected_track, self.cs._song.tracks[1])
        self.assertIn("Session", LIVE._app_holder["app"].view.focused)
        self.cs._song.tracks[0].is_part_of_selection = True
        s = call(self.cs, "selection.read")["result"]
        self.assertEqual([x["name"] for x in s["selected"]], ["Lead"])
        self.assertFalse(call(self.cs, "track.select", {"index": 50})["ok"])


class BrowserOpsTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_search_partial_loadable_only(self):
        r = call(self.cs, "browser.search", {"query": "wavetable"})["result"]
        names = sorted(x["name"] for x in r["results"])
        # 深さ 4 の制限により d1/d2/d3/d4 配下(深さ 5)の Wavetable Deep は出ない
        self.assertEqual(names, ["Wavetable", "Wavetable Pad"])
        self.assertTrue(r["has_uri"])
        folder = [x for x in r["results"] if x["name"] == "Wavetable Pad"][0]
        self.assertEqual(folder["path"], "instruments/Folder/Wavetable Pad")
        self.assertIsNone(folder["uri"])  # uri 属性が無い項目は None

    def test_search_depth(self):
        r = call(self.cs, "browser.search", {"query": "Deep", "max_depth": 5})["result"]
        self.assertEqual([x["name"] for x in r["results"]], ["Wavetable Deep"])
        r = call(self.cs, "browser.search", {"query": "Deep", "max_depth": 4})["result"]
        self.assertEqual(r["results"], [])

    def test_search_max_results(self):
        r = call(self.cs, "browser.search", {"query": "e", "max_results": 2})["result"]
        self.assertEqual(r["count"], 2)
        self.assertTrue(r["truncated"])

    def test_search_visit_cap(self):
        old = ops_browser.MAX_VISITS
        ops_browser.MAX_VISITS = 2
        try:
            r = call(self.cs, "browser.search", {"query": "e"})["result"]
        finally:
            ops_browser.MAX_VISITS = old
        self.assertTrue(r["truncated"])

    def test_search_roots_and_missing_query(self):
        r = call(self.cs, "browser.search", {"query": "EQ", "roots": ["audio_effects", "nonexistent"]})
        self.assertEqual([x["name"] for x in r["result"]["results"]], ["EQ Eight"])
        self.assertFalse(call(self.cs, "browser.search", {})["ok"])

    def test_load_by_uri_name_path(self):
        app = LIVE._app_holder["app"]
        r = call(self.cs, "browser.load", {"uri": "query:Operator", "track_index": 0})
        self.assertTrue(r["ok"], r)
        self.assertEqual(app.browser.loaded[-1].name, "Operator")
        self.assertIs(self.cs._song.view.selected_track, self.cs._song.tracks[0])
        call(self.cs, "browser.load", {"name": "eq eight", "track_index": 1})
        self.assertEqual(app.browser.loaded[-1].name, "EQ Eight")
        call(self.cs, "browser.load", {"uri": "instruments/Folder/Wavetable Pad", "track_index": 1})
        self.assertEqual(app.browser.loaded[-1].name, "Wavetable Pad")
        self.assertFalse(call(self.cs, "browser.load", {"name": "zzz", "track_index": 0})["ok"])
        self.assertFalse(call(self.cs, "browser.load", {"name": "Operator"})["ok"])


class ClipOpsTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_clip_lifecycle(self):
        a = {"track": 0, "slot": 0}
        self.assertTrue(call(self.cs, "clip.create_midi", dict(a, length=8))["ok"])
        self.assertFalse(call(self.cs, "clip.create_midi", a)["ok"])
        r = call(self.cs, "clip.set_notes", dict(a, notes=[
            {"pitch": 60, "start_time": 0, "duration": 1, "velocity": 90}]))
        self.assertTrue(r["ok"], r)
        notes = call(self.cs, "clip.get_notes", a)["result"]["notes"]
        self.assertEqual(notes[0]["pitch"], 60)
        r = call(self.cs, "clip.set_notes", dict(a, replace=True, notes=[
            {"pitch": 62, "start_time": 0, "duration": 1}]))
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.cs._song.tracks[0].clip_slots[0].clip.removed), 1)
        self.assertEqual(call(self.cs, "clip.get_notes", a)["result"]["notes"][0]["pitch"], 62)
        self.assertFalse(call(self.cs, "clip.set_notes", dict(a, notes=[{"pitch": 1}]))["ok"])
        call(self.cs, "clip.set", dict(a, name="C", looping=True, loop_start=1.0, loop_end=4.0))
        clip = self.cs._song.tracks[0].clip_slots[0].clip
        self.assertEqual((clip.name, clip.looping, clip.loop_start, clip.loop_end), ("C", True, 1.0, 4.0))
        call(self.cs, "clip.fire", a)
        self.assertTrue(self.cs._song.tracks[0].clip_slots[0].fired)
        call(self.cs, "clip.stop", a)
        self.assertTrue(clip.stopped)
        self.assertTrue(call(self.cs, "clip.delete", a)["ok"])
        self.assertFalse(call(self.cs, "clip.delete", a)["ok"])

    def test_missing_note_api_message(self):
        a = {"track": 0, "slot": 0}
        call(self.cs, "clip.create_midi", a)

        class OldClip(object):  # ノート API を持たない Clip
            length = 4.0

        self.cs._song.tracks[0].clip_slots[0].clip = OldClip()
        r = call(self.cs, "clip.get_notes", a)
        self.assertFalse(r["ok"])
        self.assertIn("get_notes_extended", r["error"])
        r = call(self.cs, "clip.set_notes", dict(a, notes=[]))
        self.assertIn("add_new_notes", r["error"])

    def test_range_errors(self):
        self.assertFalse(call(self.cs, "clip.fire", {"track": 99, "slot": 0})["ok"])
        self.assertFalse(call(self.cs, "clip.fire", {"track": 0, "slot": 9})["ok"])
        self.assertFalse(call(self.cs, "clip.get_notes", {"track": 0, "slot": 0})["ok"])

    def test_scene_and_transport(self):
        r = call(self.cs, "scene.create", {"name": "S2"})
        self.assertEqual(r["result"], {"index": 1, "name": "S2"})
        call(self.cs, "scene.set", {"index": 1, "name": "S3"})
        self.assertEqual(self.cs._song.scenes[1].name, "S3")
        call(self.cs, "scene.fire", {"index": 1})
        self.assertTrue(self.cs._song.scenes[1].fired)
        call(self.cs, "scene.delete", {"index": 1})
        self.assertEqual(len(self.cs._song.scenes), 1)
        self.assertFalse(call(self.cs, "scene.delete", {"index": 5})["ok"])
        self.assertTrue(call(self.cs, "transport.play")["result"]["is_playing"])
        self.assertFalse(call(self.cs, "transport.stop")["result"]["is_playing"])
        self.assertEqual(call(self.cs, "transport.tempo", {"tempo": 90})["result"]["tempo"], 90)
        self.assertTrue(call(self.cs, "transport.metronome", {"enabled": True})["result"]["metronome"])
        self.assertEqual(call(self.cs, "transport.current_song_time", {"time": 4})["result"]
                         ["current_song_time"], 4)


class DeviceOpsTest(unittest.TestCase):
    def setUp(self):
        self.cs = make_cs()

    def test_list_and_params(self):
        r = call(self.cs, "device.list", {"track": 0})["result"]["devices"]
        self.assertEqual(r, [{"index": 0, "name": "Operator", "class_name": "Operator",
                              "is_active": True, "parameter_count": 3}])
        ps = call(self.cs, "device.params", {"track": 0, "device": 0})["result"]["params"]
        self.assertEqual(ps[1]["name"], "Filter Freq")
        self.assertNotIn("value_items", ps[1])
        self.assertTrue(ps[2]["is_quantized"])
        self.assertEqual(ps[2]["value_items"], ["Sine", "Saw", "Square"])
        r = call(self.cs, "device.list", {"track": 0, "type": "return"})
        self.assertTrue(r["ok"])
        self.assertFalse(call(self.cs, "device.list", {"track": 99})["ok"])
        self.assertFalse(call(self.cs, "device.params", {"track": 0, "device": 5})["ok"])

    def test_set_param_resolution_and_range(self):
        a = {"track": 0, "device": 0}
        r = call(self.cs, "device.set_param", dict(a, param=1, value=0.7))
        self.assertEqual(r["result"], {"param": 1, "name": "Filter Freq", "value": 0.7})
        r = call(self.cs, "device.set_param", dict(a, param="Filter Freq", value=0.1))
        self.assertEqual(r["result"]["value"], 0.1)
        r = call(self.cs, "device.set_param", dict(a, param="filter freq", value=0.3))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["result"]["param"], 1)
        self.assertFalse(call(self.cs, "device.set_param", dict(a, param="nope", value=0))["ok"])
        self.assertFalse(call(self.cs, "device.set_param", dict(a, param=9, value=0))["ok"])
        r = call(self.cs, "device.set_param", dict(a, param=1, value=1.5))
        self.assertFalse(r["ok"])
        self.assertIn("範囲外", r["error"])
        self.assertFalse(call(self.cs, "device.set_param", dict(a, param=1, value=-0.1))["ok"])
        self.assertEqual(self.cs._song.tracks[0].devices[0].parameters[1].value, 0.3)
        # quantized は index 値の範囲で検査
        self.assertTrue(call(self.cs, "device.set_param", dict(a, param="Wave", value=2))["ok"])
        self.assertFalse(call(self.cs, "device.set_param", dict(a, param="Wave", value=3))["ok"])
        self.assertFalse(call(self.cs, "device.set_param", dict(a, param=1, value="x"))["ok"])

    def test_delete(self):
        r = call(self.cs, "device.delete", {"track": 0, "device": 0})
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.cs._song.tracks[0].devices), 0)
        self.assertFalse(call(self.cs, "device.delete", {"track": 0, "device": 0})["ok"])
        t = self.cs._song.tracks[1]
        t.__class__ = type("NoDel", (object,), {})  # delete_device の無い Track
        self.assertFalse(call(self.cs, "device.delete", {"track": 1, "device": 0})["ok"])


class SocketHandleTest(unittest.TestCase):
    def test_update_display_roundtrip(self):
        import socket
        cs = make_cs()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        srv.setblocking(False)
        cs._sock = srv
        try:
            c = socket.create_connection(srv.getsockname())
            big = {"id": 9, "op": "batch", "args": {"ops": [{"op": "ping"}] * 3000}}
            c.sendall((json.dumps(big) + "\n").encode())  # 64KB 超でも受けられる
            cs.update_display()
            c.settimeout(2)
            data = b""
            while b"\n" not in data:
                data += c.recv(1 << 20)
            resp = json.loads(data.decode().strip().split("\n")[0])
            self.assertEqual(resp["id"], 9)
            self.assertTrue(resp["ok"])
            self.assertEqual(len(resp["result"]), 3000)
            c.close()
        finally:
            srv.close()
            cs._sock = None

    def test_reload_and_handle(self):
        cs = make_cs()
        r = cs._handle({"id": 1, "op": "reload"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["result"]["reloaded"][-1], "ops")
        # reload 後も動く
        from LiveMCP import ops as ops2
        self.assertTrue(ops2.dispatch(cs, {"op": "ping"})["ok"])


if __name__ == "__main__":
    unittest.main()
