import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { cliRouteCaller, selectedProvider, flattenMessages, childEnv, MCP_TOOL_TIMEOUT_SEC, MCP_TOOL_TIMEOUT_MS } from './cli-route.mjs';

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cli-route-'));
const write = (name, body) => { const f = path.join(tmp, name); fs.writeFileSync(f, body); return f; };
const fakeRepo = path.join(tmp, 'repo');
fs.mkdirSync(fakeRepo);

const okScript = write('ok.mjs', "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const r=JSON.parse(s);console.log('noise');console.log(JSON.stringify({ok:true,text:'echo:'+r.provider+':'+r.prompt.length}));});");
const slowScript = write('slow.mjs', 'setTimeout(()=>{},60000);process.stdin.resume();');
const failScript = write('fail.mjs', "process.stdin.resume();process.stdin.on('end',()=>{console.log(JSON.stringify({ok:false,error:'boom'}));process.exit(2);});");

// Stand-in for python: node running a tiny script (entryArgs replaces "-B -m cli.studio_chat_entry").
const fake = script => ({ python: process.execPath, entryArgs: [script] });

test('flattenMessages builds system, transcript and final turn', () => {
  const p = flattenMessages([
    { role: 'system', content: 'Be terse.' },
    { role: 'user', content: [{ type: 'text', text: 'hi' }, { type: 'image_url', image_url: { url: 'x' } }] },
    { role: 'assistant', content: 'hello', tool_calls: [{ function: { name: 'look' } }] },
    { role: 'tool', content: 'result' },
    { role: 'user', content: 'now?' },
  ]);
  assert.match(p, /# System instructions\nBe terse\./);
  assert.match(p, /User: hi\n\[image omitted\]/);
  assert.match(p, /Assistant: hello \[called look\]/);
  assert.match(p, /Tool result: result/);
  assert.match(p, /# Current message\nnow\?/);
});

test('selectedProvider reads settings with fallbacks', () => {
  assert.equal(selectedProvider(write('a.json', JSON.stringify({ llm: { providerId: 'codex' } }))), 'codex');
  assert.equal(selectedProvider(write('b.json', JSON.stringify({ pregraph: { lastSelectedModel: { provider: 'kimi' } } }))), 'kimi');
  assert.equal(selectedProvider(write('c.json', JSON.stringify({ llm: { providerId: 'bogus' } }))), 'claude');
  assert.equal(selectedProvider(path.join(tmp, 'missing.json')), 'claude');
});

test('fake python: onText delta, usage and exactly one log line', async () => {
  const lines = [];
  const settingsFile = write('s.json', JSON.stringify({ llm: { providerId: 'grok' } }));
  const call = cliRouteCaller({ repoRoot: fakeRepo, settingsFile, ...fake(okScript), log: l => lines.push(l) });
  const deltas = [];
  const r = await call({ messages: [{ role: 'user', content: 'hi' }], tools: [{ type: 'function' }], onText: t => deltas.push(t) });
  assert.match(r.text, /^echo:grok:/);
  assert.deepEqual(deltas, [r.text]);
  assert.deepEqual(r.calls, []);
  assert.ok(r.usage.total_tokens > 0);
  assert.equal(lines.length, 1);
  const j = JSON.parse(lines[0]);
  assert.equal(j.cli_route, 'chat'); assert.equal(j.provider, 'grok'); assert.equal(j.ok, true); assert.equal(typeof j.ms, 'number');
});

test('failure throws and logs ok:false', async () => {
  const lines = [];
  const call = cliRouteCaller({ repoRoot: fakeRepo, settingsFile: path.join(tmp, 'none.json'), ...fake(failScript), provider: 'claude', log: l => lines.push(l) });
  await assert.rejects(call({ messages: [{ role: 'user', content: 'x' }] }), /boom/);
  assert.equal(lines.length, 1);
  assert.equal(JSON.parse(lines[0]).ok, false);
});

test('abort kills the child and rejects', async () => {
  const lines = [];
  const ac = new AbortController();
  const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(slowScript), provider: 'claude', log: l => lines.push(l) });
  const p = call({ messages: [{ role: 'user', content: 'x' }], signal: ac.signal });
  setTimeout(() => ac.abort(), 300);
  await assert.rejects(p, e => e.code === 'aborted');
  assert.equal(JSON.parse(lines[0]).error, 'aborted');
  await assert.rejects(call({ messages: [], signal: ac.signal }), e => e.code === 'aborted');
});

test('a pre-aborted signal never spawns, and the failure line carries the caller tag', async () => {
  const lines = [];
  const ac = new AbortController();
  ac.abort();
  // A nonexistent interpreter: had it reached resolve/spawn, the logged error would be python_not_found/spawn_failed, not aborted.
  const call = cliRouteCaller({ repoRoot: fakeRepo, python: '/nonexistent/python', provider: 'claude', log: l => lines.push(l) });
  await assert.rejects(call({ messages: [], signal: ac.signal, tag: 'turn-123' }), e => e.code === 'aborted');
  assert.equal(lines.length, 1);
  const j = JSON.parse(lines[0]);
  assert.equal(j.error, 'aborted'); assert.equal(j.tag, 'turn-123'); assert.equal(j.cli_route, 'chat');
  const untagged = [];
  await assert.rejects(cliRouteCaller({ repoRoot: fakeRepo, python: '/nonexistent/python', provider: 'claude', log: l => untagged.push(l) })({ messages: [], signal: ac.signal }), e => e.code === 'aborted');
  assert.equal('tag' in JSON.parse(untagged[0]), false);
});

test('childEnv keeps an allowlist and drops secrets', () => {
  const env = childEnv({
    PATH: '/bin', Path: 'x', SystemRoot: 'C:\Windows', HOME: '/h', CLAUDE_CONFIG_DIR: '/c', CODEX_HOME: '/x',
    OPENAI_API_KEY: 'k', ANTHROPIC_API_KEY: 'k', SUPABASE_URL: 'u', SUPABASE_SERVICE_KEY: 'k', STUDIO_SECRET: 's',
    GITHUB_TOKEN: 't', RANDOM_VAR: 'r',
  }, { STUDIO_MCP_H0: 'Bearer z' });
  assert.equal(env.PATH, '/bin'); assert.equal(env.HOME, '/h'); assert.equal(env.CLAUDE_CONFIG_DIR, '/c'); assert.equal(env.CODEX_HOME, '/x');
  assert.equal(env.STUDIO_MCP_H0, 'Bearer z'); assert.equal(env.PYTHONIOENCODING, 'utf-8');
  for (const k of ['OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'SUPABASE_URL', 'SUPABASE_SERVICE_KEY', 'STUDIO_SECRET', 'GITHUB_TOKEN', 'RANDOM_VAR']) assert.equal(env[k], undefined, k);
});

const mcpScript = write('mcp.mjs', "import fs from 'node:fs';let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const r=JSON.parse(s);const m=r.mcp;const cfg=m&&m.config_path&&fs.existsSync(m.config_path)?fs.readFileSync(m.config_path,'utf8'):null;console.log(JSON.stringify({ok:true,text:JSON.stringify({mcp:m,cfg,h0:process.env.STUDIO_MCP_H0||null,mcpTimeout:process.env.MCP_TOOL_TIMEOUT||null,gt:process.env.GROK_FOLDER_TRUST||null,kt:process.env.KIMI_CODE_TRUST_WORKSPACE||null,leak:process.env.OPENAI_API_KEY||null})}));});");
const mcp = { url: 'http://127.0.0.1:1/mcp', headers: { Authorization: 'Bearer SECRET123' } };

test('claude: mcp config is a temp file with the secret, deleted after the turn; MCP_TOOL_TIMEOUT >= 330s; secret never in the request', async () => {
  process.env.OPENAI_API_KEY = 'must-not-leak';
  const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(mcpScript), provider: 'claude', log: () => {} });
  const r = JSON.parse((await call({ messages: [{ role: 'user', content: 'x' }], mcp })).text);
  assert.equal(r.leak, null);
  assert.match(r.mcp.config_path, /studio-mcp-.*\.json$/);
  assert.equal(r.mcp.tool_timeout_sec, MCP_TOOL_TIMEOUT_SEC);
  assert.ok(r.mcp.tool_timeout_sec >= 330);
  assert.equal(r.mcpTimeout, String(MCP_TOOL_TIMEOUT_MS));
  assert.ok(Number(r.mcpTimeout) >= 330_000);
  assert.equal(JSON.stringify(r.mcp).includes('SECRET123'), false);
  assert.deepEqual(JSON.parse(r.cfg), { mcpServers: { studio: { type: 'http', url: mcp.url, headers: mcp.headers } } });
  assert.equal(fs.existsSync(r.mcp.config_path), false);
  delete process.env.OPENAI_API_KEY;
});

test('codex: secret travels by env var, not by request or file, with tool_timeout_sec >= 330', async () => {
  const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(mcpScript), provider: 'codex', log: () => {} });
  const r = JSON.parse((await call({ messages: [{ role: 'user', content: 'x' }], mcp })).text);
  assert.deepEqual(r.mcp.header_envs, { Authorization: 'STUDIO_MCP_H0' });
  assert.equal(r.mcp.tool_timeout_sec, MCP_TOOL_TIMEOUT_SEC);
  assert.ok(r.mcp.tool_timeout_sec >= 330);
  assert.equal(r.h0, 'Bearer SECRET123');
  assert.equal(JSON.stringify(r.mcp).includes('SECRET123'), false);
});

for (const [id, gt, kt] of [['grok', '0', null], ['kimi', null, '1']]) {
  test(`${id}: secret travels by env var (the entry writes the project config), folder trust and tool_timeout_sec >= 330 set for this turn only`, async () => {
    const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(mcpScript), provider: id, log: () => {} });
    const r = JSON.parse((await call({ messages: [{ role: 'user', content: 'x' }], mcp })).text);
    assert.deepEqual(r.mcp, { url: mcp.url, header_envs: { Authorization: 'STUDIO_MCP_H0' }, tool_timeout_sec: MCP_TOOL_TIMEOUT_SEC });
    assert.equal(r.h0, 'Bearer SECRET123');
    assert.equal(JSON.stringify(r.mcp).includes('SECRET123'), false);
    assert.equal(r.gt, gt); assert.equal(r.kt, kt);
    assert.equal(process.env.GROK_FOLDER_TRUST, undefined); assert.equal(process.env.KIMI_CODE_TRUST_WORKSPACE, undefined);
  });
}

test('agy: no per-invocation MCP route, the request carries only the url', async () => {
  const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(mcpScript), provider: 'agy', log: () => {} });
  const r = JSON.parse((await call({ messages: [{ role: 'user', content: 'x' }], mcp })).text);
  assert.deepEqual(r.mcp, { url: mcp.url }); assert.equal(r.h0, null); assert.equal(r.gt, null); assert.equal(r.kt, null);
});

test('claude: temp config is removed even when the CLI fails', async () => {
  const before = fs.readdirSync(os.tmpdir()).filter(f => f.startsWith('studio-mcp-')).length;
  const call = cliRouteCaller({ repoRoot: fakeRepo, ...fake(failScript), provider: 'claude', log: () => {} });
  await assert.rejects(call({ messages: [{ role: 'user', content: 'x' }], mcp }), /boom/);
  assert.equal(fs.readdirSync(os.tmpdir()).filter(f => f.startsWith('studio-mcp-')).length, before);
});
