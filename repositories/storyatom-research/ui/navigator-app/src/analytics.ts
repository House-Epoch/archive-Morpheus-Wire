// Live analytics panel (research shell only). Takes over the source panel when switched on.
// Reads /api/runs — the same records and the same mechanical verdict the PDF dossier uses —
// and refreshes itself the moment a run record is written to records/runs.
import { esc } from '@storyatom/graph-navigator';

type Metric = { value: number; unit?: string; note?: string; better?: 'higher' | 'lower' };
type Stage = { status: string; duration_ms?: number; error?: string; metrics?: Record<string, Metric>; node_counts?: Record<string, number>; observations?: string[]; accuracy?: { checked: number; correct: number; key: string } };
type Run = { run_id: string; timestamp: string; label: string; question: string; change: string; stages: Record<string, Stage> };
type Row = { run: Run; verdict: { v: 'pass' | 'watch' | 'fail'; reasons: { level: string; text: string }[] } };

const STAGES: [string, string][] = [['pregraph', 'Pre-graph'], ['adjust', 'Graph adjustment'], ['use', 'Using']];
const V = { pass: ['PASS', '#3ddc84'], watch: ['WATCH', '#ffb547'], fail: ['FAIL', '#ff5c6c'] } as const;
const ST: Record<string, string> = { ran: '#3ddc84', failed: '#ff5c6c', skipped: '#94a0c0', not_reached: '#4a5578' };
const ms = (v?: number) => v == null ? '—' : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`;
const num = (v: number) => v.toLocaleString();

export class AnalyticsPanel {
  private rows: Row[] = []; private invalid: { file: string }[] = []; private pick = -1;
  constructor(private el: HTMLElement) {
    el.onchange = e => { const s = e.target as HTMLSelectElement; if (s.dataset.run != null) { this.pick = Number(s.value); this.render(); } };
    import.meta.hot?.on('storyatom:runs', () => this.refresh(true));
  }
  async refresh(live = false) {
    const d = await (await fetch('/api/runs')).json();
    const wasLatest = this.pick === -1 || this.pick === this.rows.length - 1;
    this.rows = d.runs; this.invalid = d.invalid;
    if (wasLatest) this.pick = this.rows.length - 1;     // follow the newest run unless you've picked an older one
    this.render(live);
  }
  private render(flash = false) {
    if (!this.rows.length) { this.el.innerHTML = `<div class="p-5 text-ink-500">No run records yet. Runs written with writeRunRecord() to records/runs appear here instantly.</div>`; return; }
    const { run, verdict } = this.rows[this.pick], [vl, vc] = V[verdict.v];
    const prev = this.rows[this.pick - 1]?.run;
    const total = (r: Run) => Object.values(r.stages).reduce((a, s) => a + (s.duration_ms ?? 0), 0);
    this.el.innerHTML = `
    <div class="flex items-center gap-2 border-b border-ink-700 px-4 py-2">
      <span class="relative flex size-2"><span class="absolute inline-flex size-full animate-ping rounded-full bg-[#3ddc84] opacity-60"></span><span class="relative inline-flex size-2 rounded-full bg-[#3ddc84]"></span></span>
      <span class="text-[10px] font-semibold uppercase tracking-[.18em] text-ink-300">Live</span>
      <select data-run class="ml-auto max-w-[250px] rounded-lg border border-ink-700 bg-ink-850 px-2 py-1 text-[11px] text-ink-100 outline-none">
        ${this.rows.map((r, i) => `<option value="${i}" ${i === this.pick ? 'selected' : ''}>#${i + 1} · ${esc(r.run.label)}</option>`).reverse().join('')}</select>
    </div>
    <div class="min-h-0 space-y-3 overflow-auto p-4 ${flash ? 'animate-pulse [animation-iteration-count:2]' : ''}">
      <div class="rounded-xl border p-3" style="border-color:${vc}66;background:${vc}12">
        <div class="flex items-center gap-2"><span class="rounded-md px-2 py-0.5 text-[11px] font-bold text-ink-950" style="background:${vc}">${vl}</span>
          <span class="text-[11px] text-ink-300">${new Date(run.timestamp).toLocaleString()}</span>
          <span class="ml-auto text-[13px] font-semibold tabular-nums">${ms(total(run))}</span></div>
        <div class="mt-2 text-[12.5px] font-semibold">${esc(run.label)}</div>
        <div class="mt-1 text-[11px] text-ink-300"><b class="text-ink-100">Q</b> ${esc(run.question)}</div>
        <div class="mt-0.5 text-[11px] text-ink-300"><b class="text-ink-100">Changed</b> ${esc(run.change)}</div>
        ${verdict.reasons.length ? `<ul class="mt-2 space-y-0.5 text-[11px]">${verdict.reasons.map(x => `<li style="color:${x.level === 'fail' ? V.fail[1] : x.level === 'watch' ? V.watch[1] : '#94a0c0'}">• ${esc(x.text)}</li>`).join('')}</ul>` : ''}
      </div>
      ${this.trend()}
      ${STAGES.map(([k, name]) => this.stage(name, run.stages[k], prev?.stages[k])).join('')}
      ${this.invalid.length ? `<div class="rounded-xl border border-[#ff5c6c66] p-3 text-[11px] text-[#ff5c6c]">${this.invalid.length} record(s) rejected by the validator: ${this.invalid.map(i => esc(i.file)).join(', ')}</div>` : ''}
    </div>`;
  }
  private stage(name: string, s?: Stage, p?: Stage) {
    if (!s) return '';
    const c = ST[s.status] ?? '#4a5578', dim = s.status === 'not_reached' || s.status === 'skipped';
    const metrics = Object.entries(s.metrics ?? {}).map(([k, m]) => {
      const pv = p?.metrics?.[k]?.value; let d = '', col = '#94a0c0';
      if (pv != null && pv !== 0) {
        const r = (m.value - pv) / Math.abs(pv); d = `${r >= 0 ? '+' : ''}${(r * 100).toFixed(1)}%`;
        if (m.better && Math.abs(r) >= 0.1) col = (m.better === 'higher' ? r > 0 : r < 0) ? '#3ddc84' : '#ff5c6c';
      }
      return `<div class="flex items-baseline gap-2 border-t border-ink-700/60 py-1"><span class="truncate text-ink-300" title="${esc(m.note ?? '')}">${esc(k.replace(/_/g, ' '))}</span>
        <span class="ml-auto font-semibold tabular-nums">${num(m.value)}</span><span class="w-12 text-ink-500">${esc(m.unit ?? '')}</span><span class="w-14 text-right tabular-nums" style="color:${col}">${d}</span></div>`;
    }).join('');
    return `<div class="rounded-xl border border-ink-700 bg-ink-850/60 p-3 ${dim ? 'opacity-50' : ''}">
      <div class="flex items-center gap-2"><span class="size-2 rounded-full" style="background:${c}"></span><span class="text-[12px] font-semibold">${name}</span>
        <span class="text-[10px] uppercase tracking-wider" style="color:${c}">${s.status.replace('_', ' ')}</span><span class="ml-auto tabular-nums text-ink-300">${ms(s.duration_ms)}</span></div>
      ${s.error ? `<div class="mt-1 text-[11px] text-[#ff5c6c]">${esc(s.error)}</div>` : ''}
      ${metrics ? `<div class="mt-2 text-[11px]">${metrics}</div>` : ''}
      ${s.observations?.length ? `<ul class="mt-2 space-y-1 text-[10.5px] text-ink-300">${s.observations.map(o => `<li>— ${esc(o)}</li>`).join('')}</ul>` : ''}
    </div>`;
  }
  private trend() {
    const t = this.rows.map(r => Object.values(r.run.stages).reduce((a, s) => a + (s.duration_ms ?? 0), 0));
    if (t.length < 2) return `<div class="rounded-xl border border-dashed border-ink-700 p-3 text-[11px] text-ink-500">Trend appears after the second run (total time across runs).</div>`;
    const W = 340, H = 54, mx = Math.max(...t), x = (i: number) => 6 + i * (W - 12) / (t.length - 1), y = (v: number) => H - 6 - (v / mx) * (H - 12);
    return `<div class="rounded-xl border border-ink-700 bg-ink-850/60 p-3"><div class="text-[10px] uppercase tracking-[.16em] text-ink-500">Total time · all runs</div>
      <svg viewBox="0 0 ${W} ${H}" class="mt-1 w-full"><polyline fill="none" stroke="#5cc8ff" stroke-width="2" points="${t.map((v, i) => `${x(i)},${y(v)}`).join(' ')}"/>
      ${t.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="${i === this.pick ? 4 : 2.5}" fill="${i === this.pick ? '#ffb547' : '#5cc8ff'}"/>`).join('')}</svg></div>`;
  }
}
