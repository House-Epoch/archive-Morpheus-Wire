/**
 * The build notices a page sends on its first read of the chat's latest run (N52): a run whose notices were never sent (the page
 * was closed while its steps turned green) is announced when the chat opens again. Pure: the room passes the run's ticker and
 * its events, and sends what this returns. The server skips a notice it already stored, so a repeat is safe.
 */
import type { NoticeStep, Ticker } from './build-ticker';

/** A run is announced on a load only while its last event is this recent; an older finished project gets no fresh announcement. */
export const CATCH_UP_MS = 30 * 60 * 1000;

/**
 * The notice steps a page sends for a run on its first read, in order: 'started' when the run started, then each green step.
 * `stored` holds the notice keys ('run:step') the chat already has; a step in it is not sent again. Returns [] when the run has no
 * timestamped event within CATCH_UP_MS of `now`.
 */
export function catchUpSteps({ run, ticker, events, stored = [], now }: {
  run: string; ticker: Ticker; events: readonly unknown[]; stored?: readonly string[]; now: number;
}): Array<'started' | NoticeStep> {
  const times = events.map(e => Date.parse(String((e as { at?: unknown } | null)?.at ?? ''))).filter(t => !Number.isNaN(t));
  if (!times.length) return [];
  const last = times.reduce((a, b) => Math.max(a, b));
  if (now - last > CATCH_UP_MS) return [];
  // The ticker's labels are the notice steps in lower case (Learning is 'learning'), in the same order.
  const green = ticker.steps.filter(s => s.state === 'done').map(s => s.label.toLowerCase() as NoticeStep);
  const steps: Array<'started' | NoticeStep> = [...(ticker.started ? ['started' as const] : []), ...green];
  return steps.filter(step => !stored.includes(`${run}:${step}`));
}
