// Story Atom Testbed engine — the lab's own test harness (NOT the product MCP in src/mcp).
//
// One test session = one fresh project, one VISIBLE browser window on the research app, one append-only log.
// The window is on screen on purpose: the researcher watches the agent drive the test live.
//   open      → ensure the app server is up, create a FRESH project from the input, open the window on it
//   steer     → drive the app through window.__testbed (time window, select, radial, visibility, source mode, live analytics, replay)
//   observe   → state snapshots, screenshots, live telemetry (run records + browser console/errors), event feed
//   run       → run an allow-listed benchmark script; its output streams into the event feed
//   record    → write the run record through writeRunRecord() (validated, append-only), with the session's evidence attached
//   close     → close the window, finalise the session log, stop the server if we started it
//
// Everything a session does is logged to records/test-sessions/<session_id>/session.json.
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync, watch, readdirSync } from 'node:fs';
import { resolve, dirname, basename } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const APP_DIR = resolve(REPO, 'ui/navigator-app');
const SESSIONS = resolve(REPO, 'records/test-sessions');
const RUNS = resolve(REPO, 'records/runs');
const PORT = Number(process.env.TESTBED_PORT || 5178);
const BASE = `http://localhost:${PORT}`;
const EDGE = process.env.PDF_BROWSER || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';

// benchmark scripts an agent may launch inside a session (no arbitrary commands)
export const BENCHMARKS = {
  full_script: 'run_full_script_benchmark.js',
  assembly: 'run_assembly_benchmark.js',
  mcp: 'run_mcp_benchmark.js',
  schema_treatment: 'test_schema_treatment_eval.js',
  unpoisoned_schema: 'test_unpoisoned_schema.js',
  laya_prompting: 'test/laya_prompting.mjs',
  laya_name_directive: 'test/laya_name_directive.mjs',
  laya_person_choice: 'test/laya_person_choice.mjs',
  jev_cast_comparison: 'test/jev_cast_comparison.mjs',
  jev_stack: 'test/jev_stack.mjs',
  laya_clean_stack: 'test/laya_clean_stack.mjs',
};

export const NOTE_KINDS = ['observation', 'hypothesis', 'anomaly', 'decision', 'doubt'];
const NOTE_COLOUR = { observation: '#5cc8ff', hypothesis: '#b48cff', anomaly: '#ff5c6c', decision: '#3ddc84', doubt: '#ffb547' };
const nextId = (dir, re, fmt) => fmt(Math.max(0, ...readdirSync(dir).map(f => Number(f.match(re)?.[1] ?? 0))) + 1);
const stamp = () => new Date().toISOString().replace(/[-:]/g, '').replace(/\..+/, '').replace('T', '_');
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function up() { try { return (await fetch(`${BASE}/api/projects`)).ok; } catch { return false; } }

export class Testbed {
  constructor() { this.sessions = new Map(); this.server = null; this.browser = null; }

  // ── app server (vite dev server for ui/navigator-app); reused if already running
  async ensureServer() {
    if (await up()) return { started: false, url: BASE };
    if (!existsSync(resolve(APP_DIR, 'node_modules'))) throw new Error('ui/navigator-app has no node_modules — run `npm install` there first.');
    this.server = spawn('npx', ['vite', '--port', String(PORT), '--strictPort', '--open', 'false'], { cwd: APP_DIR, shell: true, stdio: 'ignore', windowsHide: true });
    for (let i = 0; i < 60; i++) { await sleep(500); if (await up()) return { started: true, url: BASE }; }
    throw new Error(`App server did not come up on ${BASE} within 30 s.`);
  }
  // visible window — never headless
  async ensureBrowser() {
    if (this.browser?.isConnected()) return this.browser;
    const { chromium } = await import('playwright-core');
    this.browser = await chromium.launch({ executablePath: EDGE, headless: false, args: ['--start-maximized'] });
    return this.browser;
  }

  get(id) { const s = this.sessions.get(id); if (!s) throw new Error(`No open session '${id}'. Open one with testbed_open_session.`); return s; }
  log(s, type, data = {}) {
    const ev = { seq: s.events.length, t: new Date().toISOString(), type, ...data };
    s.events.push(ev); this.save(s); return ev;
  }
  save(s) {
    const { page, ctx, watcher, ...rest } = s;
    writeFileSync(resolve(s.dir, 'session.json'), JSON.stringify(rest, null, 2));
  }

  // ── open: always a FRESH project, never an existing one
  async open({ name, source_path, text, purpose, stages, viewport = { width: 1600, height: 960 } }) {
    if (!purpose?.trim()) throw new Error('A session needs a purpose: the question this test is asking (see AGENT.md §7).');
    if (!source_path || text !== undefined) throw new Error('A clinical Testbed session requires an explicit source_path file. No defaults or inline source.');
    { const p = resolve(REPO, source_path); if (!existsSync(p)) throw new Error(`Source not found: ${source_path}`); text = readFileSync(p, 'utf-8'); }
    if (!text.trim()) throw new Error('Selected source file is empty.');
    const server = await this.ensureServer();
    const id = `ts_${stamp()}`, dir = resolve(SESSIONS, id);
    mkdirSync(resolve(dir, 'shots'), { recursive: true });
    const r = await fetch(`${BASE}/api/projects`, { method: 'POST', body: JSON.stringify({ name: name || `Test ${id}`, text, sourceName: source_path || 'inline text', stages }) });
    const proj = await r.json(); if (!r.ok) throw new Error(`Project creation failed: ${proj.error}`);
    const s = { id, dir, purpose, opened: new Date().toISOString(), closed: null, project: proj.id, graph_state: proj.state,
      source: source_path || 'inline text', chars: text.length, url: BASE, events: [], shots: [], recorded: [] };
    this.sessions.set(id, s);
    this.log(s, 'session_open', { purpose, project: proj.id, server_started: server.started });
    const browser = await this.ensureBrowser();
    s.ctx = await browser.newContext({ viewport }); s.page = await s.ctx.newPage();
    s.page.on('console', m => { if (['error', 'warning'].includes(m.type())) this.log(s, 'browser_' + m.type(), { text: m.text().slice(0, 500) }); });
    s.page.on('pageerror', e => this.log(s, 'browser_exception', { text: String(e).slice(0, 500) }));
    await s.page.goto(BASE);
    await s.page.waitForFunction(() => window.__testbed?.ready, null, { timeout: 30000 });
    const state = await s.page.evaluate(([p, st]) => window.__testbed.openProject(p, st), [proj.id, proj.state]);
    // live telemetry: any run record written while the session is open lands in the feed
    const before = new Set(existsSync(RUNS) ? readdirSync(RUNS) : []);
    s.watcher = watch(RUNS, (_, f) => {
      if (!f?.endsWith('.json') || before.has(f)) return; before.add(f);
      setTimeout(() => { try { const run = JSON.parse(readFileSync(resolve(RUNS, f), 'utf-8')); this.log(s, 'run_record', { file: f, run_id: run.run_id, label: run.label }); } catch {} }, 300);
    });
    this.log(s, 'project_loaded', { state: state.navigator });
    return { session_id: id, project: proj.id, graph_state: proj.state, app: BASE, state };
  }

  // ── steer: drive the app; every action is logged with the state it produced
  async steer(id, action, args = {}) {
    const s = this.get(id);
    const calls = {
      set_window: () => s.page.evaluate(a => window.__testbed.setWindow(a.center, a.span), args),
      select: () => s.page.evaluate(a => window.__testbed.select(a.node_id ?? null), args),
      radial: () => s.page.evaluate(a => window.__testbed.setRadial(!!a.on), args),
      visibility: () => s.page.evaluate(a => window.__testbed.setVisibility(a), args),
      source_mode: () => s.page.evaluate(a => window.__testbed.setSourceMode(a.mode), args),
      live_analytics: () => s.page.evaluate(a => window.__testbed.setLive(!!a.on), args),
      replay: () => s.page.evaluate(() => window.__testbed.replay()),
      list_nodes: () => s.page.evaluate(a => window.__testbed.nodes(a.scoped_only !== false), args),
    };
    if (!calls[action]) throw new Error(`Unknown steer action '${action}'. One of: ${Object.keys(calls).join(', ')}`);
    const t0 = performance.now(), out = await calls[action]();
    const ms = Math.round(performance.now() - t0);
    if (action !== 'list_nodes') this.log(s, 'steer', { action, args, ms, state: out?.navigator ?? out });
    return { action, ms, result: out };
  }

  // ── observe
  async state(id) { const s = this.get(id); return s.page.evaluate(() => window.__testbed.state()); }
  async screenshot(id, { target = 'full', label = '' } = {}) {
    const s = this.get(id);
    const sel = { full: null, graph: '#nav', panel: '#analytics:not(.hidden), #source' }[target];
    if (sel === undefined) throw new Error("target must be 'full', 'graph' or 'panel'");
    const n = String(s.shots.length + 1).padStart(3, '0');
    const file = resolve(s.dir, 'shots', `${n}_${target}${label ? '_' + label.replace(/[^a-z0-9]+/gi, '-') : ''}.png`);
    const buf = sel ? await s.page.locator(sel).first().screenshot({ path: file }) : await s.page.screenshot({ path: file });
    const rel = file.slice(REPO.length + 1).replace(/\\/g, '/');
    s.shots.push(rel); this.log(s, 'screenshot', { target, label, file: rel });
    return { file: rel, png_base64: buf.toString('base64') };
  }
  events(id, since = 0) { const s = this.get(id); return { events: s.events.slice(since), next: s.events.length }; }
  async telemetry(id) {
    const s = this.get(id);
    const runs = await (await fetch(`${BASE}/api/runs`)).json();
    const latest = runs.runs.at(-1);
    return {
      session: { id, purpose: s.purpose, project: s.project, opened: s.opened, screenshots: s.shots.length, events: s.events.length,
        errors: s.events.filter(e => e.type === 'browser_error' || e.type === 'browser_exception').length },
      app: await this.state(id),
      runs: { count: runs.runs.length, rejected: runs.invalid, latest: latest ? { run_id: latest.run.run_id, label: latest.run.label, verdict: latest.verdict } : null },
    };
  }

  // ── run: an allow-listed benchmark script; stdout/stderr stream into the event feed
  async runBenchmark(id, name, { timeout_s = 600 } = {}) {
    if (name === 'laya_clean_stack') return this.runSealedLayaStack(id, { timeout_s });
    const s = this.get(id), script = BENCHMARKS[name];
    if (!script) throw new Error(`Unknown benchmark '${name}'. One of: ${Object.keys(BENCHMARKS).join(', ')}`);
    this.log(s, 'benchmark_start', { name, script });
    const t0 = performance.now();
    const code = await new Promise(res => {
      const p = spawn(process.execPath, [script], { cwd: REPO, windowsHide: true, env: { ...process.env, TESTBED_SESSION: id, TESTBED_PROJECT: s.project } });
      const line = stream => d => String(d).split(/\r?\n/).filter(Boolean).forEach(text => this.log(s, 'benchmark_output', { name, stream, text: text.slice(0, 400) }));
      p.stdout.on('data', line('stdout')); p.stderr.on('data', line('stderr'));
      const kill = setTimeout(() => { p.kill(); this.log(s, 'benchmark_timeout', { name, timeout_s }); }, timeout_s * 1000);
      p.on('close', c => { clearTimeout(kill); res(c); });
    });
    const ms = Math.round(performance.now() - t0);
    this.log(s, 'benchmark_end', { name, exit_code: code, ms });
    return { name, exit_code: code, ms, tail: s.events.filter(e => e.type === 'benchmark_output' && e.name === name).slice(-25).map(e => e.text) };
  }

  // Dedicated clean LAYA benchmark. Routed through the sealed launcher and the Testbed logger.
  async runSealedLayaStack(id, { timeout_s = 600 } = {}) {
    const s = this.get(id), name = 'laya_clean_stack';
    if (!s.source || s.source === 'inline text') throw new Error('A clean test requires an explicit source_path file.');
    const source = resolve(REPO, s.source);
    if (!existsSync(source)) throw new Error('Explicit source file no longer exists.');
    const specPath = resolve(s.dir, 'sealed-spec.json');
    const test = 'test/laya_clean_stack.mjs';
    writeFileSync(specPath, JSON.stringify({ test, source, model: 'laya',
      question: 'Can live LAYA discover person names with detect, neutral word choice, validation and completeness while starting from raw source alone?' }, null, 2));
    this.log(s, 'benchmark_start', { name, script: test, launcher: 'src/sealed/run.mjs', source: s.source });
    await this.note(id, { kind: 'decision', text: 'Selected explicit source file ' + s.source + '. Run isolated LAYA cast-only detect, pick, validate, completeness sequence. No answer key, previous graph, or cast registry may enter inference.' });
    const t0 = performance.now();
    const output = await new Promise(resolveResult => {
      const p = spawn(process.execPath, ['src/sealed/run.mjs', specPath], { cwd: REPO, windowsHide: true });
      let stdout = '', stderr = '', timedOut = false;
      p.stdout.on('data', d => { stdout += String(d); });
      p.stderr.on('data', d => { stderr += String(d); });
      const timeout = setTimeout(() => { timedOut = true; p.kill(); this.log(s, 'benchmark_timeout', { name, timeout_s }); }, timeout_s * 1000);
      p.on('close', code => { clearTimeout(timeout); resolveResult({ code, stdout, stderr, timedOut }); });
      p.on('error', error => { clearTimeout(timeout); resolveResult({ code: 1, stdout, stderr: String(error), timedOut }); });
    });
    const ms = Math.round(performance.now() - t0);
    let manifest;
    try { manifest = JSON.parse(output.stdout.trim()); }
    catch { this.log(s, 'benchmark_end', { name, exit_code: output.code ?? 1, ms, error: 'Manifest parse failed' });
      await this.note(id, { kind: 'anomaly', text: 'Sealed launcher did not produce a readable manifest. Exit code ' + output.code + ', reason ' + output.stderr.slice(0, 200) });
      return { name, exit_code: 1, ms, reason: 'sealed launcher returned no valid manifest' }; }
    if (output.code !== 0 || !manifest.valid) {
      this.log(s, 'benchmark_end', { name, exit_code: output.code ?? 1, ms, invalid_reasons: manifest.invalid_reasons });
      await this.note(id, { kind: 'anomaly', text: 'Sealed LAYA inference failed or invalid: ' + (manifest.invalid_reasons ?? []).join('; ') });
      return { name, exit_code: 1, ms, sealed_run: manifest.id, invalid_reasons: manifest.invalid_reasons };
    }
    const { publishSealedStack } = await import('./sealed_stack_graph.mjs');
    const graph = publishSealedStack({ repo: REPO, project: s.project, manifest });
    s.graph_state = graph.graph_state;
    await s.page.evaluate(([project,state]) => window.__testbed.openProject(project,state), [s.project,s.graph_state]);
    const shot = await this.screenshot(id, { target: 'graph', label: 'laya-clean-stack' });
    await this.note(id, { kind: 'observation', text: 'Sealed LAYA completed ' + manifest.model_calls + ' recorded model calls across ' + graph.summary.timepoints + ' time points. Candidate-bearing points ' + graph.summary.points_with_names + ', accepted source-word assignments ' + graph.summary.name_assignments + ', graph nodes ' + graph.node_count + ', graph edges ' + graph.edge_count + '. Evidence: ' + manifest.id });
    await this.note(id, { kind: 'doubt', text: 'These are model candidate assignments, not ground-truth identities. The test has no answer-key access, uses 4-character estimated tokens, and any same-model validation/completeness judgments can share semantic biases.' });
    const label = 'LAYA · Clean cast multi-stack · Raw source';
    const record = { origin: 'testbed', label,
      question: 'Can LAYA discover and validate person names from only freshly loaded unstructured source by stacking detection, neutral word selection, validation and completeness?',
      change: 'Clean research baseline: isolated 25-estimated-token time points; cast-only detect, batched choice, name validation, completeness (maximum 3 candidates); no inherited cast or answer-key input.',
      input: { name: s.source, chars: manifest.source.chars, sha256: manifest.source.sha256 },
      model: 'convaiinnovations/laya', source_sha256: manifest.source.sha256,
      live_calls: { boundless_calls: manifest.model_calls, boundless_errors: graph.summary.errors },
      sealed_run: manifest.id,
      stages: { pregraph: { status: 'ran', duration_ms: manifest.ms, node_counts: { 'L4.characters': graph.node_count }, edge_count: graph.edge_count,
        metrics: { timepoints: { value: graph.summary.timepoints, unit: 'points' }, model_calls: { value: manifest.model_calls, unit: 'calls' },
          calls_failed: { value: graph.summary.errors, better: 'lower' }, positive_presence: { value: graph.summary.positive_presence },
          points_with_candidates: { value: graph.summary.points_with_names }, candidate_assignments: { value: graph.summary.name_assignments } },
        observations: ['Unverified model candidates only; no answer key accessed during inference.', 'Sealed manifest: ' + manifest.id + ', source sha256: ' + manifest.source.sha256],
        artifacts: [ 'records/sealed/' + manifest.id + '/manifest.json', 'records/sealed/' + manifest.id + '/evidence.jsonl',
          'records/sealed/' + manifest.id + '/result.json', shot.file ] },
        adjust: { status: 'not_reached' }, use: { status: 'not_reached' } } };
    const written = await this.record(id, record);
    this.log(s, 'benchmark_end', { name, exit_code: 0, ms, sealed_run: manifest.id, graph_state: s.graph_state, recorded: written.file });
    return { name, exit_code: 0, ms, sealed_run: manifest.id, graph_state: s.graph_state, record: written.file, summary: graph.summary, graph_nodes: graph.node_count, graph_edges: graph.edge_count };
  }

  // ── record: the ONLY way a session writes results — validated, append-only, evidence attached
  async record(id, record) {
    const s = this.get(id);
    const { writeRunRecord } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/records.js')).href);
    const full = { ...record, test_session: { session_id: id, project: s.project, graph_state: s.graph_state, source: s.source,
      screenshots: [...s.shots], log: `records/test-sessions/${id}/session.json` } };
    const path = writeRunRecord(full, RUNS);           // throws with the validator's reasons if the record is bad
    const rel = path.slice(REPO.length + 1).replace(/\\/g, '/');
    s.recorded.push(rel); this.log(s, 'recorded', { file: rel, label: record.label });
    return { file: rel };
  }

  // ── notes: the agent thinking out loud, in real time. Logged, appended to notes.md, and shown in the window.
  async note(id, { kind = 'observation', text, ref }) {
    const s = this.get(id);
    if (!NOTE_KINDS.includes(kind)) throw new Error(`kind must be one of ${NOTE_KINDS.join(', ')}`);
    const ev = this.log(s, 'note', { kind, text, ref });
    s.notes = s.notes ?? []; s.notes.push({ t: ev.t, kind, text, ref });
    this.writeNotes(s);
    await s.page?.evaluate(([k, t, c]) => {
      let box = document.getElementById('tb-notes');
      if (!box) { box = Object.assign(document.createElement('div'), { id: 'tb-notes' });
        box.style.cssText = 'position:fixed;right:316px;bottom:72px;z-index:99;width:360px;display:flex;flex-direction:column;gap:6px;pointer-events:none;font:12px/1.45 system-ui';
        document.body.appendChild(box); }
      const el = document.createElement('div');
      el.style.cssText = `background:#0f1529f0;border:1px solid ${c}88;border-left:3px solid ${c};border-radius:10px;padding:8px 10px;color:#e4e8f4;box-shadow:0 8px 24px #0008;transition:opacity .6s`;
      el.innerHTML = `<div style="font:700 9.5px system-ui;letter-spacing:.14em;color:${c};margin-bottom:2px">AGENT · ${k.toUpperCase()}</div>`;
      el.appendChild(document.createTextNode(t)); box.appendChild(el);
      while (box.children.length > 4) box.firstChild.remove();
      setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 700); }, 14000);
    }, [kind, text, NOTE_COLOUR[kind]]).catch(() => {});
    return { logged: ev.seq, kind };
  }
  writeNotes(s) {
    const L = [`# Test session ${s.id}`, '', `**Purpose:** ${s.purpose}  `, `**Project:** ${s.project} · **Source:** ${s.source}  `,
      `**Opened:** ${s.opened}${s.closed ? ` · **Closed:** ${s.closed}` : ' · *in progress*'}`, '', '## Live notes', ''];
    for (const n of s.notes ?? []) L.push(`- \`${n.t.slice(11, 19)}\` **${n.kind}** — ${n.text}${n.ref ? ` _(${n.ref})_` : ''}`);
    if (!(s.notes ?? []).length) L.push('_No notes taken._');
    const steers = s.events.filter(e => e.type === 'steer').length, errs = s.events.filter(e => e.type.startsWith('browser_')).length;
    L.push('', '## Session facts', '', `- Steers: ${steers} · Screenshots: ${s.shots.length} · Browser errors/warnings: ${errs}`);
    for (const f of s.shots) L.push(`- Screenshot: \`${f}\``);
    for (const f of s.recorded) L.push(`- Run record: \`${f}\``);
    for (const f of s.written ?? []) L.push(`- Wrote: \`${f}\``);
    if (s.summary) L.push('', '## Summary', '', s.summary);
    if (s.disclosure_gaps?.length) L.push('', '## Disclosure gaps at close', '', ...s.disclosure_gaps.map(g => `- ${g}`));
    writeFileSync(resolve(s.dir, 'notes.md'), L.join('\n') + '\n');
  }

  // ── lab knowledge: read what is already known; write entries and open questions in the lab's format
  async knowledge() {
    const { loadEntries, loadQuestions } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/records.js')).href);
    const e = loadEntries(resolve(REPO, 'records/entries')), q = loadQuestions(resolve(REPO, 'records/questions'));
    const pick = (x, k) => (Array.isArray(x) ? x : x?.[k] ?? []);
    return {
      entries: pick(e, 'entries').map(x => ({ id: x.id, title: x.title, status: x.status, summary: x.summary, runs: x.runs })),
      questions: pick(q, 'questions').map(x => ({ id: x.id, kind: x.kind, question: x.question, status: x.status, owner: x.owner })),
    };
  }
  writeEntry(sessionId, f) {
    // FULL DISCLOSURE standard (AGENT.md §8): a thin entry is rejected with every reason at once.
    const errs = [], thin = (x, n) => !x || String(x).trim().length < n;
    if (thin(f.title, 8)) errs.push('title: name what was judged.');
    if (thin(f.summary, 40)) errs.push('summary: one full sentence verdict (≥40 chars), not a headline.');
    if (thin(f.asked, 60)) errs.push('asked: the question in plain words and why it was asked (≥60 chars).');
    if (thin(f.method, 80)) errs.push('method: exactly how the test was run: input, settings, what was changed, what was held fixed (≥80 chars).');
    if ((f.data ?? []).length < 2) errs.push('data: at least 2 findings, each pointing at a number and where it came from.');
    for (const [i, d] of (f.data ?? []).entries()) if (!/\d/.test(d) || d.length < 40) errs.push(`data[${i}]: must cite a number and its source (run id, metric, screenshot), and say what it means (≥40 chars).`);
    if (thin(f.explanation, 120)) errs.push('explanation: WHY the numbers are what they are: the mechanism, what in the code or data causes it (≥120 chars). "It is slow" is not an explanation.');
    if (!(f.judgment ?? []).length) errs.push('judgment: at least one keep/rethink/cut item.');
    for (const [i, j] of (f.judgment ?? []).entries()) if (thin(j.text, 40) || thin(j.because, 40)) errs.push(`judgment[${i}]: needs text AND because (the reasoning, ≥40 chars each).`);
    if (!(f.doubts ?? []).length) errs.push('doubts: list what weakens the result. "Untrustworthy counter" must say which counter, why, and what it would take to fix.');
    for (const [i, d] of (f.doubts ?? []).entries()) if (thin(d, 50)) errs.push(`doubts[${i}]: name the specific thing and why it undermines the result (≥50 chars).`);
    if (!(f.next ?? []).length) errs.push('next: what the next run should change, and which question it answers.');
    if (!(f.evidence ?? []).length && !sessionId) errs.push('evidence: list the files that back this (run records, screenshots, logs), or write it inside a session.');
    // never blocks: the entry is written, and the gaps come back as coaching so the agent can amend it
    const id = nextId(resolve(REPO, 'records/entries'), /^ENTRY_(\d+)\.md$/, n => `ENTRY_${String(n).padStart(3, '0')}`);
    const st = f.status ?? 'open'; if (!['keep', 'rethink', 'cut', 'open'].includes(st)) throw new Error('status: keep | rethink | cut | open');
    const list = a => (a?.length ? a.map(x => `- ${x}`).join('\n') : '- —');
    const body = `---\nid: ${id}\ntitle: ${f.title}\ndate: ${new Date().toISOString().slice(0, 10)}\nstatus: ${st}\nruns: [${(f.runs ?? []).join(', ')}]\nauthor: ${f.author ?? 'testbed agent'}\nsummary: ${f.summary}\n${sessionId ? `session: ${sessionId}\n` : ''}---\n\n## What we asked\n${f.asked ?? '—'}\n\n## How it was run\n${f.method ?? '—'}\n\n## What the data shows\n${list(f.data)}\n\n## Why (mechanism)\n${f.explanation ?? '—'}\n\n## Judgment\n${(f.judgment ?? []).map(j => `- [${j.tag}] ${j.text}${j.because ? `\n  - Because: ${j.because}` : ''}`).join('\n') || '- [open] Not judged yet.'}\n\n## Doubts\n${list(f.doubts)}\n\n## Next\n${list(f.next)}\n\n## Evidence\n${list(f.evidence)}\n${this.sessionTrail(sessionId)}`;
    const rel = `records/entries/${id}.md`; writeFileSync(resolve(REPO, rel), body);
    this.track(sessionId, rel, 'entry_written', { id, title: f.title, gaps: errs.length });
    return { id, file: rel, ...(errs.length ? { disclosure_gaps: errs, coaching: `Written, but ${errs.length} gaps against the full-disclosure standard (AGENT.md §8). A reader should never have to ask "why?" or "which one?". Edit ${rel} to close them.` } : { disclosure: 'complete' }) };
  }
  openQuestion(sessionId, f) {
    if (!f.question?.trim().endsWith('?')) throw new Error('A question must be one clear question ending in "?".');
    const id = nextId(resolve(REPO, 'records/questions'), /^Q(\d+)\.md$/, n => `Q${String(n).padStart(3, '0')}`);
    const body = `---\nid: ${id}\nkind: ${f.kind ?? 'question'}\nquestion: ${f.question}\nraised: ${new Date().toISOString().slice(0, 10)}\nstatus: open\nowner: ${f.owner ?? 'Nik'}\nentries: [${(f.entries ?? []).join(', ')}]\nanswer: \n${sessionId ? `session: ${sessionId}\n` : ''}---\n${f.why ?? ''}\n`;
    const rel = `records/questions/${id}.md`; writeFileSync(resolve(REPO, rel), body);
    this.track(sessionId, rel, 'question_opened', { id, question: f.question });
    return { id, file: rel };
  }
  // the full, unedited trail of the session, embedded in the entry so nothing is summarised away
  sessionTrail(sessionId) {
    const s = sessionId && this.sessions.get(sessionId); if (!s) return '';
    const L = ['', `## Session trail (${s.id}, unedited)`, '', `Purpose: ${s.purpose}`, `Project: ${s.project} · Source: ${s.source} (${s.chars} chars)`, ''];
    for (const e of s.events) {
      const t = e.t.slice(11, 19);
      if (e.type === 'note') L.push(`- \`${t}\` **${e.kind}**: ${e.text}${e.ref ? ` _(${e.ref})_` : ''}`);
      else if (e.type === 'steer') L.push(`- \`${t}\` steer \`${e.action}\` ${JSON.stringify(e.args)} → ${e.ms} ms, window ${e.state?.window?.lo}–${e.state?.window?.hi}, ${e.state?.inScope} nodes in scope${e.state?.selected ? `, selected ${e.state.selected.label}` : ''}`);
      else if (e.type === 'screenshot') L.push(`- \`${t}\` screenshot \`${e.file}\``);
      else if (e.type.startsWith('browser_')) L.push(`- \`${t}\` **${e.type}**: ${e.text}`);
      else if (e.type === 'benchmark_end') L.push(`- \`${t}\` benchmark \`${e.name}\` exited ${e.exit_code} after ${e.ms} ms`);
      else if (e.type === 'benchmark_timeout') L.push(`- \`${t}\` **benchmark timeout** \`${e.name}\` at ${e.timeout_s} s`);
      else if (['recorded', 'run_record', 'entry_written', 'question_opened'].includes(e.type)) L.push(`- \`${t}\` ${e.type} \`${e.file}\``);
    }
    return L.join('\n') + '\n';
  }
  track(sessionId, rel, type, data) {
    if (!sessionId || !this.sessions.has(sessionId)) return;
    const s = this.sessions.get(sessionId); s.written = s.written ?? []; s.written.push(rel); this.log(s, type, { file: rel, ...data }); this.writeNotes(s);
  }

  // ── close: finalise the log; the window closes, the app server stops only if this engine started it
  async close(id, { summary = '' } = {}) {
    const s = this.get(id);
    const notes = (s.notes ?? []).length, steers = s.events.filter(e => e.type === 'steer').length;
    const errs = s.events.filter(e => e.type === 'browser_error' || e.type === 'browser_exception').length;
    const anomalies = (s.notes ?? []).filter(n => n.kind === 'anomaly').length;
    const problems = [];
    if (summary.trim().length < 80) problems.push('summary: say what was tested, what was seen, and the verdict (≥80 chars).');
    if (notes < Math.max(3, Math.ceil(steers / 2))) problems.push(`notes: ${notes} notes for ${steers} steers. Note what each important state showed before closing.`);
    if (errs > anomalies) problems.push(`${errs} browser errors but only ${anomalies} anomaly notes. Explain every error.`);
    // never blocks: closes anyway, gaps are logged into the notes and returned as coaching
    s.watcher?.close(); await s.ctx?.close().catch(() => {});
    s.closed = new Date().toISOString(); s.summary = summary; s.disclosure_gaps = problems;
    this.log(s, 'session_close', { summary, recorded: s.recorded.length, screenshots: s.shots.length, gaps: problems });
    this.writeNotes(s);
    this.sessions.delete(id);
    if (!this.sessions.size) await this.shutdown();
    return { ...(problems.length ? { disclosure_gaps: problems, coaching: 'Closed, but the notes are thinner than the standard (AGENT.md §8). Add what is missing to notes.md and the entry now, while you still remember.' } : {}), session_id: id, log: `records/test-sessions/${id}/session.json`, notes: `records/test-sessions/${id}/notes.md`, written: s.written ?? [], recorded: s.recorded, screenshots: s.shots.length, unrecorded: !s.recorded.length };
  }
  list() {
    const open = [...this.sessions.values()].map(s => ({ id: s.id, purpose: s.purpose, project: s.project, opened: s.opened, events: s.events.length }));
    const past = existsSync(SESSIONS) ? readdirSync(SESSIONS).filter(d => !this.sessions.has(d)).sort().slice(-20) : [];
    return { open, recent_closed: past };
  }
  async shutdown() {
    await this.browser?.close().catch(() => {}); this.browser = null;
    if (this.server) { spawn('taskkill', ['/pid', String(this.server.pid), '/T', '/F'], { windowsHide: true }); this.server = null; }
  }
}
