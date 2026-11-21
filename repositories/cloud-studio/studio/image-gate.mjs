// IMAGE GATE (Nik 2026-10-29): every provider image generation this process makes goes through one gate, first come first
// served: at most IMAGE_MAX_IN_FLIGHT (6) at once, and a new one starts no sooner than IMAGE_MIN_START_MS (10 s) after the
// previous start. A slot is held for the whole generation (submit through result), so a slow provider cannot pile up work.
// Text calls are not gated here; they have the per-build governor (governor.mjs). The Studio runs one instance, so one gate
// per process is the whole limit.
//   createImageGate(opts) -> { run(fn), stats() }   run(fn) resolves or rejects with fn's own outcome once fn has run
//   imageGate: the process gate every image path uses
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };

export const IMAGE_GATE_DEFAULTS = Object.freeze({
  maxInFlight: Math.max(1, num(process.env.IMAGE_MAX_IN_FLIGHT, 6)),
  minStartMs: Math.max(0, num(process.env.IMAGE_MIN_START_MS, 10000)),
});

export function createImageGate({ maxInFlight = IMAGE_GATE_DEFAULTS.maxInFlight, minStartMs = IMAGE_GATE_DEFAULTS.minStartMs,
  now = Date.now, sleep = ms => new Promise(resolve => { const t = setTimeout(resolve, ms); t.unref?.(); }) } = {}) {
  const queue = [];
  let inFlight = 0, lastStart = -Infinity, pumping = false, started = 0, peak = 0;

  // One pump at a time starts queued work: it waits out the start spacing, then starts the head of the queue.
  async function pump() {
    if (pumping) return;
    pumping = true;
    try {
      while (queue.length && inFlight < maxInFlight) {
        const wait = lastStart + minStartMs - now();
        if (wait > 0) { await sleep(wait); continue; }
        const { fn, resolve, reject } = queue.shift();
        inFlight++; started++; peak = Math.max(peak, inFlight); lastStart = now();
        // Started right here (the start the spacing counts); the slot is free before the caller hears the outcome.
        let work;
        try { work = Promise.resolve(fn()); } catch (error) { work = Promise.reject(error); }
        const done = () => { inFlight--; pump(); };
        work.then(value => { done(); resolve(value); }, error => { done(); reject(error); });
      }
    } finally { pumping = false; }
  }

  return {
    run: fn => new Promise((resolve, reject) => { queue.push({ fn, resolve, reject }); pump(); }),
    stats: () => ({ in_flight: inFlight, queued: queue.length, started, peak_in_flight: peak, max_in_flight: maxInFlight, min_start_ms: minStartMs }),
  };
}

export const imageGate = createImageGate();
