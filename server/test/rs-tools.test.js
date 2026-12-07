"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const nodePath = require("node:path");
const { registerRsTools, selectedIndices } = require("../src/rs-tools");

function fakeServer() {
  const tools = {};
  return {
    tools,
    registerTool(name, def, handler) {
      tools[name] = { def, handler };
    },
  };
}
const parse = (r) => JSON.parse(r.content[0].text);

// rsHandlers: op -> (args, calls) の戻り値 or 関数。呼び出しは calls に記録
function setup({ rsHandlers = {}, guiOver = {}, fsOver = {}, opts = {} } = {}) {
  const server = fakeServer();
  const rsCalls = [];
  const rs = {
    async call(op, args = {}) {
      rsCalls.push({ op, args });
      const h = rsHandlers[op];
      if (h === undefined) throw new Error(`未設定の op: ${op}`);
      return typeof h === "function" ? h(args, rsCalls) : h;
    },
  };
  const guiCalls = [];
  const gui = {
    isScreenLocked: async () => false,
    agentRunning: async () => true,
    pressMenu: async (m, i) => (guiCalls.push(["pressMenu", m, i]), { pressed: true }),
    livePid: async () => 4242,
    postKeys: async (pid, keys) => (guiCalls.push(["postKeys", pid, keys]), { posted: keys.length }),
    dismissDialog: async () => (guiCalls.push(["dismiss"]), { posted: 1 }),
    readLiveWindows: async () => "windows-text",
    openSet: async (p) => (guiCalls.push(["openSet", p]), ""),
    ...guiOver,
  };
  const fs = {
    existsSync: () => true,
    mkdirSync: () => {},
    statSync: () => ({ mtimeMs: 1000, size: 100 }),
    ...fsOver,
  };
  registerRsTools(server, { rs, gui, fs, sleep: async () => {}, ...opts });
  const run = async (name, args = {}) => parse(await server.tools[name].handler(args));
  return { server, run, rsCalls, guiCalls };
}

const SAVED = { file_path: "/p/Proj/set.als" };

// ---- live.set.save ----

test("save: file_path が空なら拒否", async () => {
  const { run, guiCalls } = setup({ rsHandlers: { state: { file_path: "" } } });
  await assert.rejects(run("live.set.save"), /未保存/);
  assert.equal(guiCalls.length, 0);
});

test("save: Ableton Project Info が無ければ作成し created_project_marker を返す", async () => {
  const made = [];
  let stat = 0;
  const { run } = setup({
    rsHandlers: { state: SAVED, "dialog.read": { open_dialog_count: 0 } },
    fsOver: {
      existsSync: () => false,
      mkdirSync: (p) => made.push(p),
      statSync: () => (stat++ === 0 ? { mtimeMs: 1, size: 1 } : { mtimeMs: 2, size: 2 }),
    },
  });
  const r = await run("live.set.save");
  assert.deepEqual(made, [nodePath.join("/p/Proj", "Ableton Project Info")]);
  assert.equal(r.created_project_marker, true);
  assert.equal(r.saved, true);
});

test("save: create_project_marker:false でマーカーが無ければ拒否し、何も押さない", async () => {
  const { run, guiCalls } = setup({
    rsHandlers: { state: SAVED },
    fsOver: { existsSync: () => false },
  });
  await assert.rejects(run("live.set.save", { create_project_marker: false }), /Ableton Project Info/);
  assert.equal(guiCalls.length, 0);
});

test("save: 既存ダイアログがあれば押さずに即返す", async () => {
  const dialog = { open_dialog_count: 1, message: "プロジェクトフォルダーの外", button_count: 2 };
  const { run, guiCalls } = setup({ rsHandlers: { state: SAVED, "dialog.read": dialog } });
  const r = await run("live.set.save");
  assert.equal(r.saved, false);
  assert.deepEqual(r.dialog, dialog);
  assert.equal(guiCalls.length, 0);
});

test("save: mtime が変われば saved:true と前後の値", async () => {
  let stat = 0;
  const { run, guiCalls } = setup({
    rsHandlers: { state: SAVED, "dialog.read": { open_dialog_count: 0 } },
    fsOver: { statSync: () => (stat++ === 0 ? { mtimeMs: 10, size: 101 } : { mtimeMs: 20, size: 115 }) },
  });
  const r = await run("live.set.save");
  assert.deepEqual(guiCalls[0], ["pressMenu", "ファイル", "Liveセットを保存"]);
  assert.equal(r.saved, true);
  assert.equal(r.path, SAVED.file_path);
  assert.equal(r.mtime_before, 10);
  assert.equal(r.mtime_after, 20);
  assert.equal(r.size_before, 101);
  assert.equal(r.size_after, 115);
});

test("save: size だけ変わっても saved:true", async () => {
  let stat = 0;
  const { run } = setup({
    rsHandlers: { state: SAVED, "dialog.read": { open_dialog_count: 0 } },
    fsOver: { statSync: () => (stat++ === 0 ? { mtimeMs: 10, size: 1 } : { mtimeMs: 10, size: 2 }) },
  });
  assert.equal((await run("live.set.save")).saved, true);
});

test("save: ポーリング中にダイアログが出たら saved:false と dialog", async () => {
  let reads = 0;
  const dialog = { open_dialog_count: 1, message: "外です", button_count: 3 };
  const { run } = setup({
    rsHandlers: { state: SAVED, "dialog.read": () => (reads++ === 0 ? { open_dialog_count: 0 } : dialog) },
  });
  const r = await run("live.set.save");
  assert.equal(r.saved, false);
  assert.deepEqual(r.dialog, dialog);
  assert.equal(r.unchanged, undefined);
});

test("save: タイムアウトは unchanged:true に screen_locked と windows を添える", async () => {
  const { run } = setup({
    rsHandlers: { state: SAVED, "dialog.read": { open_dialog_count: 0 } },
    guiOver: { isScreenLocked: async () => true },
  });
  const r = await run("live.set.save");
  assert.equal(r.saved, false);
  assert.equal(r.unchanged, true);
  assert.equal(r.screen_locked, true);
  assert.equal(r.windows, "windows-text");
});

test("save: ポーリングは saveTimeoutMs / pollIntervalMs 回で終わる", async () => {
  let reads = 0;
  const { run } = setup({
    rsHandlers: {
      state: SAVED,
      "dialog.read": () => (reads++, { open_dialog_count: 0 }),
    },
    opts: { saveTimeoutMs: 5000, pollIntervalMs: 300 },
  });
  await run("live.set.save");
  assert.equal(reads, 1 + Math.ceil(5000 / 300)); // 事前確認 1 回 + ポーリング
});

// ---- live.track.group ----

const T = (type) => ({ type });
const before = [T("midi"), T("midi"), T("audio")];
const afterGrouped = [T("group"), T("midi"), T("midi"), T("audio")];

test("group: 非隣接はエラーで .als 経路を案内し、何も呼ばない", async () => {
  const { run, rsCalls, guiCalls } = setup();
  await assert.rejects(run("live.track.group", { indices: [0, 2], name: "G" }), /live\.set\.group_tracks/);
  assert.equal(rsCalls.length, 0);
  assert.equal(guiCalls.length, 0);
});

test("group: 選択が広がらなければメニューを押さず中断", async () => {
  const { run, guiCalls, rsCalls } = setup({
    rsHandlers: {
      "tracks.list": before,
      "track.select": {},
      "selection.read": [true, false, false],
    },
    guiOver: { isScreenLocked: async () => true },
  });
  await assert.rejects(run("live.track.group", { indices: [0, 1], name: "G" }), /選択を広げられませんでした.*screen_locked=true/);
  assert.equal(guiCalls.filter((c) => c[0] === "pressMenu").length, 0);
  assert.equal(rsCalls.filter((c) => c.op === "track.set").length, 0);
});

test("group: 成功時は shift+→ を n-1 回送り、グループを押し、名前を設定する", async () => {
  let lists = 0;
  const { run, guiCalls, rsCalls } = setup({
    rsHandlers: {
      "tracks.list": () => (lists++ === 0 ? before : afterGrouped),
      "track.select": {},
      "selection.read": [true, true, false],
      "track.set": {},
    },
  });
  const r = await run("live.track.group", { indices: [1, 0], name: "Drums" });
  assert.deepEqual(rsCalls.find((c) => c.op === "track.select").args, { index: 0 });
  const post = guiCalls.find((c) => c[0] === "postKeys");
  assert.equal(post[1], 4242);
  assert.deepEqual(post[2], [{ keycode: 124, flags: 0x20000 }]);
  assert.deepEqual(guiCalls.find((c) => c[0] === "pressMenu"), ["pressMenu", "編集", "グループ"]);
  assert.deepEqual(rsCalls.find((c) => c.op === "track.set").args, { index: 0, name: "Drums" });
  assert.deepEqual(r, { grouped: true, group_index: 0, name: "Drums", indices: [0, 1] });
});

test("group: 1 本ならキー送信なしでグループ化", async () => {
  let lists = 0;
  const { run, guiCalls } = setup({
    rsHandlers: {
      "tracks.list": () => (lists++ === 0 ? before : afterGrouped),
      "track.select": {},
      "selection.read": [true, false, false],
      "track.set": {},
    },
  });
  await run("live.track.group", { indices: [0], name: "G" });
  assert.equal(guiCalls.filter((c) => c[0] === "postKeys").length, 0);
  assert.equal(guiCalls.filter((c) => c[0] === "pressMenu").length, 1);
});

test("group: 新しいグループが現れなければエラー（名前は付けない）", async () => {
  const { run, rsCalls } = setup({
    rsHandlers: {
      "tracks.list": before,
      "track.select": {},
      "selection.read": [true, true, false],
      "track.set": {},
    },
  });
  await assert.rejects(run("live.track.group", { indices: [0, 1], name: "G" }), /確認できませんでした/);
  assert.equal(rsCalls.filter((c) => c.op === "track.set").length, 0);
});

test("selectedIndices は複数の形を受ける", () => {
  assert.deepEqual([...selectedIndices([true, false, true])], [0, 2]);
  assert.deepEqual([...selectedIndices([{ index: 3, selected: true }, { index: 4, selected: false }])], [3]);
  assert.deepEqual([...selectedIndices({ selected: [1, 2] })], [1, 2]);
  assert.deepEqual([...selectedIndices({ tracks: [{ is_part_of_selection: true }] })], [0]);
});

// ---- 破壊的ツールの confirm ----

for (const [name, args] of [
  ["live.track.delete", { index: 0 }],
  ["live.device.delete", { track: 0, device: 0 }],
  ["live.clip.delete", { track: 0, slot: 0 }],
  ["live.scene.delete", { index: 0 }],
]) {
  test(`${name}: confirm 無しは拒否し RS を呼ばない`, async () => {
    const { run, rsCalls } = setup();
    await assert.rejects(run(name, args), /confirm: true/);
    await assert.rejects(run(name, { ...args, confirm: false }), /confirm: true/);
    assert.equal(rsCalls.length, 0);
  });
}

test("track.delete: confirm:true なら RS に confirm を除いて渡す", async () => {
  const { run, rsCalls } = setup({ rsHandlers: { "track.delete": { deleted: true } } });
  assert.deepEqual(await run("live.track.delete", { index: 2, confirm: true }), { deleted: true });
  assert.deepEqual(rsCalls[0], { op: "track.delete", args: { index: 2 } });
});

// ---- その他 ----

test("素通しツールは op と引数をそのまま渡す", async () => {
  const { run, rsCalls } = setup({ rsHandlers: { "track.set": { ok: 1 } } });
  await run("live.track.set", { index: 1, name: "A" });
  assert.deepEqual(rsCalls[0], { op: "track.set", args: { index: 1, name: "A" } });
});

test("batch は ops と undo_group を 1 リクエストで渡す", async () => {
  const { run, rsCalls } = setup({ rsHandlers: { batch: [] } });
  await run("live.batch", { ops: [{ op: "track.create", args: { type: "midi" } }] });
  assert.equal(rsCalls.length, 1);
  assert.equal(rsCalls[0].op, "batch");
  assert.equal(rsCalls[0].args.undo_group, true);
});

test("status は RS 未接続でもエラーにせず状態を返す", async () => {
  const { run } = setup({ rsHandlers: {} });
  const r = await run("live.status");
  assert.equal(r.remote_script.connected, false);
  assert.equal(r.can_save, false);
  assert.equal(r.screen_locked, false);
  assert.equal(r.gui_agent_running, true);
});

test("status は ping の file_path で can_save を返す", async () => {
  const { run } = setup({ rsHandlers: { ping: { version: "1", file_path: "/a.als" } } });
  const r = await run("live.status");
  assert.equal(r.remote_script.connected, true);
  assert.equal(r.can_save, true);
});

test("set.open はダイアログがあれば文言を返す", async () => {
  const dialog = { open_dialog_count: 1, message: "保存しますか", button_count: 3 };
  const { run, guiCalls } = setup({ rsHandlers: { "dialog.read": dialog } });
  const r = await run("live.set.open", { path: "/a.als" });
  assert.deepEqual(guiCalls[0], ["openSet", "/a.als"]);
  assert.deepEqual(r.dialog, dialog);
});

test("dialog.dismiss は gui.dismissDialog を呼ぶ", async () => {
  const { run, guiCalls } = setup();
  await run("live.dialog.dismiss");
  assert.deepEqual(guiCalls[0], ["dismiss"]);
});
