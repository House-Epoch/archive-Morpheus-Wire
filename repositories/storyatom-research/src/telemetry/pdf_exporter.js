// Story Atom Research Dossier — deterministic renderer.
//
// Every number on every page comes from records/runs/*.json. Nothing is typed into
// this template. The only hand-written content is records/entries/*.md and
// records/questions/*.md, and those are rendered in clearly marked boxes.
// Missing data is shown as "—" or "not recorded", never replaced with a default.

import { writeFileSync, existsSync, readdirSync, readFileSync, mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import { loadRuns, loadEntries, loadQuestions, STAGES, STAGE_LABELS } from './records.js';

const BROWSER = process.env.PDF_BROWSER || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const VOLUME_SIZE = 25;               // runs per PDF volume; a full volume is frozen to docs/archive/ and a new one starts
const REGRESSION_THRESHOLD = 0.10;    // a metric moving 10%+ the wrong way flags WATCH
const ACCURACY_FLOOR = 0.80;          // accuracy below 80% flags WATCH

const esc = v => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const fmt = n => (typeof n === 'number' ? n.toLocaleString('en-US') : '—');
const sum = o => Object.values(o || {}).reduce((a, b) => a + (typeof b === 'number' ? b : 0), 0);
const ran = st => !!st && (st.status === 'ran' || st.status === 'failed');
const levelOf = t => { const m = String(t).match(/^L([1-6])(?![0-9])/); return m ? `L${m[1]}` : 'Unassigned'; };
// Times shown in Phoenix time (America/Phoenix, MST year-round, no DST). Records stay stored in UTC.
const stamp = ts => {
  const d = new Date(ts); if (!ts || isNaN(d)) return '—';
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/Phoenix', year: 'numeric', month: '2-digit', day: '2-digit', hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true }).formatToParts(d).map(x => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second} ${p.dayPeriod} Phoenix`;
};

// ------------------------------------------------------------------ analysis

function stageTotals(run) {
  return STAGES.map(s => {
    const st = run.stages[s];
    return {
      stage: s,
      status: st.status,
      nodes: ran(st) && st.node_counts ? sum(st.node_counts) : null,
      edges: ran(st) && typeof st.edge_count === 'number' ? st.edge_count : null,
      ms: ran(st) ? st.duration_ms : null,
    };
  });
}
const finalNodes = run => { const t = stageTotals(run).filter(x => x.nodes !== null); return t.length ? t[t.length - 1].nodes : null; };
const totalMs = run => STAGES.reduce((a, s) => a + (ran(run.stages[s]) ? run.stages[s].duration_ms : 0), 0);

function priorMetric(runs, idx, stage, key) {
  for (let i = idx - 1; i >= 0; i--) { const m = runs[i].stages[stage]?.metrics?.[key]; if (m) return m.value; }
  return null;
}

function metricRows(runs, idx, stage) {
  const st = runs[idx].stages[stage];
  return Object.entries(st.metrics || {}).map(([k, m]) => {
    const prev = priorMetric(runs, idx, stage, k);
    let delta = 'first', cls = '';
    if (prev !== null) {
      if (prev === 0) delta = m.value === 0 ? '0%' : 'new';
      else {
        const d = (m.value - prev) / Math.abs(prev);
        delta = `${d >= 0 ? '+' : ''}${(d * 100).toFixed(1)}%`;
        if (m.better && Math.abs(d) >= REGRESSION_THRESHOLD) cls = (m.better === 'higher' ? d > 0 : d < 0) ? 'good' : 'bad';
      }
    }
    return { k, value: m.value, unit: m.unit || '', note: m.note || '', prev, delta, cls };
  });
}

export function verdict(runs, idx) {
  const r = runs[idx], reasons = [];
  for (const s of STAGES) {
    const st = r.stages[s];
    if (st.status === 'failed') reasons.push({ level: 'fail', text: `${STAGE_LABELS[s]} failed${st.error ? ': ' + st.error : ''}` });
    if (!ran(st)) continue;
    for (const row of metricRows(runs, idx, s)) if (row.cls === 'bad') reasons.push({ level: 'watch', text: `${STAGE_LABELS[s]} · ${row.k} moved ${row.delta} (wrong direction)` });
    if (st.accuracy) {
      const a = st.accuracy.checked ? st.accuracy.correct / st.accuracy.checked : 0;
      if (a < ACCURACY_FLOOR) reasons.push({ level: 'watch', text: `${STAGE_LABELS[s]} accuracy ${(a * 100).toFixed(0)}% against ${st.accuracy.key}` });
    } else reasons.push({ level: 'note', text: `${STAGE_LABELS[s]}: no answer-key check recorded — results are unverified` });
  }
  const v = reasons.some(x => x.level === 'fail') ? 'fail' : reasons.some(x => x.level === 'watch') ? 'watch' : 'pass';
  return { v, reasons };
}

// ------------------------------------------------------------------ markdown (entries/questions only)

function md(src) {
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`(.+?)`/g, '<code>$1</code>');
  const tag = s => {
    const t = s.match(/^\[(keep|rethink|cut)\]\s*(.*)$/i);
    return t ? `<span class="hl ${t[1].toLowerCase()}">${t[1].toUpperCase()}</span> ${inline(t[2])}` : inline(s);
  };
  const out = []; let list = false;
  for (const raw of String(src || '').split(/\r?\n/)) {
    const line = raw.trimEnd();
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    const li = line.match(/^\s*[-*]\s+(.*)$/);
    if (!li && list) { out.push('</ul>'); list = false; }
    if (h) { out.push(`<h5>${inline(h[2])}</h5>`); continue; }
    if (li) { if (!list) { out.push('<ul>'); list = true; } out.push(`<li>${tag(li[1])}</li>`); continue; }
    if (line.trim()) out.push(`<p>${tag(line)}</p>`);
  }
  if (list) out.push('</ul>');
  return out.join('\n');
}

// ------------------------------------------------------------------ charts (pure SVG)

function towerSvg(counts) {
  const by = {};
  for (const [t, n] of Object.entries(counts || {})) (by[levelOf(t)] ||= []).push([t, n]);
  const levels = ['L6', 'L5', 'L4', 'L3', 'L2', 'L1'];           // L1 sits at the bottom, nearest time
  if (by.Unassigned) levels.push('Unassigned');
  const tot = l => (by[l] || []).reduce((a, [, n]) => a + n, 0);
  const max = Math.max(1, ...levels.map(tot));
  const W = 340, rowH = 20, track = W - 130;
  const rows = levels.map((l, i) => {
    const y = 4 + i * rowH, t = tot(l), bw = t ? Math.max(3, (t / max) * track) : 0;
    return `<text x="0" y="${y + 13}" class="lbl">${l}</text>`
      + `<rect x="78" y="${y + 3}" width="${track}" height="13" class="track"/>`
      + (t ? `<rect x="78" y="${y + 3}" width="${bw}" height="13" class="${l === 'Unassigned' ? 'warn' : 'fill'}"/>` : '')
      + `<text x="${W - 4}" y="${y + 13}" class="num" text-anchor="end">${t ? fmt(t) : 'empty'}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${levels.length * rowH + 8}" width="100%">${rows.join('')}</svg>`;
}

function funnelSvg(run) {
  const t = stageTotals(run), max = Math.max(1, ...t.map(x => x.nodes || 0));
  const W = 340, H = 128, bw = 76, gap = (W - 3 * bw) / 4;
  const parts = t.map((x, i) => {
    const X = gap + i * (bw + gap), h = x.nodes ? (x.nodes / max) * 78 : 0;
    const cls = x.status === 'failed' ? 'bad' : x.nodes === null ? 'off' : 'fill';
    const label = x.status === 'ran' || x.status === 'failed' ? (x.nodes === null ? 'no counts' : fmt(x.nodes)) : x.status.replace('_', ' ');
    let s = `<rect x="${X}" y="${98 - Math.max(h, 2)}" width="${bw}" height="${Math.max(h, 2)}" class="${cls}"/>`
      + `<text x="${X + bw / 2}" y="${92 - h}" class="num" text-anchor="middle">${label}</text>`
      + `<text x="${X + bw / 2}" y="112" class="lbl" text-anchor="middle">${STAGE_LABELS[x.stage]}</text>`
      + `<text x="${X + bw / 2}" y="123" class="sub" text-anchor="middle">${x.ms !== null ? fmt(x.ms) + ' ms' : ''}</text>`;
    const p = t[i - 1];
    if (i > 0 && p.nodes && x.nodes !== null) {
      const d = Math.round(((x.nodes - p.nodes) / p.nodes) * 100);
      s += `<text x="${X - gap / 2}" y="54" class="delta ${d < 0 ? 'neg' : 'pos'}" text-anchor="middle">${d > 0 ? '+' : ''}${d}%</text>`;
    }
    return s;
  });
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${parts.join('')}</svg>`;
}

function lineSvg(values, firstLabel, lastLabel, unit) {
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => v !== null);
  if (!pts.length) return '<div class="empty">No data recorded yet</div>';
  const W = 340, H = 110, max = Math.max(1, ...pts.map(p => p[1])), n = Math.max(values.length - 1, 1);
  const xy = ([i, v]) => [24 + (i * (W - 48)) / n, 88 - (v / max) * 72];
  const path = pts.map((p, k) => { const [x, y] = xy(p); return `${k ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`; }).join(' ');
  const dots = pts.map((p, k) => {
    const [x, y] = xy(p), last = k === pts.length - 1;
    return `<circle cx="${x}" cy="${y}" r="${last ? 4 : 2.5}" class="${last ? 'dot-now' : 'dot'}"/>`
      + (last ? `<text x="${x}" y="${y - 8}" class="num" text-anchor="end">${fmt(p[1])}${unit}</text>` : '');
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" width="100%"><line x1="24" y1="88" x2="${W - 24}" y2="88" class="axis"/>`
    + `<path d="${path}" class="line"/>${dots}`
    + `<text x="24" y="104" class="sub">${esc(firstLabel)}</text><text x="${W - 24}" y="104" class="sub" text-anchor="end">${esc(lastLabel)}</text></svg>`;
}

// ------------------------------------------------------------------ sections

const chip = (v, text) => `<span class="chip ${v}">${esc(text || v.toUpperCase())}</span>`;
const STATUS_TEXT = { keep: 'KEEP', rethink: 'RE-STRATEGISE', cut: 'CUT', open: 'UNDECIDED' };

function stageCard(run, s) {
  const st = run.stages[s];
  if (!ran(st)) return `<div class="stage off"><div class="stage-h">${STAGE_LABELS[s]}</div><div class="big">${esc(st.status.replace('_', ' '))}</div></div>`;
  const acc = st.accuracy ? `${Math.round((st.accuracy.correct / Math.max(st.accuracy.checked, 1)) * 100)}% <span class="sub">(${st.accuracy.correct}/${st.accuracy.checked})</span>` : '<span class="warn-t">no answer key</span>';
  return `<div class="stage ${st.status === 'failed' ? 'bad' : ''}">
    <div class="stage-h">${STAGE_LABELS[s]} ${st.status === 'failed' ? chip('fail', 'FAILED') : ''}</div>
    <div class="kv"><span>Time</span><b>${fmt(st.duration_ms)} ms</b></div>
    <div class="kv"><span>Nodes</span><b>${st.node_counts ? fmt(sum(st.node_counts)) : '—'}</b></div>
    <div class="kv"><span>Edges</span><b>${fmt(st.edge_count)}</b></div>
    <div class="kv"><span>Accuracy</span><b>${acc}</b></div>
    <div class="kv"><span>Cost</span><b>${typeof st.cost_usd === 'number' ? '$' + st.cost_usd.toFixed(4) : '—'}</b></div>
  </div>`;
}

function stageDetail(runs, idx, s) {
  const st = runs[idx].stages[s];
  if (!ran(st)) return `<div class="block"><h3>${STAGE_LABELS[s]} <span class="sub">— ${esc(st.status.replace('_', ' '))}</span></h3></div>`;
  const rows = metricRows(runs, idx, s);
  const types = Object.entries(st.node_counts || {}).sort((a, b) => a[0].localeCompare(b[0]));
  return `<div class="block">
    <h3>${STAGE_LABELS[s]} <span class="sub">— ${fmt(st.duration_ms)} ms</span></h3>
    <div class="two">
      <div>
        <h4>Metrics</h4>
        ${rows.length ? `<table><tr><th>Metric</th><th>Value</th><th>Prior</th><th>Δ</th></tr>
          ${rows.map(r => `<tr><td>${esc(r.k)}${r.note ? `<div class="sub">${esc(r.note)}</div>` : ''}</td><td>${fmt(r.value)} ${esc(r.unit)}</td><td>${fmt(r.prev)}</td><td class="${r.cls}">${r.delta}</td></tr>`).join('')}
        </table>` : '<div class="empty">No metrics recorded</div>'}
        ${st.accuracy ? `<h4>Answer-key check</h4><div>${st.accuracy.correct} of ${st.accuracy.checked} correct against <code>${esc(st.accuracy.key)}</code></div>` : ''}
      </div>
      <div>
        <h4>Node counts by type</h4>
        ${types.length ? `<table><tr><th>Type</th><th>Level</th><th>Count</th></tr>${types.map(([t, n]) => `<tr><td><code>${esc(t)}</code></td><td>${levelOf(t)}</td><td>${fmt(n)}</td></tr>`).join('')}</table>` : '<div class="empty">No node counts recorded</div>'}
      </div>
    </div>
    ${st.observations?.length ? `<h4>Harness observations</h4><ul>${st.observations.map(o => `<li>${esc(o)}</li>`).join('')}</ul>` : ''}
    ${st.error ? `<div class="err">Error: ${esc(st.error)}</div>` : ''}
    ${st.artifacts?.length ? `<div class="sub">Artifacts: ${st.artifacts.map(a => `<code>${esc(a)}</code>`).join(' · ')}</div>` : ''}
  </div>`;
}

function entryBox(e) {
  return `<div class="entry ${e.status}">
    <div class="entry-h"><div><span class="eid">${esc(e.id)}</span> ${esc(e.title)}</div>${chip(e.status, STATUS_TEXT[e.status])}</div>
    <div class="sub">${esc(e.date)}${e.author ? ' · ' + esc(e.author) : ''}${e.runs.length ? ' · runs: ' + e.runs.map(r => `<code>${esc(r)}</code>`).join(', ') : ' · <span class="warn-t">no linked run record</span>'}</div>
    <div class="summary">${esc(e.summary)}</div>
    <div class="md">${md(e.body)}</div>
  </div>`;
}

function runLogCard(runs, i) {
  const r = runs[i], v = verdict(runs, i).v;
  return `<div class="logcard">
    <div class="entry-h"><div><code>${esc(r.run_id)}</code> <span class="sub">${stamp(r.timestamp)}${r.commit ? ' · ' + esc(r.commit) : ''}</span></div>${chip(v)}</div>
    <div class="label" style="font-size:10.5px">${esc(r.label || 'UNLABELLED TEST')}</div>
    <div><b>Q:</b> ${esc(r.question)}</div><div><b>Changed:</b> ${esc(r.change)}</div>
    <div class="strip">${stageTotals(r).map(x => `<span class="seg ${x.status}">${STAGE_LABELS[x.stage]}: ${x.ms !== null ? fmt(x.ms) + ' ms' : x.status.replace('_', ' ')}${x.nodes !== null ? ' · ' + fmt(x.nodes) + ' nodes' : ''}</span>`).join('')}</div>
  </div>`;
}

function legacyTable(dir) {
  if (!existsSync(dir)) return '';
  const rows = readdirSync(dir).filter(f => f.endsWith('.json')).sort().map(f => {
    try { const j = JSON.parse(readFileSync(join(dir, f), 'utf-8')); return [f, j.timestamp, j.stage, j.total_duration_ms ?? j.duration_ms]; }
    catch { return [f, null, 'unreadable', null]; }
  });
  if (!rows.length) return '';
  return `<h2>Legacy records (before schema v1 — not validated)</h2>
    <div class="sub">Shown as-is from <code>benchmarks/runs/</code>. These used five different shapes, so they are not compared or charted.</div>
    <table class="tight"><tr><th>File</th><th>Timestamp</th><th>Stage label</th><th>Duration</th></tr>
    ${rows.map(([f, t, s, d]) => `<tr><td><code>${esc(f)}</code></td><td>${t ? stamp(t) : '—'}</td><td>${esc(s || '—')}</td><td>${typeof d === 'number' ? fmt(d) + ' ms' : '—'}</td></tr>`).join('')}</table>`;
}

// ------------------------------------------------------------------ document

// One run's complete report: dated run bar, dashboard, and analytical breakdown.
// The newest run renders this at the top; every prior run keeps the same full report further down.
function runReport(runs, i, entries, opts = {}) {
  const run = runs[i], v = verdict(runs, i);
  const linked = entries.filter(e => e.runs.includes(run.run_id));
  const finalStage = [...STAGES].reverse().find(s => ran(run.stages[s]) && run.stages[s].node_counts);
  const hist = runs.slice(0, i + 1);
  const tag = (opts.current ? 'LATEST RUN' : 'PRIOR RUN') + (run.origin === 'user' ? ' · USER RUN' : run.test_session ? ' · AGENT TEST' : '');
  return `
    <section class="page">
      <div class="hero ${opts.current ? 'now' : ''}">
        <div class="hero-l">
          <div class="hero-tag">${tag} · TESTING</div>
          <div class="hero-q">${esc(run.question)}</div>
          <div class="hero-c"><b>Changed:</b> ${esc(run.change)}</div>
        </div>
        <div class="hero-r">
          <div class="hero-v v-${v.v}">${String(v.v).toUpperCase()}</div>
          <div class="hero-lbl">${esc(run.label)}</div>
          <div class="mono">${esc(run.run_id)}</div>
          <div class="mono">${stamp(run.timestamp)}</div>
          ${run.branch ? `<div class="mono">${esc(run.branch)} @ ${esc(String(run.commit || ''))}</div>` : ''}
        </div>
      </div>
      <h1 class="band" style="--sec:#2563eb">Dashboard</h1>
      ${opts.problems ? `<div class="err"><b>${opts.problems} record(s) rejected by the validator</b> — see the appendix.</div>` : ''}
      <div class="stages">${STAGES.map(s => stageCard(run, s)).join('')}</div>
      <div class="two">
        <div class="block"><h4>Drop-off between stages (total nodes)</h4>${funnelSvg(run)}</div>
        <div class="block"><h4>Six-level tower ${finalStage ? `<span class="sub">— after ${STAGE_LABELS[finalStage]}</span>` : ''}</h4>${finalStage ? towerSvg(run.stages[finalStage].node_counts) : '<div class="empty">No node counts recorded in any stage</div>'}</div>
      </div>
      <div class="two">
        <div class="block"><h4>Graph size across runs <span class="sub">up to this run</span></h4>${lineSvg(hist.map(finalNodes), hist[0].run_id, run.run_id, '')}</div>
        <div class="block"><h4>Total time across runs <span class="sub">up to this run</span></h4>${lineSvg(hist.map(totalMs), hist[0].run_id, run.run_id, ' ms')}</div>
      </div>
      <div class="block"><h4>Why this verdict</h4>
        ${v.reasons.length ? `<ul>${v.reasons.map(x => `<li>${chip(x.level)} ${esc(x.text)}</li>`).join('')}</ul>` : '<div>Every stage ran, nothing regressed, every check met its floor.</div>'}</div>
      <div class="handwritten"><div class="hw-label">AGENT FINDINGS — hand-written entry</div>
        ${linked.length ? linked.map(e => `<div><span class="eid">${esc(e.id)}</span> ${chip(e.status, STATUS_TEXT[e.status])} ${esc(e.summary)}</div>`).join('') : '<div class="warn-t">No entry has been written for this run. Write one in records/entries/ (see AGENT.md).</div>'}
        ${opts.openQs ? `<div class="sub" style="margin-top:4px">${opts.openQs} open question(s) — see Open Questions.</div>` : ''}
      </div>
    </section>
    <section class="page">
      <h1 class="band" style="--sec:#7c3aed">Analytical breakdown <span class="sub">${esc(run.question)}</span></h1>
      ${run.input ? `<div class="block"><h4>Input</h4><div>${esc(run.input.name || run.input.path || '')}${run.input.chars ? ` · ${fmt(run.input.chars)} chars` : ''}${run.input.tokens ? ` · ~${fmt(run.input.tokens)} tokens` : ''}</div></div>` : ''}
      ${STAGES.map(s => stageDetail(runs, i, s)).join('')}
    </section>`;
}

const volFile = v => `clinical_research_vol${String(v).padStart(2, '0')}.pdf`;

// opts.volume renders a specific (frozen) volume; default is the current, growing volume.
export function buildDossierHtml(root, opts = {}) {
  const R = p => resolve(root, p);
  const { runs, invalid: badRuns } = loadRuns(R('records/runs'));
  const { entries, invalid: badEntries } = loadEntries(R('records/entries'));
  const { questions, invalid: badQs } = loadQuestions(R('records/questions'));
  const problems = [...badRuns.map(x => ['run', x]), ...badEntries.map(x => ['entry', x]), ...badQs.map(x => ['question', x])];

  const vols = Math.max(1, Math.ceil(runs.length / VOLUME_SIZE));
  const vol = opts.volume || vols;
  const archived = vol < vols;
  const lo = (vol - 1) * VOLUME_SIZE, hi = Math.min(runs.length, vol * VOLUME_SIZE);
  const idx = hi - 1;
  const latest = idx >= lo ? runs[idx] : undefined;
  const volIds = new Set(runs.slice(lo, hi).map(r => r.run_id));
  const shownEntries = archived ? entries.filter(e => e.runs.some(id => volIds.has(id))) : entries;
  const openQs = questions.filter(q => q.status === 'open');
  const brand = `STORY ATOM · RESEARCH DOSSIER · VOLUME ${vol}${archived ? ' · <span class="arch">ARCHIVE — INACTIVE</span>' : ''}`;

  const header = latest
    ? `<div class="rh"><div class="rh-l"><div class="brand">${brand}</div>
        <div class="label">${esc(latest.label || 'UNLABELLED TEST')}</div>
        <div class="rq"><b>Testing:</b> ${esc(latest.question)}</div><div class="rq"><b>Changed:</b> ${esc(latest.change)}</div></div>
        <div class="rh-r"><div class="mono">${esc(latest.run_id)}</div><div class="mono">${stamp(latest.timestamp)}</div>
        <div class="mono sub">${esc(latest.branch || 'branch —')} @ ${esc(latest.commit || 'commit —')}</div></div></div>`
    : `<div class="rh"><div class="brand">STORY ATOM · RESEARCH DOSSIER</div><div class="rh-r mono">no v1 run records yet</div></div>`;

  const dashboard = latest
    ? runReport(runs, idx, entries, { current: !archived, problems: problems.length, openQs: archived ? 0 : openQs.length })
    : `<section class="page"><h1 class="band" style="--sec:#2563eb">Dashboard</h1><div class="err">No valid run records in records/runs/. Harness code must save runs with writeRunRecord() — see AGENT.md.</div></section>`;

  const entriesSec = `<section class="page"><h1 class="band" style="--sec:#059669">Entries <span class="sub">hand-written judgments, newest first</span></h1>
    <div class="legend">${chip('keep', 'KEEP')} works — standardise it ${chip('rethink', 'RE-STRATEGISE')} promising, approach must change ${chip('cut', 'CUT')} drop it ${chip('open', 'UNDECIDED')} not judged yet</div>
    ${shownEntries.length ? shownEntries.map(entryBox).join('') : '<div class="empty">No entries yet.</div>'}</section>`;

  const qSec = `<section class="page"><h1 class="band" style="--sec:#d97706">Open questions &amp; research topics <span class="sub">${openQs.length} open · ${questions.length - openQs.length} closed</span></h1>
    ${questions.length ? questions.map(q => `<div class="q ${q.status}"><div class="entry-h"><div><span class="kind">${q.kind === 'topic' ? 'RESEARCH TOPIC' : 'QUESTION'}</span><span class="eid">${esc(q.id)}</span> ${esc(q.question)}</div>${chip(q.status === 'open' ? 'open' : q.status === 'answered' ? 'keep' : 'cut', q.status.toUpperCase())}</div>
      <div class="sub">raised ${esc(q.raised)}${q.owner ? ' · owner: ' + esc(q.owner) : ''}${q.entries ? ' · entries: ' + esc([].concat(q.entries).join(', ')) : ''}</div>
      ${q.answer ? `<div class="summary"><b>Answer:</b> ${esc(q.answer)}</div>` : ''}<div class="md">${md(q.body)}</div></div>`).join('') : '<div class="empty">No questions recorded.</div>'}</section>`;

  // Prior runs: every earlier run in this volume keeps its full dated report, newest first.
  const priorIdx = [];
  for (let i = idx - 1; i >= lo; i--) priorIdx.push(i);
  const earlierVols = Array.from({ length: vol - 1 }, (_, k) => `<code>docs/archive/${volFile(k + 1)}</code>`).join(' · ');
  const logSec = `<section class="page"><h1 class="band" style="--sec:#475569">Prior runs <span class="sub">${priorIdx.length} in volume ${vol}, newest first — each kept in full</span></h1>
    <div class="log-index">${priorIdx.length ? `<table class="tight"><tr><th>Run</th><th>When</th><th>Label</th><th>Verdict</th></tr>${priorIdx.map(i => `<tr><td><code>${esc(runs[i].run_id)}</code></td><td>${stamp(runs[i].timestamp)}</td><td>${esc(runs[i].label)}</td><td>${chip(verdict(runs, i).v)}</td></tr>`).join('')}</table>` : '<div class="empty">No prior runs in this volume.</div>'}</div>
    ${earlierVols ? `<div class="sub" style="margin-top:6px">Earlier volumes (archived, inactive): ${earlierVols}</div>` : ''}
  </section>
  ${priorIdx.map(i => runReport(runs, i, entries)).join('')}
  <section class="page"><h1 class="band" style="--sec:#be123c">Appendix</h1>
    ${legacyTable(R('benchmarks/runs'))}
    ${problems.length ? `<h2>Rejected records</h2><table class="tight"><tr><th>Kind</th><th>File</th><th>Problems</th></tr>${problems.map(([k, p]) => `<tr><td>${k}</td><td><code>${esc(p.file)}</code></td><td class="bad">${p.errors.map(esc).join('<br>')}</td></tr>`).join('')}</table>` : ''}
  </section>`;

  return `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>Story Atom Research Dossier</title><style>
@page { size: letter portrait; margin: 0.35in; }
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font: 9.5px/1.4 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #0f172a; }
table.frame { width: 100%; border-collapse: collapse; } table.frame > thead > tr > td, table.frame > tbody > tr > td { padding: 0; border: 0; }
.rh { display: flex; justify-content: space-between; gap: 12px; border-bottom: 2px solid #0f172a; padding-bottom: 4px; margin-bottom: 8px; }
.brand { font-weight: 800; font-size: 8px; letter-spacing: .8px; color: #64748b; } .label { font-weight: 800; font-size: 13px; color: #0f172a; margin: 1px 0 2px; }
.kind { display: inline-block; font-size: 7.5px; font-weight: 800; padding: 0 4px; border: 1px solid #6366f1; color: #4338ca; border-radius: 2px; margin-right: 4px; } .rq { font-size: 8.5px; color: #334155; }
.runbar { display: flex; justify-content: space-between; align-items: center; background: #e2e8f0; padding: 4px 8px; border-radius: 4px; margin-bottom: 4px; font-size: 10px; }
.runbar.now { background: #0f172a; color: #fff; } .rb-tag { font-size: 8px; font-weight: 800; letter-spacing: .6px; color: #2563eb; margin-right: 4px; } .runbar.now .rb-tag { color: #93c5fd; }
.arch { color: #b91c1c; }
.rh-r { text-align: right; white-space: nowrap; } .mono, code { font-family: Consolas, monospace; font-size: 8.5px; }
.hero { display: flex; gap: 14px; justify-content: space-between; border: 3px solid #0f172a; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; background: #f8fafc; }
.hero.now { background: #0f172a; color: #fff; }
.hero-l { flex: 1; } .hero-tag { font-size: 8px; font-weight: 900; letter-spacing: 1.4px; color: #2563eb; margin-bottom: 4px; } .hero.now .hero-tag { color: #93c5fd; }
.hero-q { font-size: 21px; line-height: 1.2; font-weight: 900; } .hero-c { font-size: 9.5px; margin-top: 7px; opacity: .85; }
.hero-r { width: 170px; text-align: right; font-size: 8px; opacity: .9; display: flex; flex-direction: column; gap: 2px; align-items: flex-end; }
.hero-v { font-size: 15px; font-weight: 900; letter-spacing: 1px; padding: 3px 10px; border-radius: 6px; margin-bottom: 5px; color: #fff; }
.v-pass { background: #16a34a; } .v-watch { background: #d97706; } .v-fail { background: #dc2626; }
.hero-lbl { font-size: 8.5px; font-weight: 700; }
h1.band { background: var(--sec); color: #fff; font-size: 17px; font-weight: 900; padding: 8px 12px; border-radius: 7px; margin: 0 0 10px; letter-spacing: .3px; box-shadow: inset 0 -4px 0 #0003; }
h1.band .sub { color: #ffffffcc; font-size: 9px; font-weight: 600; }
.page { break-before: page; } .page:first-child { break-before: auto; }
h1 { font-size: 15px; margin: 2px 0 8px; display: flex; align-items: center; gap: 8px; } h2 { font-size: 11.5px; margin: 10px 0 4px; }
h3 { font-size: 11px; margin-bottom: 4px; } h4 { font-size: 9px; text-transform: uppercase; letter-spacing: .4px; color: #475569; margin: 4px 0 3px; } h5 { font-size: 9.5px; margin: 5px 0 2px; }
.sub { color: #64748b; font-size: 8.5px; font-weight: 400; } .empty { color: #94a3b8; font-style: italic; } .warn-t { color: #b45309; font-weight: 600; }
.block { border: 1px solid #e2e8f0; border-radius: 5px; padding: 7px 9px; margin-bottom: 7px; break-inside: avoid; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; } .two > .block { margin-bottom: 7px; }
.stages { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; margin-bottom: 7px; }
.stage { border: 1px solid #cbd5e1; border-top: 4px solid #2563eb; border-radius: 5px; padding: 6px 8px; }
.stage.off { border-top-color: #cbd5e1; color: #94a3b8; background: #f8fafc; } .stage.bad { border-top-color: #dc2626; }
.stage-h { font-weight: 800; font-size: 10px; margin-bottom: 3px; } .big { font-size: 13px; font-weight: 700; text-transform: uppercase; margin-top: 8px; }
.kv { display: flex; justify-content: space-between; border-bottom: 1px dotted #e2e8f0; padding: 1px 0; } .kv span { color: #64748b; }
table { width: 100%; border-collapse: collapse; margin: 2px 0 4px; } th, td { text-align: left; padding: 2px 5px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
th { background: #f1f5f9; font-size: 8px; text-transform: uppercase; } table.tight td { font-size: 8.5px; }
td.good { color: #15803d; font-weight: 700; } td.bad, .bad { color: #b91c1c; font-weight: 700; }
.chip { display: inline-block; padding: 1px 6px; border-radius: 3px; font-size: 8px; font-weight: 800; letter-spacing: .3px; color: #fff; vertical-align: middle; }
.chip.pass, .chip.keep { background: #16a34a; } .chip.watch, .chip.rethink { background: #ca8a04; } .chip.fail, .chip.cut { background: #dc2626; }
.chip.open, .chip.note { background: #64748b; }
.legend { margin-bottom: 8px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.entry, .q, .logcard { border: 1px solid #cbd5e1; border-left: 5px solid #64748b; border-radius: 5px; padding: 7px 9px; margin-bottom: 7px; break-inside: avoid; }
.entry.keep { border-left-color: #16a34a; background: #f0fdf4; } .entry.rethink { border-left-color: #ca8a04; background: #fefce8; } .entry.cut { border-left-color: #dc2626; background: #fef2f2; }
.q.answered { border-left-color: #16a34a; } .q.dropped { border-left-color: #94a3b8; color: #64748b; } .q.open { border-left-color: #2563eb; }
.entry-h { display: flex; justify-content: space-between; gap: 8px; font-weight: 700; font-size: 10px; } .eid { font-family: Consolas, monospace; color: #1e3a8a; }
.summary { margin: 4px 0; font-weight: 600; } .md p { margin: 2px 0; } .md ul, .block ul { margin: 2px 0 2px 14px; }
.hl { display: inline-block; font-size: 7.5px; font-weight: 800; padding: 0 4px; border-radius: 2px; color: #fff; } .hl.keep { background: #16a34a; } .hl.rethink { background: #ca8a04; } .hl.cut { background: #dc2626; }
.handwritten { border: 1.5px dashed #6366f1; background: #eef2ff; border-radius: 5px; padding: 7px 9px; }
.hw-label { font-size: 8px; font-weight: 800; color: #4338ca; letter-spacing: .5px; margin-bottom: 3px; }
.err { border: 1px solid #fca5a5; background: #fef2f2; color: #991b1b; padding: 5px 8px; border-radius: 4px; margin-bottom: 7px; }
.strip { display: flex; gap: 4px; margin-top: 4px; flex-wrap: wrap; } .seg { font-size: 8px; padding: 1px 5px; border-radius: 3px; background: #dbeafe; }
.seg.failed { background: #fee2e2; } .seg.not_reached, .seg.skipped { background: #f1f5f9; color: #94a3b8; }
svg text { font-family: 'Segoe UI', Arial, sans-serif; } svg .lbl { font-size: 9px; font-weight: 700; fill: #334155; } svg .num { font-size: 9px; font-weight: 700; fill: #0f172a; }
svg .sub { font-size: 7.5px; fill: #64748b; } svg .track { fill: #f1f5f9; } svg .fill { fill: #2563eb; } svg .warn { fill: #ca8a04; } svg .off { fill: #e2e8f0; } svg .bad { fill: #dc2626; }
svg .delta { font-size: 10px; font-weight: 800; } svg .neg { fill: #b91c1c; } svg .pos { fill: #15803d; }
svg .axis { stroke: #cbd5e1; } svg .line { fill: none; stroke: #2563eb; stroke-width: 2; } svg .dot { fill: #94a3b8; } svg .dot-now { fill: #2563eb; }
</style></head><body>
<table class="frame"><thead><tr><td>${header}</td></tr></thead><tbody><tr><td>
${dashboard}${entriesSec}${qSec}${logSec}
</td></tr></tbody></table></body></html>`;
}

export function exportTelemetryPdf(root = process.cwd(), outputPdfPath = null) {
  const base = resolve(root);
  const target = outputPdfPath ? resolve(outputPdfPath) : join(base, 'docs', 'clinical_research.pdf');
  const buildDir = join(base, 'records', '.build');
  mkdirSync(buildDir, { recursive: true });
  // Freeze any completed volume that hasn't been archived yet. Archives are never re-rendered.
  const { runs } = loadRuns(join(base, 'records', 'runs'));
  const vols = Math.max(1, Math.ceil(runs.length / VOLUME_SIZE));
  const archiveDir = join(base, 'docs', 'archive');
  const archived = [];
  for (let v = 1; v < vols; v++) {
    const p = join(archiveDir, volFile(v));
    if (existsSync(p)) continue;
    mkdirSync(archiveDir, { recursive: true });
    const r = render(buildDossierHtml(base, { volume: v }), p, join(buildDir, `vol${v}.html`));
    if (!r.ok) return r;
    archived.push(p);
  }
  const r = render(buildDossierHtml(base), target, join(buildDir, 'dossier.html'));
  return { ...r, volume: vols, archived };
}

function render(html, target, htmlPath) {
  writeFileSync(htmlPath, html, 'utf-8');
  try {
    execFileSync(BROWSER, ['--headless', '--disable-gpu', '--no-pdf-header-footer', `--print-to-pdf=${target}`, pathToFileURL(htmlPath).href], { stdio: 'ignore' });
    return { ok: true, pdfPath: target, htmlPath };
  } catch (err) {
    return { ok: false, error: err.message, htmlPath };
  }
}
