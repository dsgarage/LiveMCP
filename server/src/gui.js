// GUI 操作（Pro の常駐エージェント ~/bin_gui/gui.sh 経由）。
// 保存・グループ化は Live の Python API に無いため、AX でメニュー項目を直接押す。
// 新しい Terminal 窓を増やさないよう、GUI 工程は必ず gui.sh を通す。
// テストでは exec（(file, args) => Promise<{stdout}>）を差し替える。
"use strict";

const os = require("node:os");
const path = require("node:path");
const { execFile } = require("node:child_process");

// メニュー名は日本語/英語の両方を持つ（日本語で見つからなければ英語を試す）
const MENUS = {
  ファイル: { en: "File", items: { Liveセットを保存: "Save Live Set" } },
  編集: { en: "Edit", items: { グループ: "Group", グループ解除: "Ungroup" } },
};

const KEY_ESC = 53;

function defaultExec(file, args) {
  return new Promise((resolve, reject) => {
    execFile(file, args, { timeout: 40000, maxBuffer: 4 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err) {
        err.stdout = stdout;
        err.stderr = stderr;
        return reject(err);
      }
      resolve({ stdout: String(stdout), stderr: String(stderr) });
    });
  });
}

// bash のシングルクォート文字列にする
function shq(s) {
  return "'" + String(s).replace(/'/g, "'\\''") + "'";
}

// AppleScript の文字列リテラルにする
function asq(s) {
  return '"' + String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
}

function createGui({ exec = defaultExec, home = os.homedir() } = {}) {
  const guiSh = path.join(home, "bin_gui", "gui.sh");
  const keypost = path.join(home, "bin_gui", "keypost");

  async function isScreenLocked() {
    const { stdout } = await exec("ioreg", ["-n", "Root", "-d1", "-a"]);
    const m = /<key>CGSSessionScreenIsLocked<\/key>\s*<(true|false)\s*\/>/.exec(stdout);
    return m ? m[1] === "true" : false;
  }

  async function agentRunning() {
    try {
      const { stdout } = await exec("pgrep", ["-f", "bin_gui/agent.sh"]);
      return stdout.trim().length > 0;
    } catch {
      return false; // pgrep は該当なしで終了コード 1
    }
  }

  // gui.sh は常駐エージェントが居なければ Terminal 窓を開いて起動する。
  // それが分かるよう、実行前の稼働状況を戻り値に含める
  async function runGui(bashCmd) {
    const wasRunning = await agentRunning();
    const { stdout } = await exec(guiSh, [bashCmd]);
    return {
      output: stdout.trim(),
      agent_was_running: wasRunning,
      terminal_window_opened: !wasRunning,
    };
  }

  function menuScript(menuTitle, itemTitle) {
    return [
      'tell application "System Events" to tell process "Live"',
      `set mi to menu item ${asq(itemTitle)} of menu 1 of menu bar item ${asq(menuTitle)} of menu bar 1`,
      'if not (enabled of mi) then return "DISABLED"',
      "click mi",
      'return "OK"',
      "end tell",
    ].join("\n");
  }

  // 先に enabled を読み、無効ならエラー。日本語で見つからなければ英語を試す
  async function pressMenu(menuTitle, itemTitle) {
    const candidates = [[menuTitle, itemTitle]];
    const def = MENUS[menuTitle];
    if (def && def.items[itemTitle]) candidates.push([def.en, def.items[itemTitle]]);

    const errors = [];
    for (const [m, i] of candidates) {
      const r = await runGui(`osascript -e ${shq(menuScript(m, i))} 2>&1`);
      const out = r.output;
      if (/^OK\b/m.test(out)) return { pressed: true, menu: m, item: i, ...r };
      if (/^DISABLED\b/m.test(out)) {
        throw new Error(`メニュー項目が無効です: ${m} > ${i}（Live の状態で押せない項目です）`);
      }
      errors.push(`${m} > ${i}: ${out || "(出力なし)"}`);
    }
    throw new Error(`メニュー項目を押せませんでした。${errors.join(" / ")}`);
  }

  async function livePid() {
    try {
      const { stdout } = await exec("pgrep", ["-x", "Live"]);
      const pid = parseInt(stdout.trim().split(/\s+/)[0], 10);
      return Number.isFinite(pid) ? pid : null;
    } catch {
      return null;
    }
  }

  async function postKeys(pid, keys) {
    if (!pid) throw new Error("Live のプロセスが見つかりません");
    const cmd = keys
      .map((k) => `${shq(keypost)} ${Number(pid)} ${Number(k.keycode)} ${Number(k.flags || 0)}`)
      .join(" && ");
    const r = await runGui(cmd + " 2>&1");
    return { posted: keys.length, ...r };
  }

  async function dismissDialog() {
    const pid = await livePid();
    return postKeys(pid, [{ keycode: KEY_ESC, flags: 0 }]);
  }

  async function readLiveWindows() {
    const script = [
      'tell application "System Events" to tell process "Live"',
      "set w to {name, size} of every window",
      "set t to {}",
      "try",
      "set t to value of every static text of window 1",
      "end try",
      "return (w as text) & linefeed & (t as text)",
      "end tell",
    ].join("\n");
    const r = await runGui(`osascript -e ${shq(script)} 2>&1`);
    return r.output;
  }

  async function openSet(file) {
    const { stdout } = await exec("open", ["-a", "Ableton Live 12 Suite", file]);
    return stdout.trim();
  }

  return {
    isScreenLocked,
    agentRunning,
    runGui,
    pressMenu,
    livePid,
    postKeys,
    dismissDialog,
    readLiveWindows,
    openSet,
  };
}

module.exports = { createGui, MENUS, KEY_ESC };
