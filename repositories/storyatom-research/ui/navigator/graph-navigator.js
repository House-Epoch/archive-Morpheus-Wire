// Story Atom · Graph Navigator
// Self-contained, dependency-free graph view meant to be embedded by any host app.
//
//   const nav = new GraphNavigator(el, { onSelect, onWindow });
//   nav.load({ timepoints, nodes, edges });      // whole graph
//   nav.addNode(n); nav.addEdge(e);              // progressive / live intake
//
// Graph format:
//   timepoints: [{ id, index, label, start?, end? }]
//   nodes:      [{ id, type: 'L4.CAST', label, props? }]   level is read from the type prefix
//   edges:      [{ source, target, kind? }]
(function (global) {
  'use strict';

  const TP = 'TIME_POINT';
  const LEVELS = ['L6', 'L5', 'L4', 'L3', 'L2', 'L1'];
  const LEVEL_NAMES = { L1: 'Root atoms', L2: 'Story foundations', L3: 'World & events', L4: 'Entities', L5: 'Structure', L6: 'Expression', U: 'Unassigned' };
  const HUE = { L1: 265, L2: 230, L3: 172, L4: 40, L5: 330, L6: 198, U: 220 };
  const levelOf = t => { const m = String(t).match(/^L([1-6])(?![0-9])/); return m ? 'L' + m[1] : 'U'; };
  const typeName = t => String(t).replace(/^L[1-6]\./, '').replace(/_/g, ' ');
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  class GraphNavigator {
    constructor(root, opts = {}) {
      this.root = root; this.opts = opts;
      this.nodes = new Map(); this.edges = []; this.adj = new Map(); this.tps = [];
      this.center = 0; this.span = 6; this.showTPs = true;
      this.hiddenLevels = new Set(); this.hiddenTypes = new Set(); this.solo = new Set();
      this.selected = null; this.hover = null;
      this.cam = { x: 0, y: 0, k: 1 };
      this._build(); this._bind();
      requestAnimationFrame(() => this._frame());
      if (opts.graph) this.load(opts.graph);
    }

    // ------------------------------------------------------------ data
    load(g) {
      this.nodes.clear(); this.edges = []; this.adj.clear(); this.tps = [];
      (g.timepoints || []).forEach(t => this.addTimepoint(t, true));
      (g.nodes || []).forEach(n => this.addNode(n, true));
      (g.edges || []).forEach(e => this.addEdge(e, true));
      this.center = Math.min(this.span / 2, Math.max(0, this.tps.length - 1));
      this._refreshPanels();
    }
    addTimepoint(t, quiet) {
      const n = { ...t, type: TP, label: t.label || `TP ${t.index + 1}`, level: 'T', x: 0, y: 0, vx: 0, vy: 0 };
      this.nodes.set(t.id, n); this.tps[t.index] = n; this.adj.set(t.id, new Set());
      if (!quiet) this._refreshPanels();
    }
    addNode(d, quiet) {
      const lvl = levelOf(d.type);
      const W = this.canvas.width / this.dpr || 800, H = this.canvas.height / this.dpr || 600;
      const n = { ...d, level: lvl, x: W / 2 + (Math.random() - .5) * 200, y: H / 2 + (Math.random() - .5) * 200, vx: 0, vy: 0, born: performance.now() };
      this.nodes.set(d.id, n); this.adj.set(d.id, new Set());
      if (!quiet) this._refreshPanels();
    }
    addEdge(e, quiet) {
      const a = this.nodes.get(e.source), b = this.nodes.get(e.target);
      if (!a || !b) return;
      this.edges.push({ ...e, a, b });
      this.adj.get(a.id).add(b.id); this.adj.get(b.id).add(a.id);
      // a new edge to a time point seeds the node near that point
      const tp = a.type === TP ? a : b.type === TP ? b : null, other = tp === a ? b : a;
      if (tp && other.type !== TP && (this.adj.get(other.id).size === 1)) { other.x = tp.x + (Math.random() - .5) * 60; other.y = tp.y - 80 - Math.random() * 60; }
      if (!quiet) this._dirtyPanels = true;
    }

    // ------------------------------------------------------------ visibility
    visible(n) {
      if (n.type === TP) return this.showTPs;
      if (this.solo.size) return this.solo.has(n.type);
      return !this.hiddenLevels.has(n.level) && !this.hiddenTypes.has(n.type);
    }
    inWindow(i) { return Math.abs(i - this.center) <= this.span / 2; }
    activity(n) {
      if (n.type === TP) return this.inWindow(n.index) ? 1 : 0;
      let a = 0;
      for (const id of this.adj.get(n.id)) { const m = this.nodes.get(id); if (m.type === TP && this.inWindow(m.index)) a++; }
      return a;
    }
    setWindow(center, span) {
      const max = Math.max(0, this.tps.length - 1);
      if (span !== undefined) this.span = Math.max(1, Math.min(Math.max(1, this.tps.length), span));
      this.center = Math.max(0, Math.min(max, center));
      this.vInput.value = this.span; this.vVal.textContent = Math.round(this.span);
      this.opts.onWindow && this.opts.onWindow(this.windowRange());
    }
    windowRange() { return [Math.max(0, Math.ceil(this.center - this.span / 2)), Math.min(this.tps.length - 1, Math.floor(this.center + this.span / 2))]; }

    // ------------------------------------------------------------ layout
    _tpX(i, W) {
      const gap = (W * 0.86) / Math.max(this.span, 1), d = i - this.center, half = this.span / 2;
      if (Math.abs(d) <= half) return W / 2 + d * gap;
      const over = Math.abs(d) - half;                       // compress points outside the window toward the edges
      return W / 2 + Math.sign(d) * (half * gap + Math.log1p(over) * gap * 0.35);
    }
    _step(W, H) {
      const timeline = this.showTPs, tpY = H - 30, top = 50;
      const levelY = l => tpY - 70 - (Number(l.slice(1)) - 1) * ((tpY - 70 - top) / 5);
      const list = [...this.nodes.values()].filter(n => n.type !== TP && this.visible(n));
      for (const t of this.tps) if (t) { t.x += (this._tpX(t.index, W) - t.x) * 0.25; t.y = tpY; }
      for (let i = 0; i < list.length; i++) {                   // repulsion
        const a = list[i];
        for (let j = i + 1; j < list.length; j++) {
          const b = list[j]; let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
          if (d2 > 40000) continue; if (d2 < 1) { dx = Math.random(); dy = Math.random(); d2 = 1; }
          const f = 260 / d2; a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
        }
      }
      for (const e of this.edges) {                            // springs
        const { a, b } = e;
        if (!this.visible(a) && a.type !== TP || !this.visible(b) && b.type !== TP) continue;
        if (a.type === TP || b.type === TP) {
          if (!timeline) continue;
          const tp = a.type === TP ? a : b, n = tp === a ? b : a;
          const w = this.inWindow(tp.index) ? 0.012 : 0.003; n.vx += (tp.x - n.x) * w;
          continue;
        }
        const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, f = (d - 70) * 0.004;
        a.vx += dx / d * f * d * 0.1; a.vy += dy / d * f * d * 0.1; b.vx -= dx / d * f * d * 0.1; b.vy -= dy / d * f * d * 0.1;
      }
      for (const n of list) {
        if (timeline) n.vy += (levelY(n.level === 'U' ? 'L3' : n.level) - n.y) * 0.03;
        else { n.vx += (W / 2 - n.x) * 0.004; n.vy += (H / 2 - n.y) * 0.004; }
        n.vx *= 0.82; n.vy *= 0.82;
        n.x += Math.max(-20, Math.min(20, n.vx)); n.y += Math.max(-20, Math.min(20, n.vy));
      }
    }

    // ------------------------------------------------------------ drawing
    _color(n, act, alpha) {
      if (n.type === TP) return `hsla(0,0%,${act ? 96 : 45}%,${alpha})`;
      const h = HUE[n.level] + (this._typeHue(n.type)), s = act ? 85 : 18, l = act ? 62 : 40;
      return `hsla(${h},${s}%,${l}%,${alpha})`;
    }
    _typeHue(t) { let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) % 997; return (h % 5 - 2) * 8; }
    _radius(n, act) {
      if (n.type === TP) return act ? 7 : 4;
      const deg = this.adj.get(n.id).size;
      return act ? 3.5 + 2.6 * Math.sqrt(act) + 0.5 * Math.sqrt(deg) : 2.2;
    }
    _frame() {
      const c = this.canvas, W = c.width / this.dpr, H = c.height / this.dpr, g = this.ctx;
      if (W > 0) { this._step(W, H); this._draw(g, W, H); this._drawBar(); }
      if (this._dirtyPanels) { this._dirtyPanels = false; this._refreshPanels(); }
      requestAnimationFrame(() => this._frame());
    }
    _draw(g, W, H) {
      g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); g.clearRect(0, 0, W, H);
      g.translate(this.cam.x, this.cam.y); g.scale(this.cam.k, this.cam.k);
      const sel = this.selected, near = sel ? this.adj.get(sel.id) : null;
      if (this.showTPs) {                                       // the time line
        const y = H - 30; g.strokeStyle = 'rgba(148,163,184,.35)'; g.lineWidth = 1;
        g.beginPath(); g.moveTo(-2000, y); g.lineTo(W + 2000, y); g.stroke();
      }
      for (const e of this.edges) {
        const { a, b } = e; if (!this.visible(a) || !this.visible(b)) continue;
        const act = Math.min(this.activity(a), this.activity(b)) > 0;
        const hot = sel && (a === sel || b === sel);
        g.strokeStyle = hot ? 'rgba(255,255,255,.75)' : act ? this._color(a.type === TP ? b : a, 1, .28) : 'rgba(100,116,139,.06)';
        g.lineWidth = hot ? 1.4 : act ? .8 : .5;
        g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke();
      }
      const drawList = [...this.nodes.values()].filter(n => this.visible(n)).map(n => ({ n, act: this.activity(n) })).sort((p, q) => p.act - q.act);
      for (const { n, act } of drawList) {
        const dim = sel && n !== sel && !near.has(n.id);
        const r = this._radius(n, act), born = n.born ? Math.min(1, (performance.now() - n.born) / 500) : 1;
        g.fillStyle = this._color(n, act, dim ? .15 : act ? .95 : .22);
        g.beginPath();
        if (n.type === TP) g.rect(n.x - r, n.y - r, r * 2, r * 2); else g.arc(n.x, n.y, r * born, 0, Math.PI * 2);
        g.fill();
        if (n === sel || n === this.hover) { g.strokeStyle = '#fff'; g.lineWidth = 1.5; g.stroke(); }
        if ((act && r > 7 && !dim) || n === sel || n === this.hover || (n.type === TP && act)) {
          g.fillStyle = dim ? 'rgba(226,232,240,.3)' : 'rgba(226,232,240,.9)';
          g.font = `${n.type === TP ? 10 : 11}px Segoe UI, sans-serif`; g.textAlign = 'center';
          const lab = n.type === TP ? String(n.index + 1) : n.label.length > 28 ? n.label.slice(0, 27) + '…' : n.label;
          g.fillText(lab, n.x, n.type === TP ? n.y + 18 : n.y - r - 4);
        }
      }
    }
    _drawBar() {
      const c = this.bar, g = this.barCtx, W = c.width / this.dpr, H = c.height / this.dpr, n = this.tps.length;
      g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0); g.clearRect(0, 0, W, H);
      if (!n) return;
      const x = i => 12 + (i / Math.max(n - 1, 1)) * (W - 24);
      const maxDeg = Math.max(1, ...this.tps.map(t => t ? this.adj.get(t.id).size : 0));
      const [lo, hi] = this.windowRange();
      g.fillStyle = 'rgba(56,189,248,.14)'; g.fillRect(x(lo) - 6, 4, x(hi) - x(lo) + 12, H - 8);
      g.strokeStyle = 'rgba(56,189,248,.8)'; g.strokeRect(x(lo) - 6, 4, x(hi) - x(lo) + 12, H - 8);
      this.tps.forEach((t, i) => {
        if (!t) return; const d = this.adj.get(t.id).size / maxDeg, on = i >= lo && i <= hi;
        g.fillStyle = on ? `rgba(226,232,240,${.5 + d * .5})` : `rgba(100,116,139,${.3 + d * .4})`;
        const h = 6 + d * (H - 20); g.fillRect(x(i) - 2, H / 2 - h / 2, 4, h);
      });
    }

    // ------------------------------------------------------------ UI
    _build() {
      this.root.classList.add('gn');
      this.root.innerHTML = `
        <div class="gn-stage">
          <canvas class="gn-canvas"></canvas>
          <div class="gn-vbar" title="How many time points are in focus"><div class="gn-cap">IN VIEW</div>
            <input class="gn-span" type="range" min="1" max="20" step="1" value="6"><div class="gn-vval">6</div></div>
          <div class="gn-hud"></div>
          <div class="gn-hbar" title="Drag or scroll to move through time"><canvas></canvas></div>
        </div>
        <aside class="gn-side">
          <section class="gn-vis"></section>
          <section class="gn-detail"><div class="gn-empty">Click a node to inspect it</div></section>
        </aside>`;
      this.canvas = this.root.querySelector('.gn-canvas'); this.ctx = this.canvas.getContext('2d');
      this.bar = this.root.querySelector('.gn-hbar canvas'); this.barCtx = this.bar.getContext('2d');
      this.vInput = this.root.querySelector('.gn-span'); this.vVal = this.root.querySelector('.gn-vval');
      this.hud = this.root.querySelector('.gn-hud');
      this.visEl = this.root.querySelector('.gn-vis'); this.detailEl = this.root.querySelector('.gn-detail');
      this.dpr = window.devicePixelRatio || 1;
      const fit = () => {
        for (const cv of [this.canvas, this.bar]) { const r = cv.getBoundingClientRect(); cv.width = r.width * this.dpr; cv.height = r.height * this.dpr; }
      };
      new ResizeObserver(fit).observe(this.root); fit();
    }
    _world(ev) {
      const r = this.canvas.getBoundingClientRect();
      return { x: (ev.clientX - r.left - this.cam.x) / this.cam.k, y: (ev.clientY - r.top - this.cam.y) / this.cam.k };
    }
    _hit(p) {
      let best = null, bd = Infinity;
      for (const n of this.nodes.values()) {
        if (!this.visible(n)) continue;
        const d = Math.hypot(n.x - p.x, n.y - p.y), r = this._radius(n, this.activity(n)) + 4;
        if (d < r && d < bd) { best = n; bd = d; }
      }
      return best;
    }
    _bind() {
      const cv = this.canvas; let drag = null;
      cv.addEventListener('mousedown', ev => { drag = { x: ev.clientX, y: ev.clientY, cx: this.cam.x, cy: this.cam.y, moved: false }; });
      window.addEventListener('mousemove', ev => {
        if (drag) { const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true; this.cam.x = drag.cx + dx; this.cam.y = drag.cy + dy; }
        else if (ev.target === cv) { this.hover = this._hit(this._world(ev)); cv.style.cursor = this.hover ? 'pointer' : 'grab'; }
      });
      window.addEventListener('mouseup', ev => { if (drag && !drag.moved && ev.target === cv) this.select(this._hit(this._world(ev))); drag = null; });
      cv.addEventListener('wheel', ev => {
        ev.preventDefault(); const r = cv.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
        const k = Math.max(.3, Math.min(4, this.cam.k * (ev.deltaY < 0 ? 1.1 : 0.9)));
        this.cam.x = mx - (mx - this.cam.x) * (k / this.cam.k); this.cam.y = my - (my - this.cam.y) * (k / this.cam.k); this.cam.k = k;
      }, { passive: false });
      cv.addEventListener('dblclick', () => { this.cam = { x: 0, y: 0, k: 1 }; });

      const barPos = ev => { const r = this.bar.getBoundingClientRect(); return ((ev.clientX - r.left - 12) / (r.width - 24)) * Math.max(this.tps.length - 1, 1); };
      let barDrag = false;
      this.bar.addEventListener('mousedown', ev => { barDrag = true; this.setWindow(barPos(ev)); });
      window.addEventListener('mousemove', ev => { if (barDrag) this.setWindow(barPos(ev)); });
      window.addEventListener('mouseup', () => { barDrag = false; });
      this.bar.addEventListener('wheel', ev => { ev.preventDefault(); this.setWindow(this.center + Math.sign(ev.deltaY || ev.deltaX)); }, { passive: false });
      this.vInput.addEventListener('input', () => this.setWindow(this.center, Number(this.vInput.value)));
      window.addEventListener('keydown', ev => {
        if (ev.target.tagName === 'INPUT') return;
        if (ev.key === 'ArrowRight') this.setWindow(this.center + 1);
        if (ev.key === 'ArrowLeft') this.setWindow(this.center - 1);
        if (ev.key === 'ArrowUp') this.setWindow(this.center, this.span + 1);
        if (ev.key === 'ArrowDown') this.setWindow(this.center, this.span - 1);
        if (ev.key === 'Escape') this.select(null);
      });

      this.visEl.addEventListener('click', ev => {
        const b = ev.target.closest('[data-act]'); if (!b) return;
        const { act, key } = b.dataset;
        const flip = (set, k) => set.has(k) ? set.delete(k) : set.add(k);
        if (act === 'level') flip(this.hiddenLevels, key);
        if (act === 'type') flip(this.hiddenTypes, key);
        if (act === 'solo') flip(this.solo, key);
        if (act === 'tps') this.showTPs = !this.showTPs;
        if (act === 'reset') { this.hiddenLevels.clear(); this.hiddenTypes.clear(); this.solo.clear(); this.showTPs = true; }
        this._refreshPanels();
      });
      this.detailEl.addEventListener('click', ev => {
        const b = ev.target.closest('[data-node]'); if (!b) return;
        const n = this.nodes.get(b.dataset.node);
        if (n && n.type === TP) this.setWindow(n.index);
        this.select(n);
      });
    }
    select(n) {
      this.selected = n || null; this._renderDetail();
      this.opts.onSelect && this.opts.onSelect(this.selected);
    }

    _refreshPanels() {
      this.vInput.max = Math.max(1, this.tps.length); this.setWindow(this.center);
      const byLevel = {};
      for (const n of this.nodes.values()) if (n.type !== TP) ((byLevel[n.level] ||= {})[n.type] = ((byLevel[n.level] || {})[n.type] || 0) + 1);
      const eye = on => `<span class="gn-eye ${on ? '' : 'off'}">${on ? '◉' : '○'}</span>`;
      const levels = [...LEVELS, ...(byLevel.U ? ['U'] : [])];
      const rows = levels.map(l => {
        const types = Object.entries(byLevel[l] || {}).sort();
        const total = types.reduce((a, [, c]) => a + c, 0), lon = !this.hiddenLevels.has(l);
        return `<div class="gn-level ${total ? '' : 'empty'}" style="--h:${HUE[l]}">
          <button data-act="level" data-key="${l}" class="gn-row gn-lrow">${eye(lon)}<b>${l === 'U' ? '?' : l}</b><span>${LEVEL_NAMES[l]}</span><i>${total || '—'}</i></button>
          ${types.map(([t, c]) => {
            const on = lon && !this.hiddenTypes.has(t), solo = this.solo.has(t);
            return `<div class="gn-trow"><button data-act="type" data-key="${esc(t)}" class="gn-row">${eye(on)}<span>${esc(typeName(t))}</span><i>${c}</i></button>
              <button data-act="solo" data-key="${esc(t)}" class="gn-solo ${solo ? 'on' : ''}" title="Solo this type (combine several)">S</button></div>`;
          }).join('')}
        </div>`;
      }).join('');
      this.visEl.innerHTML = `<div class="gn-h">Visibility ${this.solo.size ? `<span class="gn-tag">SOLO ×${this.solo.size}</span>` : ''}<button data-act="reset" class="gn-link">reset</button></div>
        <button data-act="tps" class="gn-row gn-tprow">${eye(this.showTPs)}<b>T</b><span>Time points ${this.showTPs ? '— anchored' : '— radial'}</span><i>${this.tps.length}</i></button>
        ${rows}`;
      this._renderDetail();
    }
    _renderDetail() {
      const n = this.selected;
      if (!n) { this.detailEl.innerHTML = '<div class="gn-empty">Click a node to inspect it</div>'; return; }
      const nb = [...this.adj.get(n.id)].map(id => this.nodes.get(id));
      const groups = {}; for (const m of nb) (groups[m.type] ||= []).push(m);
      const tpList = (groups[TP] || []).sort((a, b) => a.index - b.index); delete groups[TP];
      const props = Object.entries(n.props || {}).filter(([, v]) => typeof v !== 'object');
      this.detailEl.innerHTML = `
        <div class="gn-dtype" style="--h:${HUE[n.level] || 0}">${n.type === TP ? 'TIME POINT ' + (n.index + 1) : esc(n.level + ' · ' + typeName(n.type))}</div>
        <div class="gn-dtitle">${esc(n.label)}</div>
        <div class="gn-dmeta">${nb.length} connection(s)${n.type === TP ? '' : ` · in ${tpList.length} time point(s)`}</div>
        ${props.length ? `<div class="gn-props">${props.map(([k, v]) => `<div><span>${esc(k)}</span>${esc(v)}</div>`).join('')}</div>` : ''}
        ${tpList.length ? `<div class="gn-sub">Time points</div><div class="gn-chips">${tpList.map(t => `<button data-node="${t.id}" class="gn-chip ${this.inWindow(t.index) ? 'on' : ''}">${t.index + 1}</button>`).join('')}</div>` : ''}
        ${Object.entries(groups).map(([t, ms]) => `<div class="gn-sub">${esc(typeName(t))} · ${ms.length}</div>
          <div class="gn-list">${ms.slice(0, 40).map(m => `<button data-node="${m.id}">${esc(m.label)}</button>`).join('')}${ms.length > 40 ? `<div class="gn-more">+${ms.length - 40} more</div>` : ''}</div>`).join('')}`;
    }
  }

  global.GraphNavigator = GraphNavigator;
})(window);
