// Local model caller: same shape as openaiCaller() in ../chat.mjs, but the turn runs through the
// user's own provider CLI (claude / codex / agy / grok / kimi) via cli/studio_chat_entry.py, which
// reuses pipeline/llm/director_chat.py. No API keys. Tools are not executed by the CLI.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP_ROOT = path.resolve(HERE, '..', '..');
const DEFAULT_REPO_ROOT = process.env.MORPHEUS_BACKEND_ROOT || path.resolve(APP_ROOT, '..', '..');
const DEFAULT_TIMEOUT_MS = 600_000;
export const MCP_TOOL_TIMEOUT_SEC = 330;
export const MCP_TOOL_TIMEOUT_MS = MCP_TOOL_TIMEOUT_SEC * 1000;
const KNOWN = new Set(['claude', 'codex', 'agy', 'grok', 'kimi']);

export const defaultSettingsFile = () => path.join(os.homedir(), '.morpheuswire', 'settings.json');

function readSettings(settingsFile) {
  try { return JSON.parse(fs.readFileSync(settingsFile || defaultSettingsFile(), 'utf8')); } catch { return {}; }
}

/** The provider the user picked in the studio (llm.providerId), else the last pregraph pick, else 'claude'. */
export function selectedProvider(settingsFile) {
  const s = readSettings(settingsFile);
  for (const id of [s?.llm?.providerId, s?.pregraph?.lastSelectedModel?.provider]) {
    if (typeof id === 'string' && KNOWN.has(id)) return id;
  }
  return 'claude';
}

function partsToText(content) {
  if (content == null) return '';
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return String(content);
  return content.map(p => {
    if (typeof p === 'string') return p;
    if (p?.type === 'text' || p?.type === 'input_text' || p?.type === 'output_text') return String(p.text ?? '');
    if (p?.type === 'image_url' || p?.type === 'input_image' || p?.type === 'image') return '[image omitted]';
    return typeof p?.text === 'string' ? p.text : '';
  }).filter(Boolean).join('\n');
}

/** chat-completions messages -> one prompt: system block, transcript, final user turn. */
export function flattenMessages(messages) {
  const list = Array.isArray(messages) ? messages : [];
  const system = [];
  const turns = [];
  for (const m of list) {
    const text = partsToText(m?.content).trim();
    const role = m?.role;
    if (role === 'system' || role === 'developer') { if (text) system.push(text); continue; }
    if (role === 'assistant') {
      const calls = (m.tool_calls || []).map(c => `[called ${c?.function?.name || 'tool'}]`).join(' ');
      const body = [text, calls].filter(Boolean).join(' ');
      if (body) turns.push({ role: 'assistant', text: body });
    } else if (role === 'tool') {
      turns.push({ role: 'tool', text });
    } else if (text) {
      turns.push({ role: 'user', text });
    }
  }
  let last = null;
  if (turns.length && turns[turns.length - 1].role === 'user') last = turns.pop();
  const label = { user: 'User', assistant: 'Assistant', tool: 'Tool result' };
  const parts = [];
  if (system.length) parts.push(`# System instructions\n${system.join('\n\n')}`);
  if (turns.length) parts.push(`# Conversation so far\n${turns.map(t => `${label[t.role]}: ${t.text}`).join('\n\n')}`);
  parts.push(`# Current message\n${last ? last.text : '(continue)'}\n\nReply as the assistant. Output only the reply text.`);
  return parts.join('\n\n');
}

function resolvePython({ python, settingsFile, repoRoot }) {
  if (python) return python;
  const localEngine = path.join(APP_ROOT, 'electron', 'engine.cjs');
  const enginePath = fs.existsSync(localEngine)
    ? localEngine
    : path.join(repoRoot, 'apps', 'morpheus-studio', 'electron', 'engine.cjs');
  const { findPython } = require(enginePath);
  return findPython({ settings: readSettings(settingsFile), root: repoRoot });
}

// Minimal child environment: what the provider CLIs and python need to start and find their own logins.
// Never API keys, Supabase or studio secrets.
const ENV_ALLOW = new Set(['PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'TMPDIR', 'HOME', 'USERPROFILE',
  'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'HOMEDRIVE', 'HOMEPATH', 'USERNAME', 'USER',
  'LANG', 'LC_ALL', 'TERM', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'NODE_EXTRA_CA_CERTS', 'SSL_CERT_FILE',
  'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'MCP_TOOL_TIMEOUT']);
const ENV_PROVIDER_DIR = /^(CLAUDE|CODEX|GROK|KIMI|AGY|GEMINI)_(CONFIG|HOME)[A-Z_]*$/;
const ENV_DENY = /(KEY|TOKEN|SECRET|PASSWORD|SUPABASE|OPENAI|ANTHROPIC|STUDIO)/;

export function childEnv(source = process.env, extra = {}) {
  const env = {};
  for (const [k, v] of Object.entries(source)) {
    const name = k.toUpperCase();
    if (v == null || ENV_DENY.test(name)) continue;
    if (ENV_ALLOW.has(name) || ENV_PROVIDER_DIR.test(name)) env[k] = v;
  }
  return { ...env, ...extra, PYTHONIOENCODING: 'utf-8' };
}

/** Studio MCP routing for one turn. Secrets go to a 0600 temp file (claude) or env vars (codex, grok, kimi; the Python entry writes grok/kimi a project config
 * inside its throwaway working folder), never argv. agy has no per-invocation MCP route: text-only. */
function prepareMcp(mcp, id) {
  if (!mcp?.url) return { request: null, env: {}, cleanup: () => {} };
  const headers = mcp.headers || {};
  const request = { url: String(mcp.url) };
  const env = {};
  let file = null;
  if (id === 'claude') {
    file = path.join(os.tmpdir(), `studio-mcp-${randomUUID()}.json`);
    fs.writeFileSync(file, JSON.stringify({ mcpServers: { studio: { type: 'http', url: request.url, headers } } }), { mode: 0o600 });
    request.config_path = file;
    request.tool_timeout_sec = MCP_TOOL_TIMEOUT_SEC;
    env.MCP_TOOL_TIMEOUT = String(MCP_TOOL_TIMEOUT_MS);
  } else if (id === 'codex' || id === 'grok' || id === 'kimi') {
    request.header_envs = {};
    request.tool_timeout_sec = MCP_TOOL_TIMEOUT_SEC;
    Object.entries(headers).forEach(([name, value], i) => {
      const variable = `STUDIO_MCP_H${i}`;
      env[variable] = String(value);
      request.header_envs[name] = variable;
    });
    // grok and kimi skip project-level MCP servers in an untrusted folder; the folder is this turn's empty temp dir.
    if (id === 'grok') env.GROK_FOLDER_TRUST = '0';
    if (id === 'kimi') env.KIMI_CODE_TRUST_WORKSPACE = '1';
  }
  return { request, env, cleanup: () => { if (file) try { fs.rmSync(file, { force: true }); } catch { /* best effort */ } } };
}

const estimateTokens = s => Math.ceil(String(s || '').length / 4);

export function cliRouteCaller({ repoRoot = DEFAULT_REPO_ROOT, settingsFile, python, provider, log = line => console.log(line), timeoutMs, entryArgs = ['-B', '-m', 'cli.studio_chat_entry'] } = {}) {
  // tools and cacheKey are accepted for shape-compatibility and ignored: the CLI does not run operator tools.
  return async function callModel({ messages, tools, signal, onText, cacheKey, mcp, tag } = {}) {
    const started = Date.now();
    const id = provider || selectedProvider(settingsFile);
    const settings = readSettings(settingsFile);
    const sameAsSelected = !provider || provider === settings?.llm?.providerId;
    const prompt = flattenMessages(messages);
    const limit = Number(timeoutMs) > 0 ? Number(timeoutMs) : DEFAULT_TIMEOUT_MS;
    const route = prepareMcp(mcp, id);
    const request = JSON.stringify({
      mcp: route.request,
      provider: id,
      model: sameAsSelected ? settings?.llm?.modelId || '' : '',
      effort: sameAsSelected ? settings?.llm?.reasoningEffort || '' : '',
      prompt,
      timeout: Math.floor(limit / 1000),
    });
    const fail = (code, message) => {
      log(JSON.stringify({ cli_route: 'chat', provider: id, ms: Date.now() - started, ok: false, error: code, ...(tag ? { tag: String(tag) } : {}) }));
      const err = new Error(message);
      err.code = code;
      return err;
    };
    if (signal?.aborted) { route.cleanup(); throw fail('aborted', 'The model call was cancelled.'); }

    let exe;
    try { exe = resolvePython({ python, settingsFile, repoRoot }); } catch (e) { route.cleanup(); throw fail('python_not_found', `Could not locate Python: ${e.message}`); }

    let result;
    try {
    result = await new Promise((resolve, reject) => {
      let out = '';
      let err = '';
      let done = false;
      let child;
      let timer;
      const finish = (fn, v) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        signal?.removeEventListener('abort', onAbort);
        fn(v);
      };
      const kill = () => { try { child?.kill(); } catch { /* already gone */ } };
      const onAbort = () => { kill(); finish(reject, fail('aborted', 'The model call was cancelled.')); };
      timer = setTimeout(() => { kill(); finish(reject, fail('timeout', `The model did not answer within ${Math.round(limit / 1000)} seconds.`)); }, limit + 15_000);
      try {
        child = spawn(exe, entryArgs, {
          cwd: repoRoot, shell: false, windowsHide: true,
          env: childEnv(process.env, route.env),
          stdio: ['pipe', 'pipe', 'pipe'],
        });
      } catch (e) { return finish(reject, fail('spawn_failed', `Could not start the model CLI: ${e.message}`)); }
      signal?.addEventListener('abort', onAbort, { once: true });
      child.on('error', e => finish(reject, fail('spawn_failed', `Could not start the model CLI: ${e.message}`)));
      child.stdout.setEncoding('utf8').on('data', d => { out += d; });
      child.stderr.setEncoding('utf8').on('data', d => { err += d; });
      child.stdin.on('error', () => {});
      child.stdin.end(request);
      child.on('close', code => finish(resolve, { code, out, err }));
    });
    } finally { route.cleanup(); }

    let parsed = null;
    for (const line of result.out.trim().split(/\r?\n/).reverse()) {
      try { parsed = JSON.parse(line); break; } catch { /* not the result line */ }
    }
    if (!parsed?.ok) {
      const detail = parsed?.error || result.err.trim().split(/\r?\n/).slice(-3).join(' ') || `exit code ${result.code}`;
      throw fail('cli_failed', `Model CLI (${id}) failed: ${String(detail).slice(0, 500)}`);
    }
    const text = String(parsed.text || '');
    if (text && onText) onText(text); // the route is not streamed: one delta with the whole reply
    const prompt_tokens = estimateTokens(prompt);
    const completion_tokens = estimateTokens(text);
    log(JSON.stringify({ cli_route: 'chat', provider: id, ms: Date.now() - started, ok: true }));
    return { text, calls: [], usage: { prompt_tokens, completion_tokens, total_tokens: prompt_tokens + completion_tokens } };
  };
}
