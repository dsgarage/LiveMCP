# LiveMCP Remote Script(Issue #25 / 親 #4)
#
# Live のメインスレッド(update_display)で 127.0.0.1:3362 を非ブロッキングに
# 受け、1 接続 1 リクエスト(改行区切り JSON 1 行)を ops.dispatch に渡す薄い
# ブリッジ。LiveAPI はスレッドから触らない。形は LiveMCP_Probe を踏襲。
#
# このファイルを変えたときだけ Live の再起動が要る。ops*.py は `reload` op で
# 差し替えられる。

from __future__ import absolute_import

import errno
import importlib
import json
import socket
import time
import traceback

from _Framework.ControlSurface import ControlSurface

from . import ops, ops_core, ops_track, ops_browser, ops_clip, ops_device

PORT = 3362  # 3360 = M4L 版、3361 = Probe
_RELOAD_ORDER = (ops_core, ops_track, ops_browser, ops_clip, ops_device, ops)


def create_instance(c_instance):
    return LiveMCP(c_instance)


class LiveMCP(ControlSurface):
    def __init__(self, c_instance):
        super(LiveMCP, self).__init__(c_instance)
        self._sock = None
        self._error = None
        with self.component_guard():
            self.log_message("LiveMCP: ロードされました")
            self._open_socket()
            self.show_message("LiveMCP: 準備完了")

    def _open_socket(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", PORT))
            s.listen(4)
            s.setblocking(False)
            self._sock = s
            self.log_message("LiveMCP: 127.0.0.1:%d で待機中" % PORT)
        except Exception as e:
            self._error = repr(e)
            self.log_message("LiveMCP: ソケットを開けませんでした %r" % (e,))

    def update_display(self):
        # メインスレッドから ~100ms 間隔で呼ばれる。ここで処理するので
        # LiveAPI をワーカースレッドから触らずに済む。
        super(LiveMCP, self).update_display()
        if self._sock is None:
            return
        try:
            conn, _ = self._sock.accept()
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return
            return
        req = None
        try:
            conn.settimeout(0.5)
            data = self._read_line(conn)
            if not data:
                result = {"ok": False, "error": "空のリクエスト"}
            else:
                req = json.loads(data)
                result = self._handle(req)
        except Exception:
            result = {"ok": False, "error": traceback.format_exc()}
        if isinstance(req, dict) and "id" in req and "id" not in result:
            result["id"] = req["id"]
        try:
            conn.sendall((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            pass
        finally:
            conn.close()

    @staticmethod
    def _read_line(conn):
        # 1 行(改行まで)を読む。大きい batch でも 64KB を超えて受けられるように
        # 改行が来るまで続ける(上限 8MB、全体で 0.5 秒)。
        buf = b""
        deadline = time.time() + 0.5
        while b"\n" not in buf and len(buf) < 8 * 1024 * 1024:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf += chunk
            if time.time() > deadline:
                break
        return buf.decode("utf-8").strip()

    def _handle(self, req):
        if isinstance(req, dict) and req.get("op") == "reload":
            names = []
            for mod in _RELOAD_ORDER:
                importlib.reload(mod)
                names.append(mod.__name__.split(".")[-1])
            return {"id": req.get("id"), "ok": True, "result": {"reloaded": names}}
        return ops.dispatch(self, req)

    def disconnect(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self.log_message("LiveMCP: 切断しました")
        super(LiveMCP, self).disconnect()
