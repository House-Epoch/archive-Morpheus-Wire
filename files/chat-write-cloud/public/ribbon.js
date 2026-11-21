// <ll-ribbon> — live port of the Morpheus Wire loader ribbon (MorpheusRibbonAnimation).
// Attributes: size (px, default 40), wraps (8–24), echoes (0–7), aura (present = on).
// Variable-speed spin with pose holds, 7 phase-shifted echoes, highlight sweep,
// drifting second trace, breathing aura. One rAF loop drives every instance.
const NS = 'http://www.w3.org/2000/svg';
const TAU = Math.PI * 2;
const cores = new Map();
const live = new Set();
let uid = 0;
let rafId = 0;

function core(wraps, steps) {
  const key = wraps + ':' + steps;
  if (cores.has(key)) return cores.get(key);
  const T = wraps * steps, xs = new Float64Array(T + 1), ys = new Float64Array(T + 1), zs = new Float64Array(T + 1);
  for (let i = 0; i <= T; i++) {
    const v = (i / T) * TAU * wraps;
    const X = 40 * Math.sin(v);
    const Y = -15 * Math.cos(v) + 26 * Math.cos(3 * v) - 12 * Math.cos(2 * v);
    const Z = 16 * Math.sin(2 * v);
    const d = 0.35 * Math.sin(v / wraps), cd = Math.cos(d), sd = Math.sin(d);
    xs[i] = X; ys[i] = Y * cd - Z * sd; zs[i] = Y * sd + Z * cd;
  }
  const g = { xs, ys, zs };
  cores.set(key, g);
  return g;
}

function ribbonPath(g, rot) {
  const c = Math.cos(rot), s = Math.sin(rot), parts = new Array(g.xs.length);
  for (let i = 0; i < g.xs.length; i++) {
    const yp = g.ys[i] * c - g.zs[i] * s, k = 150 / (150 + g.ys[i] * s + g.zs[i] * c);
    parts[i] = (50 + g.xs[i] * k).toFixed(2) + ',' + (50 + yp * k).toFixed(2);
  }
  return 'M' + parts.join(' L');
}

function el(tag, attrs, parent) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}

const reduceMotion = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function frame(now) {
  rafId = live.size ? requestAnimationFrame(frame) : 0;
  if (document.hidden) return;
  for (const r of live) r.tick(now);
}

class LLRibbon extends HTMLElement {
  connectedCallback() {
    if (this.svg) { this.start(); return; }
    const size = Number(this.getAttribute('size') || 40);
    const wraps = Math.max(8, Math.min(24, Number(this.getAttribute('wraps') || (size < 80 ? 12 : 24))));
    const echoes = Math.max(0, Math.min(7, Number(this.getAttribute('echoes') ?? 7)));
    const w = size < 80 ? 1.8 : size < 200 ? 1.3 : 1;
    this.geo = core(wraps, size >= 200 ? 90 : size >= 80 ? 50 : 30);
    this.weight = w;
    this.style.cssText += `;display:inline-grid;place-items:center;position:relative;flex:none;width:${size}px;height:${size}px`;
    this.setAttribute('aria-hidden', 'true');

    if (this.hasAttribute('aura')) {
      this.aura = document.createElement('div');
      this.aura.style.cssText = 'position:absolute;inset:-15%;border-radius:50%;pointer-events:none;background:radial-gradient(circle,rgba(123,92,255,.22) 0%,rgba(77,201,255,.06) 40%,transparent 65%);filter:blur(32px)';
      this.appendChild(this.aura);
    }

    const id = 'llr' + (++uid);
    const svg = el('svg', { viewBox: '0 0 100 100', width: size, height: size, 'shape-rendering': 'geometricPrecision' });
    svg.style.cssText = 'position:relative;overflow:visible';
    const defs = el('defs', {}, svg);
    const base = el('linearGradient', { id: id + 'g', x1: 0, y1: 50, x2: 100, y2: 50, gradientUnits: 'userSpaceOnUse' }, defs);
    el('stop', { offset: 0, 'stop-color': '#7B5CFF', 'stop-opacity': 0.38 }, base);
    el('stop', { offset: 1, 'stop-color': '#4DC9FF', 'stop-opacity': 0.38 }, base);
    this.grad = el('linearGradient', { id: id + 'h', x1: -50, y1: -50, x2: 0, y2: 0, gradientUnits: 'userSpaceOnUse' }, defs);
    [[0, '#7B5CFF', 0], [0.45, '#B3B5FF', 0.25], [0.5, '#FFFFFF', 1], [0.55, '#4DC9FF', 0.95], [1, '#4DC9FF', 0]]
      .forEach(([o, c, a]) => el('stop', { offset: o, 'stop-color': c, 'stop-opacity': a }, this.grad));
    for (const [suffix, dev, pad] of [['f', 1.4, 20], ['b', 2.6, 30]]) {
      const f = el('filter', { id: id + suffix, x: -pad + '%', y: -pad + '%', width: 100 + 2 * pad + '%', height: 100 + 2 * pad + '%' }, defs);
      el('feGaussianBlur', { stdDeviation: dev, result: 'b' }, f);
      const m = el('feMerge', {}, f);
      el('feMergeNode', { in: 'b' }, m);
      el('feMergeNode', { in: 'SourceGraphic' }, m);
    }
    const g = el('g', {}, svg);
    g.style.mixBlendMode = 'screen';
    const d0 = ribbonPath(this.geo, 0);
    const line = (stroke, sw, op, filter) => el('path', {
      d: d0, fill: 'none', stroke: `url(#${id}${stroke})`, 'stroke-width': (sw * w).toFixed(2), opacity: op,
      filter: `url(#${id}${filter})`, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke'
    }, g);
    // Echo layout from the loader: delays -1, +1, -2, +2, -3, +3, -4.
    this.echoes = Array.from({ length: echoes }, (_, i) => {
      const dist = Math.ceil((i + 1) / 2);
      return { delay: (i % 2 === 0 ? -1 : 1) * dist, dist, path: line('g', 0.45 - dist * 0.04, (0.42 - dist * 0.07).toFixed(2), 'f') };
    });
    this.base = line('g', 0.55, 0.6, 'f');
    this.trace = line('h', 1.2, 0, 'b');
    this.trace2 = line('h', 0.8, 0, 'f');
    this.appendChild(svg);
    this.svg = svg;
    this.state = { phase: 0, poseT: 0, delay: 0, armed: true, tr: 0, last: 0, lastDraw: 0, t0: 0 };
    this.start();
  }

  start() {
    if (reduceMotion()) return;
    live.add(this);
    if (!rafId) rafId = requestAnimationFrame(frame);
  }

  disconnectedCallback() { live.delete(this); }

  tick(now) {
    const s = this.state;
    if (!s.last) { s.last = now; s.t0 = now; }
    const dt = Math.min(0.05, Math.max(0, (now - s.last) / 1000));
    s.last = now;
    // Fast mid-turn, near-stop "poses" at 0 and pi.
    s.phase += 0.8 * (0.08 + Math.sin(s.phase) ** 2) * dt;
    const pm = ((s.phase % TAU) + TAU) % TAU;
    const near = Math.min(pm, Math.abs(pm - Math.PI), TAU - pm) < 0.55;
    if (near) {
      s.delay += dt;
      if (s.delay > 1.2) s.poseT = Math.min(1.25, s.poseT + dt / 1.1);
      s.armed = false;
    } else if (!s.armed) {
      s.poseT = 0; s.delay = 0; s.armed = true;
    }
    s.tr += ((near ? 1 : 0) - s.tr) * Math.min(1, dt * 6);
    if (now - s.lastDraw < 33) return;
    s.lastDraw = now;

    const d = ribbonPath(this.geo, s.phase);
    this.base.setAttribute('d', d);
    this.trace.setAttribute('d', d);
    this.trace2.setAttribute('d', d);
    const breath = 0.55 + 0.45 * Math.sin(s.phase * 2 - Math.PI / 2);
    for (const e of this.echoes) {
      e.path.setAttribute('d', ribbonPath(this.geo, s.phase + e.delay * 0.09 * breath));
      e.path.setAttribute('stroke-width', ((0.45 - e.dist * 0.04) * (0.75 + 0.35 * breath) * this.weight).toFixed(3));
    }
    const a = -50 + s.poseT * 200;
    this.grad.setAttribute('x1', a); this.grad.setAttribute('y1', a);
    this.grad.setAttribute('x2', a + 50); this.grad.setAttribute('y2', a + 50);
    const t = (now - s.t0) / 1000;
    this.trace.setAttribute('opacity', (0.95 * s.tr).toFixed(3));
    this.trace2.setAttribute('opacity', (0.55 * s.tr).toFixed(3));
    this.trace2.setAttribute('transform', `translate(${(Math.sin(t * 0.7) * 1.5).toFixed(3)} ${(Math.cos(t * 0.7) * 1.5).toFixed(3)})`);
    if (this.aura) {
      const b = (Math.sin(t * Math.PI / 4 - Math.PI / 2) + 1) / 2;
      this.aura.style.transform = `scale(${(0.88 + 0.24 * b).toFixed(3)})`;
      this.aura.style.opacity = (0.55 + 0.45 * b).toFixed(3);
    }
  }
}

if (!customElements.get('ll-ribbon')) customElements.define('ll-ribbon', LLRibbon);
