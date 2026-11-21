// Source pane — the input text, cut exactly the way the engine cuts it.
//
// "engine" mode (default): one rounded box per temporal point, using the byte ranges that
//   src/pregraph/beat_chunker.js produced for this graph. Boxes alternate two tones. When a time
//   point is in focus, the context it borrows from its neighbours (the engine's overlap) is
//   outlined with a dashed border inside the neighbouring boxes.
// "spec25" mode: 25-token slices (cl100k_base), as the master spec describes. The engine does NOT
//   currently cut this way — shown for comparison only.
import { Tiktoken } from 'js-tiktoken/lite';
import cl100k_base from 'js-tiktoken/ranks/cl100k_base';
import './source-view.css';

export interface TimePoint { id: string; index: number; label: string; start?: number; end?: number }
const esc = (s: string) => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));

export type SourceMode = 'engine' | 'spec25';
type TPx = TimePoint & { overlap_prev?: number; overlap_next?: number; est_tokens?: number };
const CHARS_PER_TOKEN = 4;           // the engine's own estimate (beat_chunker.js)

export class SourceView {
  mode: SourceMode = 'engine';
  info = '';
  private units: { el: HTMLElement; start: number; end: number; tp: number }[] = [];
  private ctxEls: { el: HTMLElement; owner: number; of: number }[] = [];
  private lo = 0; private hi = 0;

  constructor(private el: HTMLElement, private text: string, private tps: TPx[], private onPick: (i: number) => void = () => {}) {
    el.classList.add('sa-source-view');
    el.onclick = ev => {
      const u = (ev.target as HTMLElement).closest('[data-tp]') as HTMLElement | null;
      if (u) onPick(Number(u.dataset.tp));
    };
    el.onkeydown = ev => {
      if (ev.key !== 'Enter' && ev.key !== ' ') return;
      const u = (ev.target as HTMLElement).closest('[data-tp]') as HTMLElement | null;
      if (!u) return;
      ev.preventDefault();
      onPick(Number(u.dataset.tp));
    };
    this.render();
  }

  setMode(m: SourceMode) { this.mode = m; this.render(); this.focus(this.lo, this.hi); }

  private render() {
    this.units = []; this.ctxEls = [];
    if (this.mode === 'engine') this.renderEngine(); else this.renderSpec();
  }

  private renderEngine() {
    const t = this.text, tps = this.tps;
    const head = tps.length ? t.slice(0, tps[0].start ?? 0).trim() : t;
    let html = head ? `<div class="src-head">${esc(head)}</div>` : '';
    tps.forEach((tp, i) => {
      const s = tp.start ?? 0, e = tp.end ?? s;
      const body = t.slice(s, e);
      // overlap regions this box lends to its neighbours: the tail (→ next TP) and the head (→ previous TP)
      const prevN = tps[i - 1], nextN = tps[i + 1];
      const lendTail = nextN ? Math.min(body.length, (nextN.overlap_prev ?? 0) * CHARS_PER_TOKEN) : 0;
      const lendHead = prevN ? Math.min(body.length - lendTail, (prevN.overlap_next ?? 0) * CHARS_PER_TOKEN) : 0;
      const a = body.slice(0, lendHead), b = body.slice(lendHead, body.length - lendTail), c = body.slice(body.length - lendTail);
      html += `<div class="src-unit ${i % 2 ? 'b' : 'a'}" role="button" tabindex="0" data-tp="${i}" data-u="${i}">
        <div class="src-tag"><span>TP ${i + 1}</span><span>${esc(tp.label)}</span><span>~${tp.est_tokens ?? Math.round(body.length / CHARS_PER_TOKEN)} tok incl. overlap</span></div>${
        a ? `<span class="src-ctx" data-ctx="${i}" data-of="${i - 1}">${esc(a)}</span>` : ''}${esc(b)}${
        c ? `<span class="src-ctx" data-ctx="${i}" data-of="${i + 1}">${esc(c)}</span>` : ''}</div>`;
    });
    this.el.innerHTML = html;
    this.el.querySelectorAll<HTMLElement>('[data-u]').forEach(el => { const i = Number(el.dataset.u); this.units.push({ el, start: tps[i].start ?? 0, end: tps[i].end ?? 0, tp: i }); });
    this.el.querySelectorAll<HTMLElement>('[data-ctx]').forEach(el => this.ctxEls.push({ el, owner: Number(el.dataset.ctx), of: Number(el.dataset.of) }));
    this.info = `${tps.length} reasoning windows (scene + ~${(tps[1]?.overlap_prev ?? 200)} tok overlap) · ~${Math.round(this.text.length / CHARS_PER_TOKEN).toLocaleString()} tok est.`;
  }

  private renderSpec() {
    const enc = new Tiktoken(cl100k_base), ids = enc.encode(this.text);
    const toks: string[] = []; let pend: number[] = [];
    for (const id of ids) { pend.push(id); const s = enc.decode(pend); if (!s.includes('\uFFFD')) { toks.push(s); pend = []; } }
    if (pend.length) toks.push(enc.decode(pend));
    let html = '', off = 0;
    for (let b = 0; b * 25 < toks.length; b++) {
      const part = toks.slice(b * 25, (b + 1) * 25).join(''), start = off; off += part.length;
      const tp = Math.max(0, this.tps.findIndex(t => (t.start ?? 0) <= start && start < (t.end ?? 0)));
      html += `<span class="src-slice ${b % 2 ? 'b' : 'a'}" role="button" tabindex="0" data-tp="${tp}" data-u="${b}" data-s="${start}" data-e="${off}" title="slice ${b + 1} · tokens ${b * 25 + 1}–${Math.min(toks.length, (b + 1) * 25)}">${esc(part)}</span>`;
    }
    this.el.innerHTML = html;
    this.el.querySelectorAll<HTMLElement>('[data-u]').forEach(el => this.units.push({ el, start: Number(el.dataset.s), end: Number(el.dataset.e), tp: Number(el.dataset.tp) }));
    this.info = `${ids.length.toLocaleString()} tokens · ${this.units.length} time points of 25 tokens · cl100k_base`;
  }

  focus(lo: number, hi: number) {
    this.lo = lo; this.hi = hi;
    const s = this.tps[lo]?.start ?? 0, e = this.tps[hi]?.end ?? 0;
    let first: HTMLElement | undefined;
    for (const u of this.units) {
      const on = this.mode === 'engine' ? u.tp >= lo && u.tp <= hi : u.end > s && u.start < e;
      u.el.classList.toggle('in', on); if (on) first ??= u.el;
    }
    for (const c of this.ctxEls) c.el.classList.toggle('lent', c.of >= lo && c.of <= hi && !(c.owner >= lo && c.owner <= hi));
    first?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }
}
