import { defineConfig, type Plugin } from 'vite';
import tailwindcss from '@tailwindcss/vite';
import { resolve } from 'node:path';
import { readFileSync, writeFileSync, mkdirSync, readdirSync, existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

// ─────────────────────────────────────────────────────────────────────────────
// Local project store.  Every fresh run is its own project; a project holds one or
// more graph states (snapshots) so you can step through how its graph evolved.
//
//   records/projects/<project_id>/project.json            name, source, created
//   records/projects/<project_id>/source.txt              the exact input text
//   records/projects/<project_id>/states/<state_id>.json  one graph state
// ─────────────────────────────────────────────────────────────────────────────
const REPO = resolve(__dirname, '../..');
// the shell consumes the embeddable packages straight from source (no build step while developing)
const PKG = {
  '@storyatom/graph-navigator': resolve(REPO, 'story-atom/display/graph-navigator/src/index.ts'),
  '@storyatom/source-view': resolve(REPO, 'story-atom/display/source-view/src/index.ts'),
};
const STORE = resolve(REPO, 'records/projects');
const readJson = (p: string) => JSON.parse(readFileSync(p, 'utf-8'));
const stamp = () => new Date().toISOString().replace(/[-:]/g, '').replace(/\..+/, '').replace('T', '_');
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'project';

// hot-load: every open app window follows new runs (no refresh)
let hub: { ws: { send: (m: any) => void } } | null = null;
const broadcast = (event: string, data: unknown) => hub?.ws.send({ type: 'custom', event, data });

async function createProject(name: string, text: string, sourceName: string, opts: { seed?: boolean; stages?: string[] } = {}) {
  // REAL PIPELINE ONLY: live LAYA calls to Boundless, then alignment. No mock data, no heuristics (README "Zero mock data").
  const { runRealPipeline, countByType } = await import(pathToFileURL(resolve(REPO, 'src/pipeline/real_graph.js')).href + `?t=${Date.now()}`);
  const id = `${stamp()}_${slug(name)}`, dir = resolve(STORE, id);
  // INTEGRITY: no default stages. Empty = raw project (source + time-point slices, zero nodes, zero model calls).
  const stages = Array.isArray(opts.stages) ? opts.stages : [];
  if (!stages.length) {
    const { chunkIntoTemporalPoints } = await import(pathToFileURL(resolve(REPO, 'src/pregraph/beat_chunker.js')).href + `?t=${Date.now()}`);
    const tps = chunkIntoTemporalPoints(text);
    const graph = { project: { id, name, sourceName }, source: { name: sourceName, text },
      timepoints: tps.map((t: any, i: number) => ({ id: t.tp_id, index: i, label: t.scene_slugline || `time point ${i + 1}`, start: i * 100, end: i * 100 + 100 })), nodes: [], edges: [] };
    mkdirSync(resolve(dir, 'states'), { recursive: true });
    const created = new Date().toISOString(), sid = `${stamp()}_0_raw`;
    writeFileSync(resolve(dir, 'source.txt'), text);
    writeFileSync(resolve(dir, 'project.json'), JSON.stringify({ id, name, source: sourceName, created, chars: text.length, pipeline: 'raw', model_calls: 0 }, null, 2));
    writeFileSync(resolve(dir, 'states', `${sid}.json`), JSON.stringify({ id: sid, label: 'Raw · source + time points only', stage: 'raw', created, ms: 0,
      counts: { timepoints: graph.timepoints.length, nodes: 0, edges: 0 }, provenance: { model: null, calls: 0 }, graph }));
    broadcast('storyatom:run-done', { id, name, state: sid });
    return { id, state: sid };
  }
  broadcast('storyatom:run-start', { id, name, stages, chars: text.length, started: Date.now(), source: { name: sourceName, text } });
  let last = 0;
  let r;
  try { r = await runRealPipeline(text, { id, name, sourceName, stages, onProgress: (p: any) => {
    const now = Date.now(); if (p.stage === 'pregraph' && p.done < p.total && now - last < 1200) return; last = now;
    broadcast('storyatom:run-progress', { id, name, ...p });
  } }); }
  catch (e) { broadcast('storyatom:run-failed', { id, name, error: String((e as Error)?.message ?? e) }); throw e; }
  mkdirSync(resolve(dir, 'states'), { recursive: true });
  const created = new Date().toISOString();
  writeFileSync(resolve(dir, 'source.txt'), text);
  writeFileSync(resolve(dir, 'project.json'), JSON.stringify({ id, name, source: sourceName, created, chars: text.length, pipeline: 'live' }, null, 2));
  const save = (sid: string, label: string, stage: string, ms: number, graph: any) => {
    const st = { id: sid, label, stage, created, ms, counts: { timepoints: graph.timepoints.length, nodes: graph.nodes.length, edges: graph.edges.length } };
    writeFileSync(resolve(dir, 'states', `${sid}.json`), JSON.stringify({ ...st, graph }));
  };
  const s0 = stamp();
  save(`${s0}_1_pregraph`, 'Pre-graph · live LAYA', 'pregraph', r.preMs, r.preGraph);
  if (r.adjGraph) save(`${s0}_2_adjust`, 'Adjust · aligned + coalesced', 'adjust', r.alMs, r.adjGraph);
  const lastState = r.adjGraph ? `${s0}_2_adjust` : `${s0}_1_pregraph`;
  if (!opts.seed) try {
    const { writeRunRecord } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/records.js')).href);
    const pt = r.pre.telemetry, sm = r.al?.alignment_summary, at = r.al?.telemetry;
    const why = (s: string) => r.plan.requested.includes(s) ? undefined : `ran as a dependency of ${r.plan.requested.join(' + ')}`;
    writeRunRecord({
      origin: 'user', label: `USER · ${name}`,
      question: `User run: "${name}" built from ${sourceName} in the app (no test question recorded).`,
      change: 'None recorded: user-initiated project, not a controlled test.',
      input: { name: sourceName, chars: text.length, tokens: Math.round(text.length / 4) },
      stages_requested: r.plan.requested, project: id, live_calls: { boundless_calls: pt.boundless_calls, boundless_errors: pt.boundless_errors?.length ?? 0 },
      stages: {
        pregraph: { status: 'ran', ...(why('pregraph') ? { note: why('pregraph') } : {}), duration_ms: r.preMs, node_counts: countByType(r.preGraph), edge_count: r.preGraph.edges.length,
          metrics: { timepoints: { value: pt.tps_minted, unit: 'points' }, boundless_calls: { value: pt.boundless_calls, unit: 'calls' }, boundless_errors: { value: pt.boundless_errors?.length ?? 0, unit: 'calls', better: 'lower' }, boundless_avg_latency_ms: { value: pt.boundless_avg_latency_ms, unit: 'ms', better: 'lower' } } },
        adjust: !r.adjGraph ? { status: 'skipped', reason: 'blocked by open question Q008 (LAYA entity naming)' } : { status: 'ran', duration_ms: r.alMs, node_counts: countByType(r.adjGraph), edge_count: r.adjGraph.edges.length,
          metrics: { candidates: { value: sm.coalescence_candidates_discovered, unit: 'pairs' }, merges_reported: { value: sm.coalescence_merges_applied, unit: 'merges' }, active_context_tokens: { value: at.active_context_tokens, unit: 'tokens', better: 'lower' } } },
        use: { status: 'skipped', reason: 'not requested for this run' },
      },
    }, resolve(REPO, 'records/runs'));
  } catch (e) { console.error('[user run] telemetry not recorded:', e); }
  broadcast('storyatom:run-done', { id, name, state: lastState });
  return { id, state: lastState };
}

function listProjects() {
  if (!existsSync(STORE)) return [];
  return readdirSync(STORE, { withFileTypes: true }).filter(d => d.isDirectory() && existsSync(resolve(STORE, d.name, 'project.json')))
    .map(d => {
      const p = readJson(resolve(STORE, d.name, 'project.json'));
      const sd = resolve(STORE, d.name, 'states');
      const states = existsSync(sd) ? readdirSync(sd).filter(f => f.endsWith('.json')).sort().map(f => {
        const { graph, ...meta } = readJson(resolve(sd, f)); return meta;
      }) : [];
      return { ...p, states };
    }).sort((a, b) => b.created.localeCompare(a.created));
}

function projectApi(): Plugin {
  return {
    name: 'storyatom-project-store',
    async configureServer(server) {
      hub = server;
      // INTEGRITY: no seed project. Nothing is built or model-called until a test or user asks for it.
      // live analytics: push an event to the page whenever a run record lands or changes
      const RUNS = resolve(REPO, 'records/runs');
      server.watcher.add(RUNS);
      const ping = (f: string) => { if (f.startsWith(RUNS)) server.ws.send({ type: 'custom', event: 'storyatom:runs' }); };
      server.watcher.on('add', ping); server.watcher.on('change', ping); server.watcher.on('unlink', ping);
      server.middlewares.use(async (req, res, next) => {
        if (!req.url?.startsWith('/api/') && !req.url?.startsWith('/research')) return next();
        // Research: the clinical research dossier as a live page (same renderer as the PDF), self-refreshing
        if (req.url === '/api/research-version') {
          const dirs = ['records/runs', 'records/entries', 'records/questions'].map(d => resolve(REPO, d));
          let v = 0;
          for (const d of dirs) if (existsSync(d)) for (const f of readdirSync(d)) { const { statSync } = await import('node:fs'); v = Math.max(v, statSync(resolve(d, f)).mtimeMs); }
          res.setHeader('content-type', 'application/json'); res.end(JSON.stringify({ v })); return;
        }
        if (req.url === '/research' || req.url?.startsWith('/research?')) {
          try {
            const { buildDossierHtml } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/pdf_exporter.js')).href + `?t=${Date.now()}`);
            let html = await buildDossierHtml(REPO);
            if (typeof html !== 'string') html = readFileSync(resolve(REPO, 'records/.build/dossier.html'), 'utf8');
            const live = `<style>body{max-width:1100px;margin:0 auto;padding:18px 22px;background:#fff}.page{break-before:auto;margin-bottom:28px}#rlive{position:fixed;top:10px;right:14px;z-index:9;font:700 11px system-ui;background:#0f172a;color:#3ddc84;padding:5px 10px;border-radius:999px;box-shadow:0 4px 14px #0004}</style>
<div id="rlive">● LIVE · updates as runs land</div>
<script>let v=null;const y=sessionStorage.getItem('ry');if(y)scrollTo(0,+y);
setInterval(async()=>{try{const n=(await (await fetch('/api/research-version')).json()).v;if(v!==null&&n!==v){sessionStorage.setItem('ry',scrollY);location.reload()}v=n}catch{}},2000);</script>`;
            html = html.replace('</body>', live + '</body>');
            res.setHeader('content-type', 'text/html; charset=utf-8'); res.end(html);
          } catch (e) { res.statusCode = 500; res.end('Research render failed: ' + String(e)); }
          return;
        }
        if (req.url === '/api/runs') {
          // same loader and same mechanical verdict as the PDF dossier, so the two never disagree
          const { loadRuns } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/records.js')).href + `?t=${Date.now()}`);
          const { verdict } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/pdf_exporter.js')).href + `?t=${Date.now()}`);
          const { runs, invalid } = loadRuns(RUNS);
          const out = runs.map((r: unknown, i: number) => ({ run: r, verdict: verdict(runs, i) }));
          res.setHeader('Content-Type', 'application/json');
          return res.end(JSON.stringify({ runs: out, invalid }));
        }
        const send = (code: number, body: unknown) => { res.statusCode = code; res.setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(body)); };
        try {
          const url = new URL(req.url, 'http://x');
          if (req.method === 'GET' && url.pathname === '/api/projects') return send(200, listProjects());
          const m = url.pathname.match(/^\/api\/projects\/([^/]+)\/states\/([^/]+)$/);
          if (req.method === 'GET' && m) return send(200, readJson(resolve(STORE, m[1], 'states', `${m[2]}.json`)));
          if (req.method === 'POST' && url.pathname === '/api/projects') {
            let body = ''; for await (const c of req) body += c;
            const { name, text, sourceName, stages } = JSON.parse(body);
            if (!text?.trim()) return send(400, { error: 'No source text' });
            return send(200, await createProject(name?.trim() || 'Untitled', text, sourceName || 'pasted text', { stages }));
          }
          send(404, { error: 'not found' });
        } catch (e) { send(500, { error: String(e) }); }
      });
    },
  };
}

export default defineConfig({
  plugins: [tailwindcss(), projectApi()],
  resolve: { alias: PKG },
  server: { port: 5178, open: true, fs: { allow: [REPO] } },
});
