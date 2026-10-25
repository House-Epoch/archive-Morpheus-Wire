// Graceful shutdown for the Studio. On SIGTERM (a deploy swap) no new chat turn starts: the route answers 503 studio_draining.
// Turns already running get drainMs to finish. Any still running after that are aborted, so each keeps the partial answer it
// has (marked interrupted) and the caller can exit. `turns` is the chat's in-flight map: person:project -> AbortController.
export const DRAIN_MS = 25000;
const settleMs = 5000; // time the cut turns get to write their partial answers before the process exits

export function createDrain({ turns, drainMs = DRAIN_MS, pollMs = 250, log = () => undefined,
  sleep = ms => new Promise(resolve => setTimeout(resolve, ms)), now = () => Date.now() } = {}) {
  let draining = false;
  return {
    get draining() { return draining; },
    async drain() {
      draining = true;
      log({ event: 'drain_start', in_flight: turns.size });
      const until = now() + drainMs;
      while (turns.size && now() < until) await sleep(pollMs);
      const cut = turns.size;
      for (const stop of turns.values()) stop.abort();
      const settle = now() + settleMs;
      while (turns.size && now() < settle) await sleep(pollMs);
      log({ event: 'drain_end', cut, remaining: turns.size });
      return { cut, remaining: turns.size };
    },
  };
}
