/** Client rule (Q10): 1 time point = 5 s of calculated time. */
export const SECONDS_PER_TIME_POINT = 5;

/** 4675 -> "1h 17m 55s", 95 -> "1m 35s", 35 -> "35s". */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return [h ? `${h}h` : '', h || m ? `${m}m` : '', `${sec}s`].filter(Boolean).join(' ');
}
