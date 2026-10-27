// Read-only Gate A check of the latest chat turn in local dev mode (start-studio.ps1 -Dev). It never sends anything; the page is
// the only driver. Prints: the turn's context load and cache hits, each tool call with a clipped result, the reply's words and
// questions, and any leaked id, tool name or internal word.
// node handoff/scripts/dev-turn-check.mjs <project> [clip=500]
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [project, clipAt = '500'] = process.argv.slice(2);
if (!project) { console.error('usage: dev-turn-check.mjs <project> [clip]'); process.exit(1); }
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const dir = path.join(root, process.env.FILE_DIR || '.data-loop');
const clip = (s, n = Number(clipAt)) => (String(s).length > n ? String(s).slice(0, n) + ' …' : String(s));
const entries = readFileSync(path.join(dir, 'chats', 'dev-no-auth', project + '.jsonl'), 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l));
const start = entries.findLastIndex(e => e.role === 'user' && !e.notice);
const turn = entries.slice(start);
console.log('PERSON:', clip(turn[0]?.display ?? turn[0]?.content ?? '', 300));
for (const e of turn.slice(1)) {
  if (e.role === 'assistant' && e.tool_calls) for (const c of e.tool_calls) console.log('TOOL  ', (c.function?.name ?? c.name), clip(c.function?.arguments ?? c.args ?? '', 300));
  if (e.role === 'tool') console.log('  ->  ', clip(String(e.content ?? '').replace(/<\/?tool_output>/g, '').trim()));
}
const reply = turn.filter(e => e.role === 'assistant' && String(e.content ?? '').trim()).map(e => e.content).join('\n\n');
const words = reply.split(/\s+/).filter(Boolean).length;
const questions = (reply.match(/\?/g) || []).length;
const leak = reply.match(/\b(project_\w+|ex_\w+|media_\w+|inbox_\w+|node_\w+|fill_fields|graph_note|story_atom_\w+|build_graph|graph|graphs|node|nodes|pipeline|director|boards?|time points?|L[1-6])\b/gi);
console.log('REPLY :', reply);
console.log(`CHECK : ${words} words (<=70 ${words <= 70 ? 'ok' : 'OVER'}), ${questions} question(s) (${questions <= 1 ? 'ok' : 'OVER'}), leaks: ${leak ? leak.join(', ') : 'none'}`);
// The turn's log lines: context load, model calls (prompt and cached tokens), tools, guards.
const turnStartAt = turn[0]?.at ? Date.parse(turn[0].at) - 2000 : 0;
const log = readFileSync(path.join(dir, 'studio.err.log'), 'utf8').trim().split('\n').map(l => { try { return JSON.parse(l); } catch { return null; } })
  .filter(x => x && Date.parse(x.ts) >= turnStartAt && /story_context|model_call|tool_call|reply_guard|dispatch_call|turn_end/.test(x.event));
for (const x of log) console.log('LOG   ', x.event, x.tool ?? '', x.status ?? '', x.chars !== undefined ? `chars=${x.chars}` : '', x.prompt_tokens != null ? `prompt=${x.prompt_tokens} cached=${x.cached_tokens}` : '', x.fixes?.length ? 'fixes=' + JSON.stringify(x.fixes) : '', x.ms !== undefined ? `${x.ms}ms` : '');
