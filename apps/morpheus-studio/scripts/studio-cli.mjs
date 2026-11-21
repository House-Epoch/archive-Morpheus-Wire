#!/usr/bin/env node
// UNIFIED LOCAL STUDIO CLI & MCP RUNNER
// Gives terminal users and AI agents direct access to run, inspect, and test Local Studio + Story Atom + SpatialLang
// through the exact same unified tool surface as HTTP MCP (POST /studio-mcp) and the Local Studio operator (:3106).
//
// Usage:
//   node scripts/studio-cli.mjs health
//   node scripts/studio-cli.mjs tools [--full] [--filter <substr>]
//   node scripts/studio-cli.mjs instructions
//   node scripts/studio-cli.mjs call <tool_name> [json_args] [--project <id>] [--world <id>] [--job <id>]
//   node scripts/studio-cli.mjs mcp '<jsonrpc_object>'
//   node scripts/studio-cli.mjs mcp-stdio
//   node scripts/studio-cli.mjs spatial <args...>
//   node scripts/studio-cli.mjs serve
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const APP_ROOT = path.resolve(__dirname, '..');
const DEFAULT_PORT = Number(process.env.STUDIO_PORT) || 3106;

function parseFlags(argv) {
  const positional = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const eq = a.indexOf('=');
      if (eq !== -1) {
        flags[a.slice(2, eq)] = a.slice(eq + 1);
      } else {
        const key = a.slice(2);
        const next = argv[i + 1];
        if (next !== undefined && !next.startsWith('--')) {
          flags[key] = next;
          i++;
        } else {
          flags[key] = true;
        }
      }
    } else {
      positional.push(a);
    }
  }
  return { positional, flags };
}

async function probeHealth(port = DEFAULT_PORT, timeoutMs = 1500) {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/studio-api/health`, {
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!r.ok) return null;
    return await r.json();
  } catch {
    return null;
  }
}

/**
 * Ensures a Local Studio operator is reachable on loopback.
 * If `:3106` is already running, uses it directly. Otherwise boots a temporary local operator on an available port
 * (or DEFAULT_PORT) and closes it when the CLI command finishes.
 */
export async function withStudioOperator(fn, { port = DEFAULT_PORT, keepAlive = false } = {}) {
  const existing = await probeHealth(port);
  if (existing?.ok) {
    return await fn({ origin: `http://127.0.0.1:${port}`, port, health: existing, spawned: false });
  }

  const serverEntry = path.join(APP_ROOT, 'operator', 'server.mjs');
  const child = spawn(process.execPath, [serverEntry], {
    cwd: APP_ROOT,
    env: {
      ...process.env,
      STUDIO_LOCAL: '1',
      STUDIO_PORT: String(port),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  let stderrBuf = '';
  child.stderr.on('data', chunk => { stderrBuf += chunk.toString(); });

  const deadline = Date.now() + 20_000;
  let health = null;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw new Error(`Local Studio operator exited early (${child.exitCode}): ${stderrBuf.trim()}`);
    }
    health = await probeHealth(port, 1000);
    if (health?.ok) break;
    await new Promise(r => setTimeout(r, 200));
  }
  if (!health?.ok) {
    child.kill('SIGTERM');
    throw new Error(`Timed out waiting for Local Studio operator on port ${port}: ${stderrBuf.trim()}`);
  }

  try {
    return await fn({ origin: `http://127.0.0.1:${port}`, port, health, spawned: true, child });
  } finally {
    if (!keepAlive) {
      child.stdout?.destroy();
      child.stderr?.destroy();
      child.kill();
    }
  }
}

export async function callMcpRpc(origin, method, params = {}, query = {}) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
  }
  const url = `${origin}/studio-mcp${qs.toString() ? `?${qs}` : ''}`;
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: Date.now(), method, params }),
    signal: AbortSignal.timeout(120_000),
  });
  const data = await r.json();
  if (data?.error) {
    const err = new Error(data.error.message || 'mcp_rpc_error');
    err.code = data.error.code;
    throw err;
  }
  return data?.result;
}

async function runStdioMcpBridge(origin) {
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of rl) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let msg;
    try {
      msg = JSON.parse(trimmed);
    } catch {
      continue;
    }
    try {
      const r = await fetch(`${origin}/studio-mcp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(msg),
      });
      if (r.status === 202 || msg.id === undefined) continue;
      const reply = await r.json();
      process.stdout.write(JSON.stringify(reply) + '\n');
    } catch (err) {
      if (msg.id !== undefined) {
        process.stdout.write(
          JSON.stringify({
            jsonrpc: '2.0',
            id: msg.id,
            error: { code: -32000, message: err?.message || String(err) },
          }) + '\n'
        );
      }
    }
  }
}

async function main(argv = process.argv.slice(2)) {
  const { positional, flags } = parseFlags(argv);
  const cmd = positional[0] || 'help';
  const port = Number(flags.port) || DEFAULT_PORT;

  if (cmd === 'help' || flags.help) {
    console.log([
      'Morpheus Local Studio — Unified CLI & MCP Runner',
      '',
      'Commands:',
      '  health                                    Show Local Studio + Story Atom + SpatialLang health',
      '  tools [--full] [--filter <name>]          List all unified MCP tools (Studio + SpatialLang)',
      '  instructions                              Print the Studio agent instruction document',
      '  call <tool> [json_args] [--project <id>]  Execute any Studio or SpatialLang MCP tool identically to MCP',
      '  mcp <jsonrpc_body>                        Send a raw JSON-RPC 2.0 request to POST /studio-mcp',
      '  mcp-stdio                                 Run a stdio MCP server bridged to Local Studio /studio-mcp',
      '  spatial <spx_args...>                     Run the packaged SpatialLang CLI (spx) against the local workspace',
      '  serve                                     Start the Local Studio operator in the foreground on 127.0.0.1:3106',
    ].join('\n'));
    return 0;
  }

  if (cmd === 'spatial') {
    const spxCli = path.join(APP_ROOT, 'vendor', 'spatiallang', 'dist', 'cli.js');
    const workspaceDir = flags.dir || process.env.SPATIAL_WORKSPACE_DIR || path.join(os.homedir(), '.morpheuswire', 'spatial');
    fs.mkdirSync(workspaceDir, { recursive: true });
    const child = spawn(process.execPath, [spxCli, ...argv.slice(1)], {
      cwd: workspaceDir,
      env: { ...process.env, SPX_PROJECT_DIR: workspaceDir },
      stdio: 'inherit',
    });
    return await new Promise(resolve => child.on('close', code => resolve(code ?? 0)));
  }

  if (cmd === 'serve') {
    return await withStudioOperator(
      async ({ origin, health }) => {
        console.log(JSON.stringify({ status: 'serving', origin, health }, null, 2));
        await new Promise(() => {});
      },
      { port, keepAlive: true }
    );
  }

  return await withStudioOperator(async ({ origin, health }) => {
    if (cmd === 'health') {
      console.log(JSON.stringify(health, null, 2));
      return 0;
    }

    if (cmd === 'instructions') {
      const init = await callMcpRpc(origin, 'initialize', {
        protocolVersion: '2025-06-18',
        capabilities: {},
        clientInfo: { name: 'studio-cli', version: '0.5.0' },
      });
      if (flags.json) console.log(JSON.stringify(init, null, 2));
      else console.log(init?.instructions || '');
      return 0;
    }

    if (cmd === 'tools') {
      const res = await callMcpRpc(origin, 'tools/list', {});
      let tools = res?.tools || [];
      if (typeof flags.filter === 'string' && flags.filter) {
        const q = flags.filter.toLowerCase();
        tools = tools.filter(t => t.name.toLowerCase().includes(q) || (t.description || '').toLowerCase().includes(q));
      }
      if (flags.full) {
        console.log(JSON.stringify({ count: tools.length, tools }, null, 2));
      } else {
        console.log(
          JSON.stringify(
            {
              count: tools.length,
              tools: tools.map(t => ({ name: t.name, description: (t.description || '').split('\n')[0] })),
            },
            null,
            2
          )
        );
      }
      return 0;
    }

    if (cmd === 'call') {
      const toolName = positional[1];
      if (!toolName) {
        console.error('Usage: studio-cli call <tool_name> [json_args] [--project <id>]');
        return 1;
      }
      const rawArgs = positional[2] || (flags.args ? String(flags.args) : '{}');
      let parsedArgs = {};
      try {
        parsedArgs = JSON.parse(rawArgs);
      } catch {
        const quoted = rawArgs.replace(/([{,]\s*)([A-Za-z0-9_]+)\s*:\s*([^,}]+)/g, (_, p1, k, v) => {
          const trimV = v.trim();
          const jsonV = /^(true|false|null|-?\d+(\.\d+)?)$/.test(trimV) || trimV.startsWith('"') ? trimV : JSON.stringify(trimV);
          return `${p1}${JSON.stringify(k)}:${jsonV}`;
        });
        parsedArgs = JSON.parse(quoted);
      }
      const reservedFlags = new Set(['port', 'raw', 'args', 'project', 'conversation', 'world', 'job', 'help', 'json', 'full']);
      for (const [k, v] of Object.entries(flags)) {
        if (!reservedFlags.has(k) && parsedArgs[k] === undefined) {
          parsedArgs[k] = v === 'true' ? true : v === 'false' ? false : /^-?\d+(\.\d+)?$/.test(String(v)) ? Number(v) : v;
        }
      }
      if (flags.project && !parsedArgs.project_id && !parsedArgs.project && !toolName.startsWith('spatial_')) {
        parsedArgs.project_id = flags.project;
      }
      if (flags.world && toolName.startsWith('spatial_') && !parsedArgs.world) {
        parsedArgs.world = flags.world;
      }
      if (flags.job && toolName.startsWith('spatial_') && !parsedArgs.jobId) {
        parsedArgs.jobId = flags.job;
      }
      const res = await callMcpRpc(
        origin,
        'tools/call',
        { name: toolName, arguments: parsedArgs },
        { project: flags.project, conversation_id: flags.conversation }
      );
      if (flags.raw) {
        console.log(JSON.stringify(res, null, 2));
      } else if (res?.structuredContent) {
        console.log(JSON.stringify(res.structuredContent, null, 2));
      } else {
        const text = (res?.content || []).filter(c => c.type === 'text').map(c => c.text).join('\n');
        try {
          console.log(JSON.stringify(JSON.parse(text), null, 2));
        } catch {
          console.log(text || JSON.stringify(res, null, 2));
        }
      }
      return res?.isError ? 1 : 0;
    }

    if (cmd === 'mcp') {
      const raw = positional[1] || '{}';
      const msg = JSON.parse(raw);
      const r = await fetch(`${origin}/studio-mcp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(msg),
      });
      console.log(JSON.stringify(await r.json(), null, 2));
      return 0;
    }

    if (cmd === 'mcp-stdio') {
      await runStdioMcpBridge(origin);
      return 0;
    }

    console.error(`Unknown command: ${cmd}. Run with --help for usage.`);
    return 1;
  }, { port });
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  main().then(
    code => { process.exitCode = code || 0; setTimeout(() => process.exit(code || 0), 50).unref(); },
    err => {
      console.error(JSON.stringify({ ok: false, error: err?.message || String(err) }));
      process.exit(1);
    }
  );
}
