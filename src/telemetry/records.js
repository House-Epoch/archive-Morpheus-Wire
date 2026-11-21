// Story Atom research records — the single source of truth for the report.
//
//   records/runs/*.json        mechanical run records (written by harness code, never by hand)
//   records/entries/*.md       hand-written agent/researcher judgments, one per entry
//   records/questions/*.md     open questions (and their answers once resolved)
//
// See AGENT.md for the rules. This module validates all three and refuses bad data
// instead of filling gaps with invented defaults.

import { readFileSync, readdirSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { execSync } from 'node:child_process';

export const RUN_SCHEMA = 'storyatom.run/v1';
export const STAGES = ['pregraph', 'adjust', 'use'];
export const STAGE_LABELS = { pregraph: 'Temporal pass', adjust: 'Graph repair', use: 'Graph fidelity' };
export const STAGE_STATUS = ['ran', 'failed', 'skipped', 'not_reached'];
export const ENTRY_STATUS = ['keep', 'rethink', 'cut', 'open'];
export const QUESTION_STATUS = ['open', 'answered', 'dropped'];

// ---------------------------------------------------------------- run records

export function validateRun(r) {
  const errs = [];
  if (!r || typeof r !== 'object') return ['record is not an object'];
  if (r.schema !== RUN_SCHEMA) errs.push(`schema must be "${RUN_SCHEMA}"`);
  for (const k of ['run_id', 'timestamp', 'label', 'question', 'change']) {
    if (!r[k] || typeof r[k] !== 'string') errs.push(`${k} is required (non-empty string)`);
  }
  if (r.timestamp && isNaN(Date.parse(r.timestamp))) errs.push('timestamp must be ISO-8601');
  if (!r.stages || typeof r.stages !== 'object') {
    errs.push('stages is required');
    return errs;
  }
  for (const s of STAGES) {
    const st = r.stages[s];
    if (!st) { errs.push(`stages.${s} is required (use {"status":"not_reached"})`); continue; }
    if (!STAGE_STATUS.includes(st.status)) errs.push(`stages.${s}.status must be one of ${STAGE_STATUS.join(', ')}`);
    if (st.status === 'ran' || st.status === 'failed') {
      if (typeof st.duration_ms !== 'number') errs.push(`stages.${s}.duration_ms is required when the stage ran`);
    }
    if (st.node_counts !== undefined) {
      if (typeof st.node_counts !== 'object' || Array.isArray(st.node_counts)) errs.push(`stages.${s}.node_counts must be an object {type: count}`);
      else for (const [t, n] of Object.entries(st.node_counts)) if (typeof n !== 'number') errs.push(`stages.${s}.node_counts.${t} must be a number`);
    }
    if (st.edge_count !== undefined && typeof st.edge_count !== 'number') errs.push(`stages.${s}.edge_count must be a number`);
    if (st.metrics !== undefined) {
      for (const [k, m] of Object.entries(st.metrics)) {
        if (!m || typeof m !== 'object' || typeof m.value !== 'number') errs.push(`stages.${s}.metrics.${k} must be {value:number, unit?, better?}`);
        else if (m.better !== undefined && !['higher', 'lower'].includes(m.better)) errs.push(`stages.${s}.metrics.${k}.better must be "higher" or "lower"`);
      }
    }
    if (st.accuracy !== undefined) {
      const a = st.accuracy;
      if (typeof a.checked !== 'number' || typeof a.correct !== 'number' || typeof a.key !== 'string') errs.push(`stages.${s}.accuracy must be {key:string, checked:number, correct:number}`);
    }
    for (const arr of ['observations', 'artifacts']) {
      if (st[arr] !== undefined && !Array.isArray(st[arr])) errs.push(`stages.${s}.${arr} must be an array of strings`);
    }
  }
  return errs;
}

function gitInfo() {
  try {
    return {
      commit: execSync('git rev-parse --short HEAD', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim(),
      branch: execSync('git rev-parse --abbrev-ref HEAD', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim(),
    };
  } catch {
    return { commit: null, branch: null };
  }
}

/** The ONLY supported way for harness code to save a run. Throws on invalid data. */
export function writeRunRecord(record, dir = 'records/runs') {
  const r = { schema: RUN_SCHEMA, timestamp: new Date().toISOString(), ...gitInfo(), ...record };
  if (!r.run_id) r.run_id = `run_${r.timestamp.replace(/[-:.TZ]/g, '').slice(0, 14)}`;
  r.stages = { ...(r.stages || {}) };
  for (const s of STAGES) if (!r.stages[s]) r.stages[s] = { status: 'not_reached' };
  const errs = validateRun(r);
  if (errs.length) throw new Error('Run record rejected:\n - ' + errs.join('\n - '));
  mkdirSync(dir, { recursive: true });
  const p = resolve(dir, `${r.run_id}.json`);
  if (existsSync(p)) throw new Error(`Run ${r.run_id} already exists — run records are append-only`);
  writeFileSync(p, JSON.stringify(r, null, 2));
  // Deterministic: every saved run rebuilds the PDF report. Not optional, not agent-triggered.
  if (process.env.STORYATOM_NO_AUTOREPORT !== '1') {
    try { execSync('node scripts/report.js', { stdio: ['ignore', 'ignore', 'inherit'] }); }
    catch (e) { console.error(`[records] run saved, but PDF rebuild FAILED: ${e.message}`); }
  }
  return p;
}

export function loadRuns(dir) {
  const runs = [], invalid = [];
  if (!existsSync(dir)) return { runs, invalid };
  for (const f of readdirSync(dir).filter(f => f.endsWith('.json')).sort()) {
    let r;
    try { r = JSON.parse(readFileSync(join(dir, f), 'utf-8')); }
    catch { invalid.push({ file: f, errors: ['not valid JSON'] }); continue; }
    const errs = validateRun(r);
    if (errs.length) invalid.push({ file: f, errors: errs });
    else runs.push(r);
  }
  runs.sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
  return { runs, invalid };
}

// ---------------------------------------------------------- markdown records

export function parseFrontmatter(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!m) return { meta: null, body: text };
  const meta = {};
  for (const line of m[1].split(/\r?\n/)) {
    const kv = line.match(/^([A-Za-z_]+):\s*(.*)$/);
    if (!kv) continue;
    let v = kv[2].trim();
    if (/^\[.*\]$/.test(v)) v = v.slice(1, -1).split(',').map(s => s.trim().replace(/^["']|["']$/g, '')).filter(Boolean);
    else v = v.replace(/^["']|["']$/g, '');
    meta[kv[1]] = v;
  }
  return { meta, body: m[2].trim() };
}

function loadMarkdown(dir, check) {
  const items = [], invalid = [];
  if (!existsSync(dir)) return { items, invalid };
  for (const f of readdirSync(dir).filter(f => f.endsWith('.md') && !f.startsWith('_')).sort()) {
    const { meta, body } = parseFrontmatter(readFileSync(join(dir, f), 'utf-8'));
    const errs = meta ? check(meta) : ['missing --- frontmatter --- block'];
    if (errs.length) invalid.push({ file: f, errors: errs });
    else items.push({ ...meta, body, file: f });
  }
  return { items, invalid };
}

export function loadEntries(dir) {
  const { items, invalid } = loadMarkdown(dir, m => {
    const e = [];
    for (const k of ['id', 'title', 'date', 'status', 'summary']) if (!m[k]) e.push(`${k} is required`);
    if (m.status && !ENTRY_STATUS.includes(m.status)) e.push(`status must be one of ${ENTRY_STATUS.join(', ')}`);
    if (m.runs !== undefined && !Array.isArray(m.runs)) e.push('runs must be a [list] of run_ids');
    return e;
  });
  for (const it of items) it.runs = it.runs || [];
  items.sort((a, b) => String(b.id).localeCompare(String(a.id)));
  return { entries: items, invalid };
}

export function loadQuestions(dir) {
  const { items, invalid } = loadMarkdown(dir, m => {
    const e = [];
    for (const k of ['id', 'question', 'raised', 'status']) if (!m[k]) e.push(`${k} is required`);
    if (m.status && !QUESTION_STATUS.includes(m.status)) e.push(`status must be one of ${QUESTION_STATUS.join(', ')}`);
    if (m.status === 'answered' && !m.answer) e.push('answer is required when status is answered');
    if (m.kind !== undefined && !['question', 'topic'].includes(m.kind)) e.push('kind must be "question" or "topic"');
    return e;
  });
  const order = { open: 0, answered: 1, dropped: 2 };
  items.sort((a, b) => order[a.status] - order[b.status] || String(a.id).localeCompare(String(b.id)));
  return { questions: items, invalid };
}
