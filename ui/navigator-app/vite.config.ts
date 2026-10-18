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
  '@storyatom/graph-navigator': resolve(REPO, 'packages/graph-navigator/src/index.ts'),
  '@storyatom/source-view': resolve(REPO, 'packages/source-view/src/index.ts'),
};
const STORE = resolve(REPO, 'records/projects');
const readJson = (p: string) => JSON.parse(readFileSync(p, 'utf-8'));
const stamp = () => new Date().toISOString().replace(/[-:]/g, '').replace(/\..+/, '').replace('T', '_');
const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'project';

async function createProject(name: string, text: string, sourceName: string, opts: { seed?: boolean } = {}) {
  const { buildGraph } = await import(pathToFileURL(resolve(REPO, 'scripts/demo_graph.js')).href);
  const id = `${stamp()}_${slug(name)}`, dir = resolve(STORE, id);
  mkdirSync(resolve(dir, 'states'), { recursive: true });
  const t0 = performance.now();
  const graph = buildGraph(text, { id, name, sourceName });
  const ms = Math.round(performance.now() - t0);
  const created = new Date().toISOString();
  writeFileSync(resolve(dir, 'source.txt'), text);
  writeFileSync(resolve(dir, 'project.json'), JSON.stringify({ id, name, source: sourceName, created, chars: text.length }, null, 2));
  const state = { id: `${stamp()}_pregraph`, label: 'Pre-graph · engine time points + heuristic entities', stage: 'pregraph', created, ms,
    counts: { timepoints: graph.timepoints.length, nodes: graph.nodes.length, edges: graph.edges.length } };
  writeFileSync(resolve(dir, 'states', `${state.id}.json`), JSON.stringify({ ...state, graph }));
  // user run: every project built from the app leaves telemetry in the research record (no notes, no entry)
  if (!opts.seed) try {
    const { writeRunRecord } = await import(pathToFileURL(resolve(REPO, 'src/telemetry/records.js')).href);
    const node_counts: Record<string, number> = {};
    for (const n of graph.nodes) node_counts[n.type] = (node_counts[n.type] ?? 0) + 1;
    writeRunRecord({
      origin: 'user', label: `USER · ${name}`,
      question: `User run: "${name}" built from ${sourceName} in the app (no test question recorded).`,
      change: 'None recorded: user-initiated project, not a controlled test.',
      input: { name: sourceName, chars: text.length, tokens: Math.round(text.length / 4) },
      project: id,
      stages: {
        pregraph: { status: 'ran', duration_ms: ms, node_counts, edge_count: graph.edges.length,
          observations: [`HEURISTIC STAND-IN, not the LAYA pre-graph: time points from beat_chunker (${graph.timepoints.length}), entities from capital-letter/slugline matching in scripts/demo_graph.js.`] },
        adjust: { status: 'not_reached' }, use: { status: 'not_reached' },
      },
    }, resolve(REPO, 'records/runs'));
  } catch (e) { console.error('[user run] telemetry not recorded:', e); }
  return { id, state: state.id };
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
      // seed the benchmark screenplay as the first project if the store is empty
      if (!listProjects().length) {
        const src = resolve(REPO, 'data/theres_something_about_julie.txt');
        if (existsSync(src)) await createProject("There's Something About Julie", readFileSync(src, 'utf-8'), 'data/theres_something_about_julie.txt', { seed: true });
      }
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
            const { name, text, sourceName } = JSON.parse(body);
            if (!text?.trim()) return send(400, { error: 'No source text' });
            return send(200, await createProject(name?.trim() || 'Untitled', text, sourceName || 'pasted text'));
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
