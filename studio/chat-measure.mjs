// Measures the chat's token cost against the real model with stubbed services:
//   node --env-file=.env studio/chat-measure.mjs ["prompt"]
// Two turns in one conversation (the default prompts, or the first from argv then "Search it for Julie.").
// Writes logs/<stamp>_chat-measure.json and appends model/tool calls to the studio cost log under run chat-measure-<stamp>.
import { appendFile, mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SKILLS, readSkillFile } from './tools.mjs';
import { runChatTurn, xaiCaller } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const env = process.env;
if (!env.XAI_API_KEY) throw new Error('Set XAI_API_KEY.');
const root = fileURLToPath(new URL('..', import.meta.url));
const COSTS = path.resolve(root, env.FILE_DIR || '.data-loop', 'studio-costs.jsonl');
const stamp = new Date().toISOString().replace(/[:.]/g, '-');
const run = 'chat-measure-' + stamp;
const model = env.XAI_MODEL || 'grok-4.7';
const person = { id: 'harness-person', email: 'harness@example.invalid' };

const PROJECTS = [
  { project_id: 'project_julie_opening', name: 'Julie Opening', source_name: 'julie-opening.txt', cover_media_id: null, time_points: 412, graph_status: 'stage 2 of 5, 61% of time points' },
  { project_id: 'project_night_ferry', name: 'Night Ferry', source_name: 'night-ferry.txt', cover_media_id: null, time_points: 230, graph_status: 'not started' },
];
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });
const sa = async (name, args) => {
  if (name === 'story_atom_projects') {
    if (args.action === 'list') return ok({ projects: PROJECTS.map(({ project_id, name, source_name, cover_media_id }) => ({ project_id, name, source_name, cover_media_id })) });
    if (args.action === 'open') return ok(PROJECTS.find(p => p.project_id === args.project_id) || {});
  }
  if (name === 'story_atom_workspace') return ok({ workspaces: [{ id: 'ws_main', name: 'Main cut', output: 'film', time_points: 412 }] });
  if (name === 'story_atom_find') return ok({ matches: [{ node: 'char_julie', kind: 'character', label: 'Julie', first_time_point: 3 }, { node: 'scene_julie_arrives', kind: 'scene', label: 'Julie arrives', first_time_point: 3 }] });
  return ok({ stub: name });
};

const calls = [];
const record = async entry => {
  await mkdir(path.dirname(COSTS), { recursive: true });
  await appendFile(COSTS, JSON.stringify({ at: new Date().toISOString(), run, user: person.id, ...entry }) + '\n');
  if (entry.kind === 'model') calls.push({ turn: entry.turn, prompt_tokens: entry.usage?.prompt_tokens ?? null, completion_tokens: entry.usage?.completion_tokens ?? null, ms: entry.ms, usage: entry.usage });
};

const store = createMemoryStore();
const project = 'project_julie_opening';
const ctx = {
  person, project, store, sa,
  morpheus: async native => ok({ stub: native }),
  startPregraph: async () => ({ run_id: 'pg_harness', project_id: project, status: 'awaiting_approval' }),
  pregraphView: async id => ({ id, project, status: 'awaiting_approval', events: [] }),
  readSkill: async (name, offset, length) => readSkillFile(name, offset, length),
  idempotencyKey: () => 'studio_harness',
};
const callModel = xaiCaller({ url: env.XAI_BASE_URL || 'https://api.x.ai/v1', key: env.XAI_API_KEY, model });
const prompts = [process.argv[2] || 'Which projects do I have? Open the first one and tell me how far its graph is.', 'Search it for Julie.'];

const turns = [];
for (const [i, text] of prompts.entries()) {
  const before = calls.length;
  let reply = '';
  const sent = [];
  await runChatTurn({ person, project, text, store, ctx, callModel, model, record,
    send: (event, data) => { if (event === 'text') reply += data.delta; else sent.push({ event, name: data.name, ok: data.ok }); } });
  const mine = calls.slice(before);
  console.log('turn ' + (i + 1) + ': ' + JSON.stringify(text));
  for (const c of mine) console.log('  model call: prompt_tokens=' + c.prompt_tokens + ' completion_tokens=' + c.completion_tokens + ' ms=' + c.ms);
  console.log('  tools: ' + (sent.filter(s => s.event === 'tool').map(s => s.name).join(', ') || 'none'));
  console.log('  reply: ' + reply.slice(0, 300).replace(/\s+/g, ' '));
  turns.push({ prompt: text, calls: mine, tools: sent, reply });
}
const out = path.join(root, 'logs', stamp + '_chat-measure.json');
await mkdir(path.dirname(out), { recursive: true });
await writeFile(out, JSON.stringify({ run, model, skills: Object.keys(SKILLS).length, turns, total_prompt_tokens: calls.reduce((n, c) => n + (c.prompt_tokens || 0), 0) }, null, 2));
console.log('wrote ' + path.relative(root, out));
