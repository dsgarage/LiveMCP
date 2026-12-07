#!/usr/bin/env node
// Remote Script 版 LiveMCP の MCP サーバー（stdio）。
//   Claude ←(stdio)→ このプロセス ←(TCP 3362)→ Remote Script / gui.sh（保存・グループ化）
// Air からは `ssh -T macbookpro /opt/homebrew/bin/node <repo>/server/src/rs-cli.js` で使う。
"use strict";

const { z } = require("zod");
const { McpServer } = require("@modelcontextprotocol/sdk/server/mcp.js");
const { StdioServerTransport } = require("@modelcontextprotocol/sdk/server/stdio.js");
const { RemoteScriptBridge } = require("./remote-bridge");
const { createGui } = require("./gui");
const { registerRsTools } = require("./rs-tools");
const { createSetTools } = require("./set-tools");

function buildServer() {
  const server = new McpServer({ name: "livemcp-rs", version: "0.1.0" });
  registerRsTools(server, { rs: new RemoteScriptBridge(), gui: createGui() });

  // .als 経路（tools.js の登録と同じ入力。tools.js は M4L ブリッジ前提のため再利用せず、ここで登録）
  const setTools = createSetTools();
  server.registerTool(
    "live.set.group_tracks",
    {
      description:
        "セット(.als)の中で連続したトラックを Group トラックにまとめる（ファイル側で行う）。" +
        "対象セットが Live で開いたままの場合は書かずに状況と選択肢を返す。" +
        "隣接トラックなら live.track.group（GUI 経由）の方が Live 上で直接できる",
      inputSchema: {
        groupName: z.string().describe("グループ名"),
        tracks: z.array(z.string()).min(1).describe("対象トラック。名前の前方一致またはトラック Id の数字"),
        setPath: z.string().optional().describe(".als の絶対パス。省略時は Live が最後に開いたセット"),
        output: z.string().optional().describe("出力先の絶対パス。省略時は同じファイルを置き換える"),
        open: z.boolean().default(false).describe("書き出し後に Live で開く"),
      },
    },
    async (args) => ({
      content: [{ type: "text", text: JSON.stringify(await setTools.groupTracksInSet(args), null, 2) }],
    })
  );
  return server;
}

async function main() {
  const server = buildServer();
  await server.connect(new StdioServerTransport());
}

if (require.main === module) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}

module.exports = { buildServer };
