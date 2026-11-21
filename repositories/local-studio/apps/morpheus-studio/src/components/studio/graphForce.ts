// A small, deterministic force simulation for the Project tab's graph: springs along links, repulsion
// between every pair (Barnes-Hut), a per-body pull toward a target, and collision. It runs to rest in
// one call, in a fixed order, with no randomness, so the same bodies always settle to the same picture.

export interface ForceBody {
  x: number;
  y: number;
  /** Collision radius. */
  r: number;
  /** How hard the body pushes the others away. */
  charge: number;
  /** Pull toward (gx, gy), separately along x and y. */
  kx: number;
  ky: number;
  gx: number;
  gy: number;
  fixed?: boolean;
}

export interface ForceLink { a: number; b: number; length: number; strength: number }

export interface SettleOptions { iterations?: number; theta?: number; pad?: number }

/** A tiny offset for bodies that sit exactly on top of each other, the same every run. */
const jiggle = (i: number) => ((i * 0.6180339887) % 1 - 0.5) * 1e-3;

export function settle(bodies: ForceBody[], links: ForceLink[], opts: SettleOptions = {}): void {
  const n = bodies.length;
  if (!n) return;
  const iterations = opts.iterations ?? 300;
  const theta2 = (opts.theta ?? 0.9) ** 2;
  const pad = opts.pad ?? 6;
  const x = new Float64Array(n), y = new Float64Array(n), vx = new Float64Array(n), vy = new Float64Array(n);
  const charge = new Float64Array(n);
  bodies.forEach((b, i) => { x[i] = b.x; y[i] = b.y; charge[i] = -b.charge; });

  // A body with many links gives way less along each of them (d3-force's link bias).
  const count = new Float64Array(n);
  for (const l of links) { count[l.a]++; count[l.b]++; }
  const bias = links.map((l) => count[l.a] / (count[l.a] + count[l.b]));

  const tree = new QuadTree(n);
  const alphaMin = 0.001, alphaDecay = 1 - alphaMin ** (1 / iterations), keep = 0.6;
  let alpha = 1;
  for (let it = 0; it < iterations; it++) {
    alpha += -alpha * alphaDecay;

    links.forEach((l, i) => {
      let dx = x[l.b] + vx[l.b] - x[l.a] - vx[l.a], dy = y[l.b] + vy[l.b] - y[l.a] - vy[l.a];
      if (!dx && !dy) { dx = jiggle(i); dy = jiggle(i + 1); }
      const d = Math.sqrt(dx * dx + dy * dy);
      const k = ((d - l.length) / d) * alpha * l.strength;
      dx *= k; dy *= k;
      vx[l.b] -= dx * bias[i]; vy[l.b] -= dy * bias[i];
      vx[l.a] += dx * (1 - bias[i]); vy[l.a] += dy * (1 - bias[i]);
    });

    tree.build(x, y, charge, n);
    for (let i = 0; i < n; i++) tree.push(i, x, y, charge, vx, vy, alpha, theta2);

    for (let i = 0; i < n; i++) {
      const b = bodies[i];
      vx[i] += (b.gx - x[i]) * b.kx * alpha;
      vy[i] += (b.gy - y[i]) * b.ky * alpha;
    }

    collide(bodies, x, y, vx, vy, pad, 0.7);

    for (let i = 0; i < n; i++) {
      if (bodies[i].fixed) { vx[i] = 0; vy[i] = 0; continue; }
      x[i] += vx[i] *= keep;
      y[i] += vy[i] *= keep;
    }
  }

  bodies.forEach((b, i) => { b.x = x[i]; b.y = y[i]; });
  separate(bodies, pad);
}

/** Push apart whatever still overlaps, outright, without moving fixed bodies. */
export function separate(bodies: ForceBody[], pad = 6): void {
  const n = bodies.length;
  const x = Float64Array.from(bodies, (b) => b.x), y = Float64Array.from(bodies, (b) => b.y);
  const vx = new Float64Array(n), vy = new Float64Array(n);
  for (let round = 0; round < 40; round++) {
    if (!collide(bodies, x, y, vx, vy, pad, 1)) break;
    for (let i = 0; i < n; i++) {
      if (!bodies[i].fixed) { x[i] += vx[i]; y[i] += vy[i]; }
      vx[i] = 0; vy[i] = 0;
    }
  }
  bodies.forEach((b, i) => { b.x = x[i]; b.y = y[i]; });
}

/** Push overlapping bodies apart through their velocities; the bigger one gives way less. True if any overlapped. */
function collide(bodies: ForceBody[], x: Float64Array, y: Float64Array, vx: Float64Array, vy: Float64Array, pad: number, strength: number): boolean {
  const n = bodies.length;
  let maxR = 0;
  for (const b of bodies) maxR = Math.max(maxR, b.r);
  const cell = 2 * maxR + pad;
  const grid = new Map<number, number[]>();
  const key = (cx: number, cy: number) => (cx + 32768) * 65536 + (cy + 32768);
  const cellOf = new Int32Array(n * 2);
  for (let i = 0; i < n; i++) {
    const cx = Math.floor((x[i] + vx[i]) / cell), cy = Math.floor((y[i] + vy[i]) / cell);
    cellOf[i * 2] = cx; cellOf[i * 2 + 1] = cy;
    const k = key(cx, cy);
    (grid.get(k) ?? grid.set(k, []).get(k)!).push(i);
  }
  let hit = false;
  for (let i = 0; i < n; i++) {
    const cx = cellOf[i * 2], cy = cellOf[i * 2 + 1];
    for (let ox = -1; ox <= 1; ox++) {
      for (let oy = -1; oy <= 1; oy++) {
        const others = grid.get(key(cx + ox, cy + oy));
        if (!others) continue;
        for (const j of others) {
          if (j <= i) continue;
          const r = bodies[i].r + bodies[j].r + pad;
          let dx = x[i] + vx[i] - x[j] - vx[j], dy = y[i] + vy[i] - y[j] - vy[j];
          let d2 = dx * dx + dy * dy;
          if (d2 >= r * r) continue;
          hit = true;
          if (!dx && !dy) { dx = jiggle(i + j); dy = jiggle(i * 3 + j); d2 = dx * dx + dy * dy; }
          const d = Math.sqrt(d2), k = ((r - d) / d) * strength;
          const ri = bodies[i].r ** 2, rj = bodies[j].r ** 2;
          const fixedI = !!bodies[i].fixed, fixedJ = !!bodies[j].fixed;
          const wi = fixedI ? 0 : fixedJ ? 1 : rj / (ri + rj), wj = fixedJ ? 0 : fixedI ? 1 : 1 - wi;
          vx[i] += dx * k * wi; vy[i] += dy * k * wi;
          vx[j] -= dx * k * wj; vy[j] -= dy * k * wj;
        }
      }
    }
  }
  return hit;
}

/** A Barnes-Hut quadtree in flat arrays, rebuilt every tick: far groups of bodies push as one. */
class QuadTree {
  private cap: number;
  private size = 0;
  private x0!: Float64Array; private y0!: Float64Array; private w!: Float64Array;
  private cx!: Float64Array; private cy!: Float64Array; private q!: Float64Array;
  /** 0 empty, 1 a leaf holding bodies, 2 split into children. */
  private kind!: Uint8Array;
  private child!: Int32Array;
  private body!: Int32Array;
  private next: Int32Array;
  private stack: Int32Array;

  constructor(n: number) {
    this.cap = 0;
    this.grow(n * 4 + 16);
    this.next = new Int32Array(n);
    this.stack = new Int32Array(64);
  }

  private grow(cap: number) {
    const keep = this.size;
    const f64 = (old: Float64Array | undefined) => { const a = new Float64Array(cap); if (old) a.set(old.subarray(0, keep)); return a; };
    this.x0 = f64(this.x0); this.y0 = f64(this.y0); this.w = f64(this.w);
    this.cx = f64(this.cx); this.cy = f64(this.cy); this.q = f64(this.q);
    const kind = new Uint8Array(cap); if (this.kind) kind.set(this.kind.subarray(0, keep)); this.kind = kind;
    const child = new Int32Array(cap * 4); if (this.child) child.set(this.child.subarray(0, keep * 4)); this.child = child;
    const body = new Int32Array(cap); if (this.body) body.set(this.body.subarray(0, keep)); this.body = body;
    this.cap = cap;
  }

  private alloc(x0: number, y0: number, w: number): number {
    if (this.size >= this.cap) this.grow(this.cap * 2);
    const i = this.size++;
    this.x0[i] = x0; this.y0[i] = y0; this.w[i] = w;
    this.kind[i] = 0; this.body[i] = -1;
    this.child.fill(-1, i * 4, i * 4 + 4);
    return i;
  }

  build(x: Float64Array, y: Float64Array, q: Float64Array, n: number) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (let i = 0; i < n; i++) {
      minX = Math.min(minX, x[i]); maxX = Math.max(maxX, x[i]);
      minY = Math.min(minY, y[i]); maxY = Math.max(maxY, y[i]);
    }
    this.size = 0;
    this.alloc(minX, minY, Math.max(maxX - minX, maxY - minY) + 1);
    for (let i = 0; i < n; i++) this.insert(i, x, y);
    // Children are always made after their parent, so walking backwards sums each group before its parent needs it.
    for (let nd = this.size - 1; nd >= 0; nd--) {
      let sq = 0, sw = 0, sx = 0, sy = 0;
      if (this.kind[nd] === 1) {
        for (let b = this.body[nd]; b >= 0; b = this.next[b]) { const a = Math.abs(q[b]); sq += q[b]; sw += a; sx += a * x[b]; sy += a * y[b]; }
      } else if (this.kind[nd] === 2) {
        for (let k = 0; k < 4; k++) {
          const c = this.child[nd * 4 + k];
          if (c < 0) continue;
          const a = Math.abs(this.q[c]);
          sq += this.q[c]; sw += a; sx += a * this.cx[c]; sy += a * this.cy[c];
        }
      }
      this.q[nd] = sq;
      this.cx[nd] = sw ? sx / sw : this.x0[nd] + this.w[nd] / 2;
      this.cy[nd] = sw ? sy / sw : this.y0[nd] + this.w[nd] / 2;
    }
  }

  private insert(i: number, x: Float64Array, y: Float64Array) {
    let nd = 0;
    for (;;) {
      if (this.kind[nd] === 0) { this.kind[nd] = 1; this.body[nd] = i; this.next[i] = -1; return; }
      if (this.kind[nd] === 1) {
        const j = this.body[nd];
        // Bodies on the same spot (or a square too small to split) share the leaf.
        if ((x[j] === x[i] && y[j] === y[i]) || this.w[nd] < 1e-3) { this.next[i] = j; this.body[nd] = i; return; }
        this.kind[nd] = 2;
        this.body[nd] = -1;
        const k = this.quadrant(nd, x[j], y[j]);
        const c = this.sub(nd, k);
        this.kind[c] = 1; this.body[c] = j;
        continue;
      }
      const k = this.quadrant(nd, x[i], y[i]);
      const c = this.child[nd * 4 + k];
      if (c < 0) { const s = this.sub(nd, k); this.kind[s] = 1; this.body[s] = i; this.next[i] = -1; return; }
      nd = c;
    }
  }

  private quadrant(nd: number, px: number, py: number): number {
    const h = this.w[nd] / 2;
    return (px >= this.x0[nd] + h ? 1 : 0) + (py >= this.y0[nd] + h ? 2 : 0);
  }

  private sub(nd: number, k: number): number {
    const h = this.w[nd] / 2;
    const c = this.alloc(this.x0[nd] + (k & 1 ? h : 0), this.y0[nd] + (k & 2 ? h : 0), h);
    this.child[nd * 4 + k] = c;
    return c;
  }

  /** Every other body's push on body i, the far ones grouped. */
  push(i: number, x: Float64Array, y: Float64Array, q: Float64Array, vx: Float64Array, vy: Float64Array, alpha: number, theta2: number) {
    let top = 0;
    this.stack[top++] = 0;
    while (top) {
      const nd = this.stack[--top];
      const kind = this.kind[nd];
      if (!kind) continue;
      let dx = this.cx[nd] - x[i], dy = this.cy[nd] - y[i];
      let l = dx * dx + dy * dy;
      const w = this.w[nd];
      if (kind === 2) {
        if ((w * w) / theta2 < l) {
          if (l < 1) l = Math.sqrt(l);
          const f = (this.q[nd] * alpha) / l;
          vx[i] += dx * f; vy[i] += dy * f;
        } else {
          if (top + 4 > this.stack.length) { const s = new Int32Array(this.stack.length * 2); s.set(this.stack); this.stack = s; }
          for (let k = 0; k < 4; k++) { const c = this.child[nd * 4 + k]; if (c >= 0) this.stack[top++] = c; }
        }
        continue;
      }
      for (let b = this.body[nd]; b >= 0; b = this.next[b]) {
        if (b === i) continue;
        dx = x[b] - x[i]; dy = y[b] - y[i];
        if (!dx && !dy) { dx = jiggle(i + b); dy = jiggle(i * 7 + b); }
        l = dx * dx + dy * dy;
        if (l < 1) l = Math.sqrt(l);
        const f = (q[b] * alpha) / l;
        vx[i] += dx * f; vy[i] += dy * f;
      }
    }
  }
}
