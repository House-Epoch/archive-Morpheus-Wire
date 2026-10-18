import './style.css';
import { animate } from 'motion';
// Research shell. The two embeddable pieces live in /packages and are used here exactly as any host app would.
import { GraphNavigator, esc, type Graph } from '@storyatom/graph-navigator';
import { SourceView, type SourceMode } from '@storyatom/source-view';
import { AnalyticsPanel } from './analytics';

interface StateMeta { id: string; label: string; stage: string; created: string; ms?: number; counts?: { timepoints: number; nodes: number; edges: number } }
interface Project { id: string; name: string; source: string; created: string; chars: number; states: StateMeta[] }

const app = document.getElementById('app')!;
app.innerHTML = `
<div class="grid h-full grid-rows-[52px_1fr]">
  <header class="flex items-center gap-3 border-b border-ink-700 bg-ink-950 px-4">
    <div class="flex items-center gap-2 pr-2"><span class="size-2.5 rounded-full bg-focus shadow-[0_0_12px_#5cc8ff]"></span>
      <span class="text-[11px] font-bold tracking-[.22em]">STORY ATOM</span></div>
    <label class="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.16em] text-ink-500">Project
      <select id="proj" class="max-w-[280px] rounded-lg border border-ink-700 bg-ink-850 px-2.5 py-1.5 text-[12px] font-medium normal-case tracking-normal text-ink-100 outline-none focus:border-focus/60"></select></label>
    <label class="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.16em] text-ink-500">Graph state
      <select id="state" class="max-w-[300px] rounded-lg border border-ink-700 bg-ink-850 px-2.5 py-1.5 text-[12px] font-medium normal-case tracking-normal text-ink-100 outline-none focus:border-focus/60"></select></label>
    <span id="note" class="rounded-full border border-solo/40 bg-solo/10 px-2 py-0.5 text-[10px] font-semibold text-solo"></span>
    <div class="ml-auto flex items-center gap-2">
      <button id="replay" class="rounded-lg border border-ink-700 bg-ink-800 px-3 py-1.5 text-[12px] font-medium transition hover:border-focus/60 hover:bg-ink-700">▶ Replay intake</button>
      <button id="new" class="rounded-lg bg-focus px-3 py-1.5 text-[12px] font-semibold text-ink-950 shadow-[0_0_18px_rgba(92,200,255,.35)] transition hover:brightness-110">+ New project</button>
    </div>
  </header>
  <div class="grid min-h-0 grid-cols-[400px_1fr]">
    <div class="relative grid min-h-0 grid-rows-[auto_auto_1fr] border-r border-ink-700 bg-ink-950">
      <div id="srchead" class="flex items-center gap-2 border-b border-ink-700 px-4 py-2">
        <button id="live" title="Live analytics — takes over this panel" class="flex items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-0.5 text-[11px] text-ink-300 transition hover:text-ink-100">
          <span id="livedot" class="size-1.5 rounded-full bg-ink-500"></span>Analytics</button>
        <div id="modes" class="ml-auto flex rounded-full border border-ink-700 p-0.5 text-[11px]">
          <button data-mode="spec25" class="rounded-full px-2.5 py-0.5">Time</button>
          <button data-mode="engine" class="rounded-full px-2.5 py-0.5">Reasoning</button>
        </div>
      </div>
      <div id="srcinfo" class="border-b border-ink-700 px-4 py-1.5 text-[10.5px] text-ink-500"></div>
      <div id="source" class="min-h-0"></div>
      <div id="analytics" class="absolute inset-x-0 bottom-0 z-10 hidden grid-rows-[auto_1fr] bg-ink-950 text-[12px]"></div>
    </div>
    <div id="nav" class="min-h-0"></div>
  </div>
</div>
<div id="modal" class="fixed inset-0 z-50 hidden place-items-center bg-ink-950/70 backdrop-blur-sm">
  <div id="sheet" class="w-[min(680px,92vw)] rounded-2xl border border-ink-700 bg-ink-850 p-6 shadow-2xl">
    <div class="text-[10px] font-semibold uppercase tracking-[.18em] text-focus">New project · fresh run</div>
    <div class="mt-1 text-lg font-semibold">Start from a new input source</div>
    <p class="mt-1 text-[12px] text-ink-300">Runs the real pipeline on live LAYA calls to Boundless. No mock data. Pick the stages to run; a later stage brings the earlier ones with it.</p>
    <input id="pname" placeholder="Project name" class="mt-4 w-full rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 outline-none focus:border-focus/60">
    <div class="mt-3 flex items-center gap-3 text-[12px]"><label class="cursor-pointer rounded-lg border border-ink-700 bg-ink-800 px-3 py-1.5 hover:border-focus/60">Choose file…<input id="pfile" type="file" accept=".txt,.md,.fountain,text/*" class="hidden"></label><span id="pfname" class="text-ink-500">or paste below</span></div>
    <textarea id="ptext" rows="12" placeholder="Paste a screenplay, treatment or story text…" class="mt-3 w-full resize-y rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 font-mono text-[11.5px] outline-none focus:border-focus/60"></textarea>
    <div id="pstages" class="mt-3 flex items-center gap-2 text-[12px]"><span class="text-ink-400">Stages</span>
      <label class="flex items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-1"><input type="checkbox" value="pregraph" checked> 1 · Pre-graph</label>
      <label class="flex items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-1 opacity-40" title="Blocked: Q008, LAYA entity naming"><input type="checkbox" value="adjust" disabled> 2 · Adjust</label>
      <label class="flex items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-1 opacity-40" title="Not wired into the live pipeline yet"><input type="checkbox" value="use" disabled> 3 · Use</label></div>
    <div class="mt-4 flex items-center gap-2"><span id="perr" class="text-[12px] text-red-400"></span>
      <button id="pcancel" class="ml-auto rounded-lg px-3 py-1.5 text-ink-300 hover:text-ink-100">Cancel</button>
      <button id="pgo" class="rounded-lg bg-focus px-4 py-1.5 font-semibold text-ink-950 hover:brightness-110">Run & create</button></div>
  </div>
</div>`;

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
let projects: Project[] = [], graph: Graph | null = null, src: SourceView | null = null, mode: SourceMode = 'spec25';

const nav = new GraphNavigator($('nav'), { onWindow: (lo, hi) => src?.focus(lo, hi) });

let loadedKey = '', syncNext = false;
async function refresh(selectId?: string, stateId?: string) {
  projects = await (await fetch('/api/projects')).json();
  $<HTMLSelectElement>('proj').innerHTML = projects.map(p => `<option value="${p.id}">${esc(p.name)} · ${new Date(p.created).toLocaleString()}</option>`).join('')
    || '<option>No projects yet</option>';
  if (projects.length) await openProject(selectId ?? projects[0].id, stateId);
}
async function openProject(id: string, stateId?: string) {
  const p = projects.find(x => x.id === id)!; $<HTMLSelectElement>('proj').value = id;
  $<HTMLSelectElement>('state').innerHTML = [...p.states].reverse().map((s, i) =>
    `<option value="${s.id}">${i === 0 ? '● ' : ''}${esc(s.label)}${s.counts ? ` — ${s.counts.nodes} nodes` : ''}</option>`).join('');
  await openState(p, stateId ?? p.states[p.states.length - 1]?.id);
}
async function openState(p: Project, stateId: string) {
  if (!stateId) return;
  $<HTMLSelectElement>('state').value = stateId;
  const st = await (await fetch(`/api/projects/${p.id}/states/${stateId}`)).json();
  graph = st.graph as Graph;
  { const key = p.id + '|' + stateId, inc = syncNext && key === loadedKey; syncNext = false; loadedKey = key; if (inc) { await nav.sync(graph); return; } }
  $('note').textContent = graph.project?.note ?? '';
  src = new SourceView($('source'), graph.source?.text ?? '', graph.timepoints, i => nav.setWindow(i));
  setMode(mode);
  await nav.load(graph);
  const [lo, hi] = nav.windowRange(); src.focus(lo, hi);
  animate('#nav', { opacity: [0, 1] }, { duration: .35 });
}
function setMode(m: SourceMode) {
  mode = m; src?.setMode(m); $('srcinfo').textContent = src?.info ?? '';
  document.querySelectorAll<HTMLElement>('#modes button').forEach(b =>
    b.className = `rounded-full px-2.5 py-0.5 transition ${b.dataset.mode === m ? 'bg-ink-100 text-ink-900 font-semibold' : 'text-ink-300 hover:text-ink-100'}`);
}

// ── live analytics: a toggle that takes over the source panel; off again shows the source
const analytics = new AnalyticsPanel($('analytics'));
let liveOn = false;
$('live').onclick = async () => {
  liveOn = !liveOn;
  const a = $('analytics');
  a.style.top = `${$('srchead').offsetHeight}px`;
  a.classList.toggle('hidden', !liveOn); a.classList.toggle('grid', liveOn);
  $('modes').classList.toggle('invisible', liveOn);
  $('live').className = `flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] transition ${liveOn ? 'border-[#3ddc84]/60 bg-[#3ddc84]/10 text-ink-100' : 'border-ink-700 text-ink-300 hover:text-ink-100'}`;
  $('livedot').className = `size-1.5 rounded-full ${liveOn ? 'bg-[#3ddc84] shadow-[0_0_8px_#3ddc84]' : 'bg-ink-500'}`;
  if (liveOn) { await analytics.refresh(); animate('#analytics', { opacity: [0, 1] }, { duration: .2 }); }
};

// ── hot-load: follow new runs live. A run starting anywhere (app, CLI, testbed) shows a banner; when it finishes, the app switches to it.
{
  const bar = document.createElement('div');
  bar.id = 'runbar';
  bar.style.cssText = 'position:fixed;left:50%;top:10px;transform:translateX(-50%);z-index:50;display:none;font:600 12px system-ui;padding:6px 14px;border-radius:999px;box-shadow:0 6px 20px #0006;';
  document.body.appendChild(bar);
  let tick: number | undefined;
  const show = (html: string, bg: string, fg: string) => { bar.innerHTML = html; bar.style.background = bg; bar.style.color = fg; bar.style.display = 'block'; };
  if (import.meta.hot) {
    let run: any = null, status = '';
    import.meta.hot.on('storyatom:run-progress', async (p: any) => {
      if (!run || p.id !== run.id) return;
      status = (p.stage === 'pregraph' ? 'Stage 1 · ' : 'Stage 2 · ') + (p.stage === 'pregraph' ? `Pre-graph ${p.done}/${p.total} time points${p.errors ? ` · <span style="color:#fca5a5">${p.errors} failed calls</span>` : ''}` : 'Adjust: aligning + coalescing');
      if (p.graph) await nav.sync({ ...p.graph, source: run.source, project: { id: run.id, name: run.name } });
    });
    import.meta.hot.on('storyatom:run-start', async (d: any) => {
      clearInterval(tick); run = d; status = 'Pre-graph: starting';
      await nav.load({ timepoints: [], nodes: [], edges: [], source: d.source, project: { id: d.id, name: d.name } });
      const draw = () => show(`<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:#3ddc84;box-shadow:0 0 8px #3ddc84;margin-right:7px"></span><b style="color:#3ddc84;letter-spacing:1px">LIVE</b>&nbsp; ${d.name} · ${status} · ${Math.round((Date.now() - d.started) / 1000)} s`, '#0f172a', '#e2e8f0');
      draw(); tick = window.setInterval(draw, 1000);
    });
    import.meta.hot.on('storyatom:run-done', async (d: any) => {
      clearInterval(tick); run = null;
      await refresh(d.id, d.state);
      show(`Loaded: <b>${d.name}</b>`, '#14532d', '#dcfce7'); setTimeout(() => (bar.style.display = 'none'), 4000);
    });
    import.meta.hot.on('storyatom:run-failed', (d: any) => {
      clearInterval(tick); run = null;
      show(`Run failed: <b>${d.name}</b>: ${d.error}`, '#7f1d1d', '#fee2e2'); setTimeout(() => (bar.style.display = 'none'), 15000);
    });
  }
}

// ── Research: open the clinical research dossier as a live page in its own window
{
  const b = document.createElement('button');
  b.id = 'research'; b.title = 'Open the clinical research report in a new window (updates live)';
  b.className = 'ml-1.5 flex items-center gap-1.5 rounded-full border border-ink-700 px-2.5 py-0.5 text-[11px] text-ink-300 transition hover:border-[#5cc8ff]/60 hover:text-ink-100';
  b.innerHTML = 'Research <svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M4 1H1v8h8V6M6 1h3v3M9 1L4.5 5.5"/></svg>';
  b.onclick = () => window.open('/research', 'storyatom-research');
  $('live').insertAdjacentElement('afterend', b);
}

// ── testbed control surface: the Testbed MCP drives the app through this (headless browser → page.evaluate)
const settle = async (maxMs = 4000) => { const t = Date.now(); while (!nav.snapshot().settled && Date.now() - t < maxMs) await new Promise(r => setTimeout(r, 100)); };
(window as any).__testbed = {
  ready: true,
  async openProject(id: string, stateId?: string) { await refresh(id, stateId); await settle(); return this.state(); },
  async setWindow(center: number, span?: number) { nav.setWindow(center, span); await settle(); return this.state(); },
  async select(id: string | null) { const ok = nav.selectById(id); await settle(); return { ok, ...this.state() }; },
  async setRadial(on: boolean) { nav.setRadial(on); await settle(); return this.state(); },
  async setVisibility(v: { solo?: string[]; hideLevels?: string[]; hideTypes?: string[] }) { nav.setVisibility(v); await settle(); return this.state(); },
  setSourceMode(m: SourceMode) { setMode(m); return this.state(); },
  async setLive(on: boolean) { if (on !== liveOn) { $('live').click(); await new Promise(r => setTimeout(r, 400)); } return this.state(); },
  async replay() { $('replay').click(); await new Promise(r => setTimeout(r, 500)); await settle(8000); return this.state(); },
  nodes: (scopedOnly = true) => nav.listNodes(scopedOnly),
  state: () => ({ project: $<HTMLSelectElement>('proj').value, graphState: $<HTMLSelectElement>('state').value, sourceMode: mode, live: liveOn, navigator: nav.snapshot() }),
};

$('proj').onchange = e => openProject((e.target as HTMLSelectElement).value);
$('state').onchange = e => { const p = projects.find(x => x.id === $<HTMLSelectElement>('proj').value)!; openState(p, (e.target as HTMLSelectElement).value); };
$('modes').onclick = e => { const b = (e.target as HTMLElement).closest('[data-mode]') as HTMLElement | null; if (b) setMode(b.dataset.mode as SourceMode); };

// ── new project modal
const modal = $('modal');
const openModal = (on: boolean) => {
  modal.classList.toggle('hidden', !on); modal.classList.toggle('grid', on);
  if (on) { $('perr').textContent = ''; animate('#sheet', { opacity: [0, 1], scale: [.96, 1] }, { duration: .2 }); $('pname').focus(); }
};
let fileName = '';
$('new').onclick = () => openModal(true);
$('pcancel').onclick = () => openModal(false);
modal.onclick = e => { if (e.target === modal) openModal(false); };
$<HTMLInputElement>('pfile').onchange = async e => {
  const f = (e.target as HTMLInputElement).files?.[0]; if (!f) return;
  fileName = f.name; $('pfname').textContent = f.name;
  $<HTMLTextAreaElement>('ptext').value = await f.text();
  if (!$<HTMLInputElement>('pname').value) $<HTMLInputElement>('pname').value = f.name.replace(/\.[^.]+$/, '');
};
$('pgo').onclick = async () => {
  const text = $<HTMLTextAreaElement>('ptext').value, name = $<HTMLInputElement>('pname').value;
  if (!text.trim()) { $('perr').textContent = 'Add a file or paste some text first.'; return; }
  $('pgo').textContent = 'Running…';
  const r = await fetch('/api/projects', { method: 'POST', body: JSON.stringify({ name, text, sourceName: fileName || 'pasted text', stages: [...document.querySelectorAll<HTMLInputElement>('#pstages input:checked')].map(i => i.value) }) });
  const out = await r.json(); $('pgo').textContent = 'Run & create';
  if (!r.ok) { $('perr').textContent = out.error ?? 'Failed'; return; }
  openModal(false); $<HTMLTextAreaElement>('ptext').value = ''; $<HTMLInputElement>('pname').value = ''; fileName = ''; $('pfname').textContent = 'or paste below';
  await refresh(out.id, out.state);
};

// ── replay: stream the current state in one time point at a time, as the live pipeline will
$('replay').onclick = async () => {
  if (!graph) return; const G = graph;
  await nav.load({ timepoints: [], nodes: [], edges: [] });
  const byId = new Map(G.nodes.map(n => [n.id, n])), tpIds = new Set(G.timepoints.map(t => t.id));
  for (const t of G.timepoints) {
    nav.addTimepoint(t); nav.setWindow(t.index, Math.min(6, t.index + 1));
    for (const e of G.edges.filter(e => e.source === t.id || e.target === t.id)) {
      const other = e.source === t.id ? e.target : e.source;
      nav.addNode(byId.get(other)!); nav.addEdge(e);
      for (const e2 of G.edges) if ((e2.source === other || e2.target === other) && !tpIds.has(e2.source) && !tpIds.has(e2.target)) nav.addEdge(e2);
      await new Promise(r => setTimeout(r, 30));
    }
  }
};

// ── FOLLOW-LIVE: the agent loop writes runs to disk; follow them by polling, independent of who started the run.
{
  let follow = true, sig = '';
  const pill = document.createElement('button');
  pill.className = 'ml-1.5 rounded-full border border-ink-700 px-2.5 py-0.5 text-[11px] text-ink-300';
  const paint = () => { pill.innerHTML = follow ? '<span style="color:#3ddc84">●</span> Following live' : '○ Follow live'; };
  pill.onclick = () => { follow = !follow; paint(); }; paint();
  $('live').insertAdjacentElement('afterend', pill);
  $('proj').addEventListener('change', () => { follow = false; paint(); });
  const pull = async () => {
    if (!follow) return;
    try {
      const list: Project[] = await (await fetch('/api/projects')).json();
      const newest = [...list].sort((a, b) => +new Date(b.created) - +new Date(a.created))[0]; if (!newest) return;
      const last = newest.states[newest.states.length - 1];
      const now = `${newest.id}|${newest.name}|${last?.id}|${last?.created}|${last?.counts?.nodes}|${last?.counts?.edges}`;
      if (now === sig) return; sig = now;
      projects = list;
      $<HTMLSelectElement>('proj').innerHTML = projects.map(p => `<option value="${p.id}">${esc(p.name)} · ${new Date(p.created).toLocaleString()}</option>`).join('');
      syncNext = true; await openProject(newest.id, last?.id);
    } catch {}
  };
  // SA_EVENTS: the Story Atom service pushes every job/operator change; the UI reloads on push. Poll is a 10 s fallback.
  const SA = (import.meta as any).env?.VITE_SA_URL || 'http://localhost:7788';
  const es = new EventSource(SA + '/events');
  es.addEventListener('update', () => pull());
  es.onopen = () => { pill.title = 'connected to Story Atom service'; };
  es.onerror = () => { pill.title = 'Story Atom service not reachable — falling back to polling'; };
  setInterval(pull, 10000);
  (window as any).__sa = { url: SA, control: (run: string, action: string, text?: string) => fetch(`${SA}/api/runs/${run}/control`, { method: 'POST', body: JSON.stringify({ action, text }) }).then(r => r.json()) };
}

refresh();
