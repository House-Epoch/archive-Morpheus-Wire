/**
 * Spatial-cell streaming + byte-budgeted LRU (Gate G / MCG-PROFILE-STREAMING).
 * Pure helpers — no WebGL; renderer/runtime attaches payloads via setPayload.
 */

import { loadExecutionProfile } from './resource-planner.mjs';

/**
 * @param {number} x
 * @param {number} z
 * @param {number} cellSizeM
 * @returns {{ cx: number, cz: number }}
 */
export function cellCoords(x, z, cellSizeM = 32) {
  const size = Number(cellSizeM) || 32;
  return {
    cx: Math.floor(Number(x) / size),
    cz: Math.floor(Number(z) / size),
  };
}

/**
 * Stable cell id string "cx,cz".
 */
export function cellKey(x, z, cellSizeM = 32) {
  const { cx, cz } = cellCoords(x, z, cellSizeM);
  return `${cx},${cz}`;
}

export function cellKeyFromCoords(cx, cz) {
  return `${cx},${cz}`;
}

/**
 * All cell keys within Chebyshev neighbor ring of focus (inclusive of center).
 * ring=0 → only focus; ring=1 → 3×3; ring=2 → 5×5.
 */
export function cellsInRing(cx, cz, ring = 1) {
  const r = Math.max(0, Math.floor(Number(ring) || 0));
  const keys = [];
  for (let dz = -r; dz <= r; dz += 1) {
    for (let dx = -r; dx <= r; dx += 1) {
      keys.push(cellKeyFromCoords(cx + dx, cz + dz));
    }
  }
  return keys;
}

/**
 * Partition items into spatial cells by world XZ.
 * @param {Array} items
 * @param {(item: any) => {x:number,y?:number,z:number}} getPosition
 * @param {{ cellSizeM?: number }} options
 * @returns {Map<string, any[]>}
 */
export function partitionIntoCells(items, getPosition, options = {}) {
  const cellSizeM = options.cellSizeM ?? 32;
  const map = new Map();
  for (const item of items || []) {
    const pos = getPosition(item) || { x: 0, z: 0 };
    const key = cellKey(pos.x ?? 0, pos.z ?? 0, cellSizeM);
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(item);
  }
  return map;
}

/**
 * Estimate decoded cell bytes for primitive lists (CPU-side proxy).
 */
export function estimateDecodedCellBytes(items = []) {
  // Align with resource planner rough per-primitive metadata cost.
  return Math.max(256, items.length * 256 + 128);
}

/**
 * Byte-budgeted LRU cache of cell payloads.
 * Evicts least-recently-used entries until totalBytes <= maxBytes.
 */
export class ByteBudgetedLru {
  /**
   * @param {{ maxBytes?: number }} options
   */
  constructor(options = {}) {
    this.maxBytes = Math.max(1, options.maxBytes ?? 64 * 1024 * 1024);
    /** @type {Map<string, { bytes: number, payload: any, touch: number }>} */
    this.entries = new Map();
    this.clock = 0;
    this.totalBytes = 0;
    this.evictions = 0;
  }

  has(key) {
    return this.entries.has(key);
  }

  get(key) {
    const e = this.entries.get(key);
    if (!e) return undefined;
    e.touch = ++this.clock;
    return e.payload;
  }

  peek(key) {
    return this.entries.get(key)?.payload;
  }

  /**
   * Insert or refresh a cell. Oversized single payloads still store once
   * (evicting everything else) so focus cell is never dropped for size alone
   * unless maxBytes is smaller than the payload — then reject.
   * @returns {{ ok: boolean, evicted: string[] }}
   */
  set(key, payload, bytes) {
    const size = Math.max(0, Math.floor(Number(bytes) || 0));
    if (size > this.maxBytes) {
      return { ok: false, evicted: [], reason: 'payload-exceeds-budget' };
    }
    const evicted = [];
    if (this.entries.has(key)) {
      const prev = this.entries.get(key);
      this.totalBytes -= prev.bytes;
      this.entries.delete(key);
    }
    while (this.totalBytes + size > this.maxBytes && this.entries.size) {
      const victim = this._lruKey();
      if (!victim) break;
      const e = this.entries.get(victim);
      this.totalBytes -= e.bytes;
      this.entries.delete(victim);
      this.evictions += 1;
      evicted.push(victim);
    }
    this.entries.set(key, { bytes: size, payload, touch: ++this.clock });
    this.totalBytes += size;
    return { ok: true, evicted };
  }

  delete(key) {
    const e = this.entries.get(key);
    if (!e) return false;
    this.totalBytes -= e.bytes;
    this.entries.delete(key);
    return true;
  }

  keys() {
    return [...this.entries.keys()];
  }

  _lruKey() {
    let best = null;
    let bestTouch = Infinity;
    for (const [k, e] of this.entries) {
      if (e.touch < bestTouch) {
        bestTouch = e.touch;
        best = k;
      }
    }
    return best;
  }
}

/**
 * High-level streamer: partitions scene items, maintains active ring around focus,
 * and holds decoded cells in a byte-budgeted LRU.
 */
export class SpatialCellStreamer {
  /**
   * @param {object} [options]
   * @param {object} [options.profile] execution profile (defaults to web-lowram)
   */
  constructor(options = {}) {
    const profile = options.profile ?? loadExecutionProfile();
    const stream = profile.streaming || {};
    this.cellSizeM = options.cellSizeM ?? stream.spatialCellSizeM ?? 32;
    this.neighborRing = options.neighborRing ?? stream.neighborRing ?? 1;
    this.timelineLookAheadS = options.timelineLookAheadS ?? stream.timelineLookAheadS ?? 5;
    this.maxDecodedCellBytes = options.maxDecodedCellBytes ?? stream.maxDecodedCellBytes ?? 16 * 1024 * 1024;
    this.maxRetries = options.maxRetries ?? stream.maxRetries ?? 2;
    this.retryBackoffMs = options.retryBackoffMs ?? stream.retryBackoffMs ?? [250, 1000];
    this.cache = new ByteBudgetedLru({
      maxBytes: options.cpuAssetCacheBytes ?? stream.cpuAssetCacheBytes ?? 64 * 1024 * 1024,
    });
    /** @type {Map<string, any[]>} */
    this.cells = new Map();
    this.focus = { cx: 0, cz: 0, x: 0, z: 0 };
    this.activeKeys = new Set();
    this.loadFailures = new Map(); // key -> attempt count
  }

  /**
   * Index items into cells. Replaces previous partition.
   */
  loadItems(items, getPosition = defaultPosition) {
    this.cells = partitionIntoCells(items, getPosition, { cellSizeM: this.cellSizeM });
    // Warm cache for already-active keys only; caller should setFocus after load.
    return {
      cellCount: this.cells.size,
      itemCount: (items || []).length,
      keys: [...this.cells.keys()].sort(),
    };
  }

  /**
   * Update camera/player focus in world meters. Loads ring into LRU, drops far cells from active set.
   * @returns {{ active: string[], loaded: string[], evicted: string[], dropped: string[] }}
   */
  setFocus(x, z) {
    const { cx, cz } = cellCoords(x, z, this.cellSizeM);
    this.focus = { cx, cz, x, z };
    const wanted = cellsInRing(cx, cz, this.neighborRing);
    const loaded = [];
    const evicted = [];
    for (const key of wanted) {
      if (!this.cache.has(key)) {
        const items = this.cells.get(key) || [];
        const bytes = Math.min(this.maxDecodedCellBytes, estimateDecodedCellBytes(items));
        // Oversized cell content is still admitted if under maxDecoded; cache may reject if over LRU budget.
        if (estimateDecodedCellBytes(items) > this.maxDecodedCellBytes) {
          // Clamp admission: store a truncated marker payload for budget compliance.
          const result = this.cache.set(key, { items: items.slice(0, 1), truncated: true, key }, this.maxDecodedCellBytes);
          if (result.ok) {
            loaded.push(key);
            evicted.push(...result.evicted);
          }
        } else {
          const result = this.cache.set(key, { items, truncated: false, key }, bytes);
          if (result.ok) {
            loaded.push(key);
            evicted.push(...result.evicted);
            this.loadFailures.delete(key);
          } else {
            const n = (this.loadFailures.get(key) || 0) + 1;
            this.loadFailures.set(key, n);
          }
        }
      } else {
        this.cache.get(key); // touch
      }
    }
    const prev = this.activeKeys;
    this.activeKeys = new Set(wanted);
    const dropped = [...prev].filter((k) => !this.activeKeys.has(k));
    // Soft-evict: leave LRU until budget forces it; active set only tracks ring.
    return {
      active: wanted,
      loaded,
      evicted: [...new Set(evicted)],
      dropped,
      focus: { ...this.focus },
    };
  }

  /**
   * Items currently in the active ring that are resident in the LRU.
   */
  getActiveItems() {
    const out = [];
    for (const key of this.activeKeys) {
      const payload = this.cache.peek(key);
      if (payload?.items) out.push(...payload.items);
    }
    return out;
  }

  /**
   * Whether a cell is considered stream-resident.
   */
  isResident(key) {
    return this.cache.has(key);
  }

  /**
   * Timeline look-ahead: cells that should stay warm for upcoming path points.
   * Pure filter of keys along a polyline of {x,z,t?} samples within look-ahead window.
   */
  keysForTimeline(samples = [], nowS = 0) {
    const horizon = nowS + this.timelineLookAheadS;
    const keys = new Set();
    for (const s of samples) {
      const t = s.t ?? s.time ?? 0;
      if (t < nowS || t > horizon) continue;
      keys.add(cellKey(s.x ?? 0, s.z ?? 0, this.cellSizeM));
    }
    return [...keys].sort();
  }

  stats() {
    return {
      cellSizeM: this.cellSizeM,
      neighborRing: this.neighborRing,
      partitionedCells: this.cells.size,
      activeCells: this.activeKeys.size,
      residentCells: this.cache.entries.size,
      cacheBytes: this.cache.totalBytes,
      maxCacheBytes: this.cache.maxBytes,
      evictions: this.cache.evictions,
      loadFailures: Object.fromEntries(this.loadFailures),
    };
  }
}

function defaultPosition(item) {
  if (Array.isArray(item.position)) {
    return { x: item.position[0], y: item.position[1], z: item.position[2] };
  }
  if (item.position && typeof item.position === 'object') {
    return { x: item.position.x ?? 0, y: item.position.y ?? 0, z: item.position.z ?? 0 };
  }
  if (item.transform?.position) {
    const p = item.transform.position;
    return { x: p[0] ?? p.x ?? 0, y: p[1] ?? p.y ?? 0, z: p[2] ?? p.z ?? 0 };
  }
  return { x: item.x ?? 0, y: item.y ?? 0, z: item.z ?? 0 };
}

/**
 * Filter a Scene IR to primitives (and labels) inside the active cell ring around focus.
 * Pure helper for renderer attach without requiring WebGL in tests.
 *
 * @param {object} sceneIr
 * @param {number} focusX
 * @param {number} focusZ
 * @param {object} [options] SpatialCellStreamer options
 * @returns {{ scene: object, streamer: SpatialCellStreamer, focus: object }}
 */
export function filterSceneIrForFocus(sceneIr, focusX, focusZ, options = {}) {
  const streamer = new SpatialCellStreamer(options);
  const primitives = sceneIr?.primitives || [];
  streamer.loadItems(primitives, (p) => {
    const pos = p.position || p.transform?.position || [0, 0, 0];
    return Array.isArray(pos)
      ? { x: pos[0] ?? 0, z: pos[2] ?? 0 }
      : { x: pos.x ?? 0, z: pos.z ?? 0 };
  });
  const focus = streamer.setFocus(focusX, focusZ);
  const activeKeys = new Set(focus.active);
  const kept = primitives.filter((p) => {
    const pos = p.position || p.transform?.position || [0, 0, 0];
    const x = Array.isArray(pos) ? pos[0] : pos.x ?? 0;
    const z = Array.isArray(pos) ? pos[2] : pos.z ?? 0;
    return activeKeys.has(cellKey(x, z, streamer.cellSizeM));
  });
  const entityIds = new Set(kept.map((p) => p.entityId).filter(Boolean));
  // Keep person/entity labels whose entity still has at least one prim, or labels with position in ring.
  const labels = (sceneIr.labels || []).filter((label) => {
    if (entityIds.has(label.id)) return true;
    const pos = label.position;
    if (!pos) return false;
    const x = Array.isArray(pos) ? pos[0] : pos.x ?? 0;
    const z = Array.isArray(pos) ? pos[2] : pos.z ?? 0;
    return activeKeys.has(cellKey(x, z, streamer.cellSizeM));
  });
  return {
    scene: {
      ...sceneIr,
      primitives: kept,
      labels,
      streaming: {
        ...streamer.stats(),
        focus: focus.focus,
        activeCells: focus.active,
      },
    },
    streamer,
    focus,
  };
}

/**
 * Build a streaming index summary from Scene IR primitives (for compile emit / API).
 */
export function planStreamingFromScene(sceneIr, profile = loadExecutionProfile()) {
  const stream = profile.streaming || {};
  const cellSizeM = stream.spatialCellSizeM ?? 32;
  const primitives = sceneIr?.primitives || [];
  const cells = partitionIntoCells(
    primitives,
    (p) => {
      const pos = p.position || p.transform?.position || [0, 0, 0];
      return Array.isArray(pos) ? { x: pos[0], z: pos[2] } : { x: pos.x ?? 0, z: pos.z ?? 0 };
    },
    { cellSizeM },
  );
  const summary = [...cells.entries()]
    .map(([key, items]) => ({
      key,
      count: items.length,
      estimatedDecodedBytes: estimateDecodedCellBytes(items),
    }))
    .sort((a, b) => a.key.localeCompare(b.key));
  return {
    cellSizeM,
    neighborRing: stream.neighborRing ?? 1,
    eviction: stream.eviction ?? 'byte-budgeted-lru',
    cpuAssetCacheBytes: stream.cpuAssetCacheBytes,
    cellCount: summary.length,
    cells: summary,
  };
}
