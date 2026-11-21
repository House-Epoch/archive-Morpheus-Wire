#!/usr/bin/env node
// Story Atom Testbed MCP — stdio server for agent-run clinical test sessions.
// Separate from the product MCP (src/mcp), which ships with Story Atom into other tools.
// Operating protocol: AGENT.md §7.   Start: `npm run testbed`  (or via .mcp.json)
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { Testbed, BENCHMARKS, NOTE_KINDS } from './engine.js';

const tb = new Testbed();
const server = new McpServer({ name: 'storyatom-testbed', version: '0.1.0' });
const json = o => ({ content: [{ type: 'text', text: JSON.stringify(o, null, 2) }] });
const safe = fn => async args => { try { return await fn(args); } catch (e) { return { isError: true, content: [{ type: 'text', text: String(e?.message ?? e) }] }; } };

server.tool('testbed_open_session',
  'Open a test session: creates a FRESH project from the input, opens a visible browser window on the research app, starts the event log. Always the first call of a test.',
  { purpose: z.string().describe('The question this test asks (one sentence).'),
    name: z.string().optional().describe('Project name; defaults to the session id.'),
    stages: z.array(z.enum(['pregraph', 'adjust', 'use'])).optional().describe('Stages this test runs (default pregraph+adjust). A later stage brings earlier ones as dependencies; unrequested stages are recorded as skipped.'),
    source_path: z.string().optional().describe('Repo-relative input file. Default: data/theres_something_about_julie.txt'),
    text: z.string().optional().describe('Inline input text instead of a file.') },
  safe(async a => json(await tb.open(a))));

server.tool('testbed_steer',
  `Drive the app. action: set_window {center, span?} | select {node_id|null} | radial {on} | visibility {solo?, hideLevels?, hideTypes?} | source_mode {mode: spec25|engine} | live_analytics {on} | replay {} | list_nodes {scoped_only?}. Returns the resulting app state.`,
  { session_id: z.string(), action: z.enum(['set_window', 'select', 'radial', 'visibility', 'source_mode', 'live_analytics', 'replay', 'list_nodes']),
    args: z.record(z.string(), z.any()).optional() },
  safe(async a => json(await tb.steer(a.session_id, a.action, a.args ?? {}))));

server.tool('testbed_screenshot',
  'Capture the visible window. target: full | graph | panel. Saved under the session and attached to any run recorded afterwards. Returns the image.',
  { session_id: z.string(), target: z.enum(['full', 'graph', 'panel']).optional(), label: z.string().optional().describe('Short tag for the file name.') },
  safe(async a => { const r = await tb.screenshot(a.session_id, a); return { content: [{ type: 'image', data: r.png_base64, mimeType: 'image/png' }, { type: 'text', text: `saved ${r.file}` }] }; }));

server.tool('testbed_telemetry',
  'Live telemetry: current app/navigator state, session counters (events, screenshots, browser errors), and the latest run record with its mechanical verdict.',
  { session_id: z.string() }, safe(async a => json(await tb.telemetry(a.session_id))));

server.tool('testbed_events',
  'The session event feed (steers, screenshots, browser errors, benchmark output, new run records). Poll with since = the previous call\'s `next`.',
  { session_id: z.string(), since: z.number().int().optional() }, safe(async a => json(tb.events(a.session_id, a.since ?? 0))));

server.tool('testbed_run_benchmark',
  `Run an allow-listed benchmark inside the session; output streams into the event feed. One of: ${Object.keys(BENCHMARKS).join(', ')}.`,
  { session_id: z.string(), name: z.enum(Object.keys(BENCHMARKS)), timeout_s: z.number().int().optional() },
  safe(async a => json(await tb.runBenchmark(a.session_id, a.name, a))));

server.tool('testbed_record_run',
  'Write the run record (storyatom.run/v1) through the validator. Required: label, question, change, stages {pregraph, adjust, use}. The session evidence (project, screenshots, log) is attached automatically. Rejected records return the reasons — fix and retry; never fake values.',
  { session_id: z.string(), record: z.record(z.string(), z.any()) },
  safe(async a => json(await tb.record(a.session_id, a.record))));

server.tool('testbed_note',
  'Think out loud, in real time — religiously. Note every step: what you are about to do and why, what you saw (with numbers), what surprised you, what you decided. Each note is a complete thought a reader understands cold. Notes appear in the visible window, stream into the event feed, compile into notes.md, and are embedded unedited in the entry. kind: observation | hypothesis | anomaly | decision | doubt. Too many notes is never the failure; too few is.',
  { session_id: z.string(), kind: z.enum(NOTE_KINDS), text: z.string(), ref: z.string().optional().describe('What it refers to: a screenshot, node id, metric, run id.') },
  safe(async a => json(await tb.note(a.session_id, a))));

server.tool('testbed_knowledge',
  'What the lab already knows: every entry (id, title, status, summary) and every question/topic (id, status, owner). Read this before setting up a test (AGENT.md §2a).',
  {}, safe(async () => json(await tb.knowledge())));

server.tool('testbed_write_entry',
  'Write a lab entry (records/entries/ENTRY_NNN.md) — FULL DISCLOSURE (AGENT.md §8). Write it so Nik, reading cold, never has to ask "why?", "which one?" or "how do you know?". Fill every field exhaustively; err long. The unedited session trail is attached automatically. Any gaps come back as coaching — then edit the file to close them.',
  { session_id: z.string().optional(), title: z.string(), summary: z.string().describe('One full-sentence verdict with the key number in it.'),
    status: z.enum(['keep', 'rethink', 'cut', 'open']).optional(), runs: z.array(z.string()).optional(),
    asked: z.string().optional().describe('The question in plain words, why it was asked, and which open question it serves.'),
    method: z.string().optional().describe('Exactly how it was run: input, settings, every step, what changed vs the prior run, what was held fixed.'),
    data: z.array(z.string()).optional().describe('Every finding: the number, where it came from (run id / metric / screenshot), what it is compared to, what it means.'),
    explanation: z.string().optional().describe('WHY the numbers are what they are — the mechanism in the code or data. Name files and functions. "It is slow" is not an explanation; say what is slow and why.'),
    judgment: z.array(z.object({ tag: z.enum(['keep', 'rethink', 'cut']), text: z.string(), because: z.string().optional() })).optional(),
    doubts: z.array(z.string()).optional().describe('Each names the specific thing (which counter, which stage), why it weakens the result, and what would fix it.'),
    next: z.array(z.string()).optional().describe('What the next run changes and which question it answers.'),
    evidence: z.array(z.string()).optional().describe('Files backing it: run records, screenshots, logs, source lines.') },
  safe(async a => json(tb.writeEntry(a.session_id, a))));

server.tool('testbed_open_question',
  'Open a question (one clear question ending in "?") or a topic (kind: topic) in records/questions, next number automatically. Owner defaults to Nik.',
  { session_id: z.string().optional(), question: z.string(), kind: z.enum(['question', 'topic']).optional(), owner: z.string().optional(),
    why: z.string().optional().describe('Why it matters and what would settle it.'), entries: z.array(z.string()).optional() },
  safe(async a => json(tb.openQuestion(a.session_id, a))));

server.tool('testbed_close_session',
  'Close the session: closes the window, finalises the log. Give a one-line summary of what was observed. Warns if nothing was recorded.',
  { session_id: z.string(), summary: z.string() }, safe(async a => json(await tb.close(a.session_id, a))));

server.tool('testbed_list_sessions', 'Open sessions and the most recent closed ones.', {}, safe(async () => json(tb.list())));

const bye = async () => { await tb.shutdown(); process.exit(0); };
process.on('SIGINT', bye); process.on('SIGTERM', bye); process.stdin.on('close', bye);
await server.connect(new StdioServerTransport());
