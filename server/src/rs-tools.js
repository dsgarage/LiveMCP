// Remote Script 版 LiveMCP のツール定義。
//   Remote Script（Live 内の Python）= LOM の読み書き / gui.js = Live のメニュー押下（保存・グループ化）
// 保存とグループ化は Live の Python API に無いので、GUI 経由で確定手順に従う。
"use strict";

const nodePath = require("node:path");
const nodeFs = require("node:fs");
const { z } = require("zod");

const KEY_RIGHT = 124;
const FLAG_SHIFT = 0x20000;

const defaultSleep = (ms) => new Promise((r) => setTimeout(r, ms));

const allTracksOf = (r) => (Array.isArray(r) ? r : (r && r.tracks) || []);
// 通常トラックだけ（RS は return / master も混ぜて返し、return の index は return 内の番号）
const tracksOf = (r) => allTracksOf(r).filter((t) => !t || (t.type !== "return" && t.type !== "master"));
const isGroup = (t) => !!t && (t.type === "group" || t.is_foldable === true);

// selection.read の結果から、選択中の通常トラックの index 集合を作る。
// RS の形: {tracks:[{index,type,name,selected}], selected:[{index,type,name,selected:true}]}
// （type は "track" / "return" / "master"）。番号の配列や [bool] も受ける
function selectedIndices(r) {
  const out = new Set();
  const isTrack = (e) => !e.type || e.type === "track";
  if (r && !Array.isArray(r) && Array.isArray(r.selected)) {
    for (const e of r.selected) {
      if (typeof e === "number") out.add(e);
      else if (e && isTrack(e) && typeof e.index === "number") out.add(e.index);
    }
    return out;
  }
  const list = Array.isArray(r) ? r : (r && r.tracks) || [];
  list.forEach((e, i) => {
    if (typeof e === "boolean") {
      if (e) out.add(i);
    } else if (e && isTrack(e) && (e.selected === true || e.is_part_of_selection === true)) {
      out.add(typeof e.index === "number" ? e.index : i);
    }
  });
  return out;
}

/**
 * @param {import("@modelcontextprotocol/sdk/server/mcp.js").McpServer} server
 * @param {{rs: {call: Function}, gui: object, fs?: object, sleep?: Function,
 *          pollIntervalMs?: number, saveTimeoutMs?: number, groupTimeoutMs?: number, openWaitMs?: number}} deps
 */
function registerRsTools(
  server,
  {
    rs,
    gui,
    fs = nodeFs,
    sleep = defaultSleep,
    pollIntervalMs = 300,
    saveTimeoutMs = 5000,
    groupTimeoutMs = 2000,
    openWaitMs = 1000,
  }
) {
  const ok = (result) => ({
    content: [{ type: "text", text: JSON.stringify(result, null, 2) }],
  });

  const requireConfirm = (args, what) => {
    if (args.confirm !== true) {
      throw new Error(`${what} は破壊的な操作です。実行するには confirm: true を指定してください`);
    }
  };
  const withoutConfirm = (args) => {
    const { confirm, ...rest } = args || {};
    return rest;
  };

  // RS の op をそのまま呼ぶツール
  function pass(name, op, description, inputSchema = {}, { confirm = false } = {}) {
    server.registerTool(name, { description, inputSchema }, async (args) => {
      if (confirm) requireConfirm(args || {}, name);
      return ok(await rs.call(op, withoutConfirm(args)));
    });
  }

  async function safe(fn) {
    try {
      return await fn();
    } catch (e) {
      return { error: e.message };
    }
  }

  // ---- 状態 ----

  server.registerTool(
    "live.status",
    {
      description:
        "Remote Script・画面ロック・GUI 常駐エージェントの状態と、保存できるか（セットが保存済みか）を返す",
      inputSchema: {},
    },
    async () => {
      let ping = null;
      let rsError = null;
      try {
        ping = await rs.call("ping");
      } catch (e) {
        rsError = e.message;
      }
      const screenLocked = await safe(() => gui.isScreenLocked());
      const agent = await safe(() => gui.agentRunning());
      return ok({
        remote_script: rsError ? { connected: false, error: rsError } : { connected: true, ...ping },
        screen_locked: screenLocked,
        gui_agent_running: agent,
        can_save: !!(ping && ping.file_path),
      });
    }
  );

  server.registerTool(
    "live.set.read",
    {
      description: "セットの概要を読む。トラック（type に group と group_index）・シーン・テンポ・file_path",
      inputSchema: { detail: z.enum(["tracks", "full"]).optional().describe("full でデバイス等も含める") },
    },
    async (args) => {
      const state = await rs.call("state");
      const tracks = await rs.call("tracks.list", args && args.detail === "full" ? { detail: "full" } : {});
      return ok({ ...(state && typeof state === "object" ? state : { state }), tracks: allTracksOf(tracks) });
    }
  );

  // ---- 保存（確定手順）----

  server.registerTool(
    "live.set.save",
    {
      description:
        "セットを保存する（ファイル > Liveセットを保存 を押す）。保存済みのセットだけが対象。" +
        "プロジェクトフォルダ外の .als なら Ableton Project Info/ を作る（create_project_marker:false で拒否）。" +
        "変更が無いと Live は書き込まないため unchanged:true で返ることがある",
      inputSchema: {
        create_project_marker: z
          .boolean()
          .optional()
          .describe("Ableton Project Info/ が無いとき作成してよいか（既定 true）"),
      },
    },
    async (args) => {
      const allowMarker = !args || args.create_project_marker !== false;
      const state = await rs.call("state");
      const filePath = state && state.file_path;
      if (!filePath) {
        throw new Error(
          "セットが未保存（file_path が空）のため保存できません。先に Live で名前を付けて保存してください"
        );
      }

      let createdMarker = false;
      const marker = nodePath.join(nodePath.dirname(filePath), "Ableton Project Info");
      if (!fs.existsSync(marker)) {
        if (!allowMarker) {
          throw new Error(
            `${marker} がありません。Live が「プロジェクトフォルダーの外」ダイアログを出して保存されません。` +
              "create_project_marker を true にすると作成します"
          );
        }
        fs.mkdirSync(marker, { recursive: true });
        createdMarker = true;
      }

      const before = fs.statSync(filePath);
      const markerNote = createdMarker ? { created_project_marker: true } : {};

      const existing = await rs.call("dialog.read");
      if (existing && existing.open_dialog_count > 0) {
        return ok({
          saved: false,
          dialog: existing,
          ...markerNote,
          note: "既に Live のダイアログが開いています。live.dialog.press か live.dialog.dismiss で閉じてから再実行してください",
        });
      }

      await gui.pressMenu("ファイル", "Liveセットを保存");

      const polls = Math.max(1, Math.ceil(saveTimeoutMs / pollIntervalMs));
      for (let i = 0; i < polls; i++) {
        await sleep(pollIntervalMs);
        let dlg = null;
        try {
          dlg = await rs.call("dialog.read");
        } catch {
          // ダイアログ中は読めないことがある。mtime の確認は続ける
        }
        if (dlg && dlg.open_dialog_count > 0) {
          return ok({ saved: false, dialog: dlg, ...markerNote });
        }
        let after = null;
        try {
          after = fs.statSync(filePath);
        } catch {
          // 一時的に読めなければ次の周回で
        }
        if (after && (after.mtimeMs !== before.mtimeMs || after.size !== before.size)) {
          return ok({
            saved: true,
            path: filePath,
            mtime_before: before.mtimeMs,
            mtime_after: after.mtimeMs,
            size_before: before.size,
            size_after: after.size,
            ...markerNote,
          });
        }
      }

      const screenLocked = await safe(() => gui.isScreenLocked());
      const windows = await safe(() => gui.readLiveWindows());
      return ok({
        saved: false,
        unchanged: true,
        note: "変更が無く書き込まれなかった可能性があります（メニュー押下が効いていない場合もあります。screen_locked と windows を確認してください）",
        screen_locked: screenLocked,
        windows,
        ...markerNote,
      });
    }
  );

  server.registerTool(
    "live.set.open",
    {
      description:
        "セット(.als)を Live で開く。ダイアログが出た場合は文言とボタン数を返す（押すのは live.dialog.press）",
      inputSchema: { path: z.string().describe(".als の絶対パス") },
    },
    async (args) => {
      await gui.openSet(args.path);
      await sleep(openWaitMs);
      const dialog = await safe(() => rs.call("dialog.read"));
      const hasDialog = dialog && dialog.open_dialog_count > 0;
      return ok({ opened: true, path: args.path, dialog: hasDialog ? dialog : null });
    }
  );

  // ---- ダイアログ ----

  server.registerTool(
    "live.dialog.read",
    { description: "Live 自身のダイアログの有無・文言・ボタン数を読む", inputSchema: {} },
    async () => ok(await rs.call("dialog.read"))
  );
  server.registerTool(
    "live.dialog.press",
    {
      description: "Live のダイアログのボタンを index で押す",
      inputSchema: { index: z.number().int().min(0).describe("ボタン番号（0 始まり）") },
    },
    async (args) => ok(await rs.call("dialog.press", { index: args.index }))
  );
  server.registerTool(
    "live.dialog.dismiss",
    { description: "Live のダイアログを Esc で閉じる（keypost）", inputSchema: {} },
    async () => ok(await gui.dismissDialog())
  );

  // ---- トラック ----

  pass("live.track.list", "tracks.list", "トラック一覧（type・group_index・mute/solo/arm・デバイス名）");
  pass(
    "live.track.create",
    "track.create",
    "トラックを作る",
    {
      type: z.enum(["midi", "audio", "return"]).describe("トラック種別"),
      index: z.number().int().optional().describe("挿入位置。省略は末尾"),
      name: z.string().optional(),
      color_index: z.number().int().optional(),
    }
  );
  pass(
    "live.track.set",
    "track.set",
    "トラックの名前・色・mute/solo/arm・volume/pan/sends を設定する",
    {
      index: z.number().int().min(0),
      name: z.string().optional(),
      color_index: z.number().int().optional(),
      mute: z.boolean().optional(),
      solo: z.boolean().optional(),
      arm: z.boolean().optional(),
      volume: z.number().optional(),
      pan: z.number().optional(),
      sends: z.array(z.number()).optional(),
    }
  );
  pass("live.track.select", "track.select", "トラックを選択する", { index: z.number().int().min(0) });
  pass(
    "live.track.delete",
    "track.delete",
    "トラックを削除する（破壊的。confirm: true 必須）",
    { index: z.number().int().min(0), confirm: z.boolean().optional().describe("true を指定して実行") },
    { confirm: true }
  );

  server.registerTool(
    "live.track.group",
    {
      description:
        "隣接したトラックを Group トラックにまとめる（選択を広げて 編集 > グループ を押す）。" +
        "非隣接のトラックは .als 経路の live.set.group_tracks を使う",
      inputSchema: {
        indices: z.array(z.number().int().min(0)).min(1).describe("対象トラック番号（隣接）"),
        name: z.string().describe("グループ名"),
      },
    },
    async (args) => {
      const indices = [...new Set(args.indices)].sort((a, b) => a - b);
      for (let i = 1; i < indices.length; i++) {
        if (indices[i] !== indices[i - 1] + 1) {
          throw new Error(
            `トラック ${indices.join(", ")} は隣接していません。GUI でのグループ化は隣接トラックだけです。` +
              "非隣接のまとめ方は live.set.group_tracks（.als 経路）を使ってください"
          );
        }
      }
      const first = indices[0];
      const n = indices.length;

      const beforeTracks = tracksOf(await rs.call("tracks.list"));
      await rs.call("track.select", { index: first });

      if (n > 1) {
        const pid = await gui.livePid();
        if (!pid) throw new Error("Live のプロセスが見つかりません（選択を広げられません）");
        const keys = Array.from({ length: n - 1 }, () => ({ keycode: KEY_RIGHT, flags: FLAG_SHIFT }));
        await gui.postKeys(pid, keys);
      }

      const sel = selectedIndices(await rs.call("selection.read"));
      if (!indices.every((i) => sel.has(i))) {
        const screenLocked = await safe(() => gui.isScreenLocked());
        throw new Error(
          `選択を広げられませんでした（screen_locked=${JSON.stringify(screenLocked)}）。` +
            "グループ化は実行していません（何も変更していません）"
        );
      }

      await gui.pressMenu("編集", "グループ");

      const polls = Math.max(1, Math.ceil(groupTimeoutMs / pollIntervalMs));
      let groupIndex = -1;
      for (let i = 0; i < polls && groupIndex < 0; i++) {
        await sleep(pollIntervalMs);
        const after = tracksOf(await rs.call("tracks.list"));
        if (after.length > beforeTracks.length) {
          for (let k = 0; k < after.length; k++) {
            if (isGroup(after[k]) && !isGroup(beforeTracks[k])) {
              groupIndex = typeof after[k].index === "number" ? after[k].index : k;
              break;
            }
          }
        }
      }
      if (groupIndex < 0) {
        throw new Error(
          "グループトラックの作成を確認できませんでした。Live の画面とダイアログ（live.dialog.read）を確認してください"
        );
      }

      await rs.call("track.set", { index: groupIndex, name: args.name });
      return ok({ grouped: true, group_index: groupIndex, name: args.name, indices });
    }
  );

  // ---- ブラウザ・デバイス ----

  pass(
    "live.browser.search",
    "browser.search",
    "Live ブラウザを検索する（読み込める項目だけ返す）",
    {
      query: z.string(),
      roots: z.array(z.string()).optional(),
      max_results: z.number().int().min(1).optional(),
      max_depth: z.number().int().min(1).optional(),
    }
  );
  pass(
    "live.browser.load",
    "browser.load",
    "ブラウザの項目をトラックに読み込む（uri か name）",
    {
      uri: z.string().optional(),
      name: z.string().optional(),
      track_index: z.number().int().min(0),
    }
  );
  pass("live.device.list", "device.list", "トラックのデバイス一覧", { track: z.number().int().min(0) });
  pass("live.device.params", "device.params", "デバイスのパラメータ一覧", {
    track: z.number().int().min(0),
    device: z.number().int().min(0),
  });
  pass("live.device.set_param", "device.set_param", "デバイスのパラメータを設定する", {
    track: z.number().int().min(0),
    device: z.number().int().min(0),
    param: z.union([z.number().int().min(0), z.string()]).describe("パラメータ番号または名前"),
    value: z.number(),
  });
  pass(
    "live.device.delete",
    "device.delete",
    "デバイスを削除する（破壊的。confirm: true 必須）",
    {
      track: z.number().int().min(0),
      device: z.number().int().min(0),
      confirm: z.boolean().optional().describe("true を指定して実行"),
    },
    { confirm: true }
  );

  // ---- クリップ・シーン・トランスポート ----

  const loose = z.record(z.string(), z.any()).optional();
  const clipPos = { track: z.number().int().min(0), slot: z.number().int().min(0) };

  pass("live.clip.create_midi", "clip.create_midi", "MIDI クリップを作る", {
    ...clipPos,
    length: z.number().positive().describe("拍数"),
  });
  pass("live.clip.get_notes", "clip.get_notes", "クリップのノートを読む", clipPos);
  pass("live.clip.set_notes", "clip.set_notes", "クリップのノートを書く", {
    ...clipPos,
    notes: z.array(z.record(z.string(), z.any())).describe("{pitch,start_time,duration,velocity,...}"),
    replace: z.boolean().optional(),
  });
  pass("live.clip.set", "clip.set", "クリップの名前・色・ループを設定する", {
    ...clipPos,
    name: z.string().optional(),
    color_index: z.number().int().optional(),
    loop_start: z.number().optional(),
    loop_end: z.number().optional(),
    looping: z.boolean().optional(),
  });
  pass(
    "live.clip.delete",
    "clip.delete",
    "クリップを削除する（破壊的。confirm: true 必須）",
    { ...clipPos, confirm: z.boolean().optional().describe("true を指定して実行") },
    { confirm: true }
  );
  pass("live.clip.fire", "clip.fire", "クリップを再生する", clipPos);
  pass("live.clip.stop", "clip.stop", "クリップを停止する", clipPos);

  pass("live.scene.create", "scene.create", "シーンを作る", {
    index: z.number().int().optional(),
    name: z.string().optional(),
  });
  pass(
    "live.scene.delete",
    "scene.delete",
    "シーンを削除する（破壊的。confirm: true 必須）",
    { index: z.number().int().min(0), confirm: z.boolean().optional().describe("true を指定して実行") },
    { confirm: true }
  );
  pass("live.scene.fire", "scene.fire", "シーンを再生する", { index: z.number().int().min(0) });
  pass("live.scene.set", "scene.set", "シーンの名前などを設定する", {
    index: z.number().int().min(0),
    name: z.string().optional(),
  });

  pass("live.transport.play", "transport.play", "再生する");
  pass("live.transport.stop", "transport.stop", "停止する");
  pass("live.transport.tempo", "transport.tempo", "テンポを読む/設定する", { tempo: z.number().optional() });
  pass("live.transport.metronome", "transport.metronome", "メトロノームを読む/設定する", {
    enabled: z.boolean().optional(),
  });
  pass("live.transport.record", "transport.record", "録音を読む/設定する", { enabled: z.boolean().optional() });
  pass("live.transport.current_song_time", "transport.current_song_time", "現在位置（拍）を読む/設定する", {
    time: z.number().optional(),
  });

  // ---- 複数操作・Undo ----

  server.registerTool(
    "live.batch",
    {
      description: "複数の op を 1 リクエストで実行する。undo_group:true なら Undo 1 手にまとまる",
      inputSchema: {
        ops: z.array(z.object({ op: z.string(), args: loose })).min(1),
        undo_group: z.boolean().optional(),
      },
    },
    async (args) => ok(await rs.call("batch", { ops: args.ops, undo_group: args.undo_group !== false }))
  );

  pass("live.undo", "undo", "Undo する");
  pass("live.redo", "redo", "Redo する");
  pass("live.message", "message", "Live のステータスバーにメッセージを出す", { text: z.string() });

  // ---- 調査用 ----

  pass("live.api.dir", "dir", "LOM オブジェクトのメンバー一覧（調査用）", {
    path: z.string().describe('例: "song.tracks[2]"'),
    include_private: z.boolean().optional(),
  });
  pass("live.api.get", "get", "LOM のプロパティを読む（調査用）", {
    path: z.string(),
    prop: z.string(),
  });
  pass("live.api.set", "set", "LOM のプロパティを書く（調査用）", {
    path: z.string(),
    prop: z.string(),
    value: z.any(),
  });
  pass("live.api.call", "call", "LOM のメソッドを呼ぶ（調査用）", {
    path: z.string(),
    method: z.string(),
    args: z.array(z.any()).optional(),
  });
  pass("live.rs.reload", "reload", "Remote Script の ops を再読み込みする（開発用）");
}

module.exports = { registerRsTools, selectedIndices, KEY_RIGHT, FLAG_SHIFT };
