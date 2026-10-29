import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { cliRouteCaller, selectedProvider, flattenMessages } from './cli-route.mjs';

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
