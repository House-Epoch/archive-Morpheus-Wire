import { useEffect, useRef, useState, useCallback } from 'react';

// ---------------------------------------------------------------------------
// Action-dependent polling strategy. Instead of a flat active/idle toggle,
// callers pass the current action kind and the hook resolves the interval
// from a strategy map. Falls back to the legacy active/idle behaviour when
// no strategy is provided.
// ---------------------------------------------------------------------------

/** Predefined action categories that drive polling cadence. */
export type PollingAction =
  | 'idle'
  | 'generating_assets'
  | 'generating_references'
  | 'generating_script'
  | 'generating_frames'
  | 'generating_video'
  | 'generating_export'
  | 'review'
  | 'user_action_burst'
  | 'hidden';

/** Map from action → interval in ms. */
export type PollingStrategy = Partial<Record<PollingAction, number>>;

/** Sensible defaults for workspace polling. */
export const DEFAULT_POLLING_STRATEGY: Required<PollingStrategy> = {
  idle: 15_000,
  generating_assets: 4_000,
  generating_references: 5_000,
  generating_script: 4_000,
  generating_frames: 3_000,
  generating_video: 6_000,
  generating_export: 6_000,
  review: 30_000,
  user_action_burst: 1_500,
  hidden: 60_000,
};

interface UseAdaptivePollingOptions {
  /** Interval when nothing is actively happening. */
  idleIntervalMs: number;
  /** Interval when generation is running (legacy shortcut). */
  activeIntervalMs: number;
  /** Legacy flag — true when any worker is in-flight. */
  isActive: boolean;
  /** Master enable/disable switch. */
  enabled: boolean;
  /**
   * Current action driving the polling cadence. When provided, the hook
   * resolves the interval from `strategy[action]` instead of the flat
   * active/idle toggle. Falls back to `idleIntervalMs` for unmapped
   * actions.
   */
  action?: PollingAction;
  /**
   * Custom strategy map. Merged on top of DEFAULT_POLLING_STRATEGY so
   * callers only need to override the actions they care about.
   */
  strategy?: PollingStrategy;
}

interface UseAdaptivePollingResult<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  lastFetchedAt: string | null;
  refresh: () => void;
}

function resolveInterval(opts: UseAdaptivePollingOptions): number {
  const {
    action,
    strategy,
    isActive,
    activeIntervalMs,
    idleIntervalMs,
  } = opts;

  if (typeof document !== 'undefined' && document.hidden) {
    const merged = { ...DEFAULT_POLLING_STRATEGY, ...strategy };
    return merged.hidden ?? 60_000;
  }

  if (action) {
    const merged = { ...DEFAULT_POLLING_STRATEGY, ...strategy };
    return merged[action] ?? idleIntervalMs;
  }

  return isActive ? activeIntervalMs : idleIntervalMs;
}

export function useAdaptivePolling<T>(
  fetcher: () => Promise<T>,
  opts: UseAdaptivePollingOptions,
): UseAdaptivePollingResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastFetchedAt, setLastFetchedAt] = useState<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isFetchingRef = useRef(false);
  // Cleared on unmount so an in-flight fetch can't setState on a dead
  // component (and retain its payload) after the caller navigates away.
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Keep opts AND the fetcher in refs so the recursive setTimeout always
  // reads the latest values without needing them as effect deps (avoids
  // the C3 teardown-per-tick problem). Callers pass inline fetchers whose
  // identity changes every render; if `refresh` depended on it, the
  // polling effect below would tear down and refetch on every render —
  // a back-to-back request loop instead of the configured cadence.
  const optsRef = useRef(opts);
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    optsRef.current = opts;
    fetcherRef.current = fetcher;
  }, [opts, fetcher]);

  const refresh = useCallback(async () => {
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;
    if (mountedRef.current) setLoading(true);
    try {
      const result = await fetcherRef.current();
      if (mountedRef.current) {
        setData(result);
        setLastFetchedAt(new Date().toISOString());
        setError(null);
      }
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (mountedRef.current) setLoading(false);
      isFetchingRef.current = false;
    }
  }, []);

  useEffect(() => {
    if (!opts.enabled) {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      return;
    }

    // Initial fetch
    refresh();

    let cancelled = false;
    const schedule = () => {
      if (cancelled) return;
      const ms = resolveInterval(optsRef.current);
      timerRef.current = setTimeout(() => {
        if (cancelled) return;
        if (typeof document !== 'undefined' && document.hidden) {
          schedule();
          return;
        }
        void refresh();
        schedule();
      }, ms);
    };
    schedule();

    return () => {
      cancelled = true;
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [opts.enabled, refresh]);

  return { data, loading, error, lastFetchedAt, refresh };
}
