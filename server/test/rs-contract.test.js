"use strict";

// Remote Script(feature/25-rs-core)の実際の戻り値の形を固定した契約テスト。
// tracks.list は {"tracks":[...]} で、通常トラックの後に return / master も混ざる。
// selection.read の selected は辞書の配列。

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { registerRsTools } = require("../src/rs-tools");

const TRACKS_LIST = {
  tracks: [
    { index: 0, name: "Kick", type: "midi", is_grouped: false, group_index: null },
    { index: 1, name: "Snare", type: "midi", is_grouped: false, group_index: null },
    { index: 2, name: "Bass", type: "audio", is_grouped: false, group_index: null },
    { index: 0, name: "A-Reverb", type: "return", is_grouped: false, group_index: null },
    { index: 0, name: "Master", type: "master", is_grouped: false, group_index: null },
  ],
};
const TRACKS_AFTER_GROUP = {
  tracks: [
    { index: 0, name: "Group", type: "group", is_grouped: false, group_index: null },
    { index: 1, name: "Kick", type: "midi", is_grouped: true, group_index: 0 },
    { index: 2, name: "Snare", type: "midi", is_grouped: true, group_index: 0 },
    { index: 3, name: "Bass", type: "audio", is_grouped: false, group_index: null },
    { index: 0, name: "A-Reverb", type: "return", is_grouped: false, group_index: null },
    { index: 0, name: "Master", type: "master", is_grouped: false, group_index: null },
  ],
};
const sel = (kick, snare) => {
  const items = [
    { index: 0, type: "track", name: "Kick", selected: kick },
    { index: 1, type: "track", name: "Snare", selected: snare },
    { index: 2, type: "track", name: "Bass", selected: false },
    { index: 0, type: "return", name: "A-Reverb", selected: false },
    { index: 0, type: "master", name: "Master", selected: false },
  ];
  return { tracks: items, selected: items.filter((i) => i.selected) };
};

function setup(rsHandlers) {
  const tools = {};
  const server = { registerTool: (n, d, h) => (tools[n] = h) };
  const rsCalls = [];
  const rs = {
    async call(op, args = {}) {
      rsCalls.push({ op, args });
      const h = rsHandlers[op];
      if (h === undefined) throw new Error(`未設定の op: ${op}`);
      return typeof h === "function" ? h(args) : h;
    },
  };
  const guiCalls = [];
  const gui = {
    isScreenLocked: async () => false,
    pressMenu: async (m, i) => (guiCalls.push(["pressMenu", m, i]), {}),
    livePid: async () => 1,
    postKeys: async () => ({}),
  };
  registerRsTools(server, { rs, gui, sleep: async () => {} });
  return { run: async (n, a = {}) => JSON.parse((await tools[n](a)).content[0].text), rsCalls, guiCalls };
}

test("契約: 隣接 2 本のグループ化が return/master 混在・selected 辞書配列で成功まで進む", async () => {
  let lists = 0;
  const { run, rsCalls, guiCalls } = setup({
    "tracks.list": () => (lists++ === 0 ? TRACKS_LIST : TRACKS_AFTER_GROUP),
    "track.select": { selected: "Kick" },
    "selection.read": sel(true, true),
    "track.set": { index: 0, type: "track", changed: ["name"] },
  });
  const r = await run("live.track.group", { indices: [0, 1], name: "Drums" });
  assert.deepEqual(r, { grouped: true, group_index: 0, name: "Drums", indices: [0, 1] });
  assert.deepEqual(guiCalls[0], ["pressMenu", "編集", "グループ"]);
  assert.deepEqual(rsCalls.find((c) => c.op === "track.set").args, { index: 0, name: "Drums" });
});

test("契約: 選択が 1 本しか取れなければ中断する(辞書配列でも判定できる)", async () => {
  const { run, guiCalls } = setup({
    "tracks.list": TRACKS_LIST,
    "track.select": {},
    "selection.read": sel(true, false),
  });
  await assert.rejects(run("live.track.group", { indices: [0, 1], name: "D" }), /選択を広げられませんでした/);
  assert.equal(guiCalls.length, 0);
});

test("契約: return の index 0 を通常トラック 0 の選択と取り違えない", async () => {
  const items = [
    { index: 0, type: "track", name: "Kick", selected: false },
    { index: 1, type: "track", name: "Snare", selected: true },
    { index: 0, type: "return", name: "A-Reverb", selected: true },
  ];
  const { run } = setup({
    "tracks.list": TRACKS_LIST,
    "track.select": {},
    "selection.read": { tracks: items, selected: items.filter((i) => i.selected) },
  });
  await assert.rejects(run("live.track.group", { indices: [0, 1], name: "D" }), /選択を広げられませんでした/);
});

test("契約: live.set.read は全トラックを返し、通常トラックの index がずれない", async () => {
  const { run } = setup({ state: { file_path: "/a.als", tempo: 120 }, "tracks.list": TRACKS_LIST });
  const r = await run("live.set.read");
  assert.equal(r.tracks.length, 5);
  const regular = r.tracks.filter((t) => t.type !== "return" && t.type !== "master");
  assert.deepEqual(regular.map((t) => [t.index, t.name]), [[0, "Kick"], [1, "Snare"], [2, "Bass"]]);
  assert.equal(r.file_path, "/a.als");
});

test("契約: transport.tempo は {tempo}、metronome/record は {enabled} で RS に届く", async () => {
  const { run, rsCalls } = setup({
    "transport.tempo": {},
    "transport.metronome": {},
    "transport.record": {},
    "transport.current_song_time": {},
  });
  await run("live.transport.tempo", { tempo: 128 });
  await run("live.transport.metronome", { enabled: true });
  await run("live.transport.record", { enabled: false });
  await run("live.transport.current_song_time", { time: 4 });
  assert.deepEqual(rsCalls.map((c) => c.args), [{ tempo: 128 }, { enabled: true }, { enabled: false }, { time: 4 }]);
});
