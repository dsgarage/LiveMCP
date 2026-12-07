"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { createGui } = require("../src/gui");

// exec の呼び出しを記録し、responder(file, args) の戻り値(文字列)を stdout にする。throw したら reject
function makeExec(responder) {
  const calls = [];
  const exec = async (file, args) => {
    calls.push({ file, args });
    const out = await responder(file, args, calls);
    return { stdout: out == null ? "" : String(out), stderr: "" };
  };
  return { exec, calls };
}

const plist = (v) =>
  `<?xml version="1.0"?><plist><dict><key>CGSSessionScreenIsLocked</key><${v}/></dict></plist>`;

test("isScreenLocked は CGSSessionScreenIsLocked を読む", async () => {
  let v = "true";
  const { exec, calls } = makeExec(() => plist(v));
  const gui = createGui({ exec, home: "/h" });
  assert.equal(await gui.isScreenLocked(), true);
  assert.deepEqual(calls[0], { file: "ioreg", args: ["-n", "Root", "-d1", "-a"] });
  v = "false";
  assert.equal(await gui.isScreenLocked(), false);
});

test("isScreenLocked はキーが無ければ false", async () => {
  const gui = createGui({ exec: makeExec(() => "<plist><dict/></plist>").exec });
  assert.equal(await gui.isScreenLocked(), false);
});

test("runGui はエージェント不在を戻り値に含める", async () => {
  const { exec, calls } = makeExec((file) => {
    if (file === "pgrep") throw Object.assign(new Error("exit 1"), { code: 1 });
    return "out\n";
  });
  const gui = createGui({ exec, home: "/h" });
  const r = await gui.runGui("echo hi");
  assert.equal(r.output, "out");
  assert.equal(r.agent_was_running, false);
  assert.equal(r.terminal_window_opened, true);
  assert.deepEqual(calls[1], { file: "/h/bin_gui/gui.sh", args: ["echo hi"] });
});

test("pressMenu は日本語で押せたら 1 回だけ実行する", async () => {
  const { exec, calls } = makeExec((file) => (file === "pgrep" ? "123" : "OK"));
  const gui = createGui({ exec, home: "/h" });
  const r = await gui.pressMenu("ファイル", "Liveセットを保存");
  assert.equal(r.pressed, true);
  const guiCalls = calls.filter((c) => c.file === "/h/bin_gui/gui.sh");
  assert.equal(guiCalls.length, 1);
  assert.match(guiCalls[0].args[0], /Liveセットを保存/);
  assert.match(guiCalls[0].args[0], /enabled of mi/);
});

test("pressMenu は日本語で見つからなければ英語を試す", async () => {
  let n = 0;
  const { exec, calls } = makeExec((file) => {
    if (file === "pgrep") return "123";
    return ++n === 1 ? "execution error: Can't get menu item" : "OK";
  });
  const gui = createGui({ exec, home: "/h" });
  const r = await gui.pressMenu("ファイル", "Liveセットを保存");
  assert.equal(r.item, "Save Live Set");
  const scripts = calls.filter((c) => c.file.endsWith("gui.sh")).map((c) => c.args[0]);
  assert.match(scripts[1], /"File"/);
  assert.match(scripts[1], /"Save Live Set"/);
});

test("pressMenu は無効項目ならエラー（英語は試さない）", async () => {
  const { exec, calls } = makeExec((file) => (file === "pgrep" ? "123" : "DISABLED"));
  const gui = createGui({ exec, home: "/h" });
  await assert.rejects(gui.pressMenu("編集", "グループ"), /無効/);
  assert.equal(calls.filter((c) => c.file.endsWith("gui.sh")).length, 1);
});

test("pressMenu は両方失敗でエラー", async () => {
  const { exec } = makeExec((file) => (file === "pgrep" ? "123" : "error"));
  await assert.rejects(createGui({ exec }).pressMenu("ファイル", "Liveセットを保存"), /押せませんでした/);
});

test("livePid は pgrep -x Live の先頭 pid、無ければ null", async () => {
  const gui = createGui({ exec: makeExec(() => "4321\n").exec });
  assert.equal(await gui.livePid(), 4321);
  const none = createGui({
    exec: makeExec(() => {
      throw new Error("exit 1");
    }).exec,
  });
  assert.equal(await none.livePid(), null);
});

test("postKeys は keypost を pid/keycode/flags で並べて gui.sh に渡す", async () => {
  const { exec, calls } = makeExec((file) => (file === "pgrep" ? "1" : ""));
  const gui = createGui({ exec, home: "/h" });
  const r = await gui.postKeys(99, [
    { keycode: 124, flags: 0x20000 },
    { keycode: 124, flags: 0x20000 },
  ]);
  assert.equal(r.posted, 2);
  const cmd = calls.find((c) => c.file === "/h/bin_gui/gui.sh").args[0];
  assert.equal(cmd.match(/keypost' 99 124 131072/g).length, 2);
});

test("postKeys は pid 無しで拒否", async () => {
  await assert.rejects(createGui({ exec: makeExec(() => "").exec }).postKeys(null, []), /見つかりません/);
});

test("dismissDialog は Esc(53) を Live の pid に送る", async () => {
  const { exec, calls } = makeExec((file) => (file === "pgrep" ? "777" : ""));
  await createGui({ exec, home: "/h" }).dismissDialog();
  const cmd = calls.find((c) => c.file === "/h/bin_gui/gui.sh").args[0];
  assert.match(cmd, /keypost' 777 53 0/);
});

test("readLiveWindows は osascript の出力を返す", async () => {
  const { exec } = makeExec((file) => (file === "pgrep" ? "1" : "win\ntext"));
  assert.equal(await createGui({ exec }).readLiveWindows(), "win\ntext");
});
