// Remote Script "LiveMCP"（Live 内、127.0.0.1:3362）への TCP クライアント。
// 1 接続 = 1 リクエスト。改行区切り JSON 1 行を送り、1 行の応答を受ける。
//   送信: {"id","op","args"}  応答: {"id","ok":true,"result"} / {"id","ok":false,"error"}
"use strict";

const net = require("node:net");

const DEFAULT_PORT = 3362;
const DEFAULT_TIMEOUT_MS = 15000;

class RemoteScriptBridge {
  constructor({ host = "127.0.0.1", port = DEFAULT_PORT } = {}) {
    this.host = host;
    this.port = port;
    this._seq = 0;
  }

  call(op, args = {}, { timeoutMs = DEFAULT_TIMEOUT_MS } = {}) {
    const id = ++this._seq;
    return new Promise((resolve, reject) => {
      let buf = "";
      let settled = false;
      const sock = net.createConnection({ host: this.host, port: this.port });
      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        sock.destroy();
        fn(value);
      };
      sock.setTimeout(timeoutMs);
      sock.on("connect", () => sock.write(JSON.stringify({ id, op, args }) + "\n"));
      sock.on("data", (chunk) => {
        buf += chunk.toString("utf8");
        const nl = buf.indexOf("\n");
        if (nl < 0) return;
        let msg;
        try {
          msg = JSON.parse(buf.slice(0, nl));
        } catch (e) {
          return finish(reject, new Error(`Remote Script の応答が JSON ではありません: ${buf.slice(0, nl)}`));
        }
        if (msg.ok) finish(resolve, msg.result);
        else finish(reject, new Error(msg.error || "Remote Script がエラーを返しました"));
      });
      sock.on("timeout", () =>
        finish(reject, new Error(`Remote Script の応答なし（${op}、${timeoutMs}ms）`))
      );
      sock.on("error", (err) => {
        if (err.code === "ECONNREFUSED") {
          finish(
            reject,
            new Error(
              `Remote Script に接続できません（${this.host}:${this.port}）。Live が起動していないか、` +
                'Control Surface "LiveMCP" が未選択です'
            )
          );
        } else {
          finish(reject, err);
        }
      });
      sock.on("close", () => finish(reject, new Error(`Remote Script が応答前に接続を閉じました（${op}）`)));
    });
  }
}

module.exports = { RemoteScriptBridge, DEFAULT_PORT, DEFAULT_TIMEOUT_MS };
