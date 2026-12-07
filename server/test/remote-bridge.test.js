"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const net = require("node:net");
const { RemoteScriptBridge } = require("../src/remote-bridge");

// 偽の Remote Script。handler(req, socket) を差し替える
function fakeRs(handler) {
  return new Promise((resolve) => {
    const server = net.createServer((sock) => {
      let buf = "";
      sock.on("data", (d) => {
        buf += d.toString();
        const nl = buf.indexOf("\n");
        if (nl >= 0) handler(JSON.parse(buf.slice(0, nl)), sock);
      });
      sock.on("error", () => {});
    });
    server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port }));
  });
}

test("ok:true の result を返し、id・op・args を改行区切り JSON で送る", async () => {
  let seen;
  const { server, port } = await fakeRs((req, sock) => {
    seen = req;
    sock.end(JSON.stringify({ id: req.id, ok: true, result: { pong: 1 } }) + "\n");
  });
  try {
    const rs = new RemoteScriptBridge({ port });
    assert.deepEqual(await rs.call("ping", { a: 1 }), { pong: 1 });
    assert.equal(seen.op, "ping");
    assert.deepEqual(seen.args, { a: 1 });
    assert.equal(typeof seen.id, "number");
  } finally {
    server.close();
  }
});

test("ok:false は Error(error) になる", async () => {
  const { server, port } = await fakeRs((req, sock) =>
    sock.end(JSON.stringify({ id: req.id, ok: false, error: "boom" }) + "\n")
  );
  try {
    await assert.rejects(new RemoteScriptBridge({ port }).call("x"), /boom/);
  } finally {
    server.close();
  }
});

test("接続拒否は Live 未起動 / Control Surface 未選択の文言", async () => {
  const srv = net.createServer();
  await new Promise((r) => srv.listen(0, "127.0.0.1", r));
  const port = srv.address().port;
  await new Promise((r) => srv.close(r));
  await assert.rejects(new RemoteScriptBridge({ port }).call("ping"), /Live が起動していないか.*LiveMCP.*未選択/);
});

test("応答が無ければタイムアウトする", async () => {
  const { server, port } = await fakeRs(() => {});
  try {
    await assert.rejects(new RemoteScriptBridge({ port }).call("ping", {}, { timeoutMs: 50 }), /応答なし/);
  } finally {
    server.close();
  }
});

test("JSON でない応答は reject", async () => {
  const { server, port } = await fakeRs((req, sock) => sock.end("not json\n"));
  try {
    await assert.rejects(new RemoteScriptBridge({ port }).call("ping"), /JSON ではありません/);
  } finally {
    server.close();
  }
});

test("応答前に閉じられたら reject", async () => {
  const { server, port } = await fakeRs((req, sock) => sock.end());
  try {
    await assert.rejects(new RemoteScriptBridge({ port }).call("ping"), /閉じました/);
  } finally {
    server.close();
  }
});
