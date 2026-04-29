import { useEffect, useRef, useState, useCallback } from 'react';

interface UseAdaptivePollingOptions {
  idleIntervalMs: number;
  activeIntervalMs: number;
  isActive: boolean;
  enabled: boolean;
}

interface UseAdaptivePollingResult<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  lastFetchedAt: string | null;
  refresh: () => void;
}

export function useAdaptivePolling<T>(
  fetcher: () => Promise<T>,
  opts: UseAdaptivePollingOptions,
): UseAdaptivePollingResult<T> {
  const { idleIntervalMs, activeIntervalMs, isActive, enabled } = opts;
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastFetchedAt, setLastFetchedAt] = useState<string | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const isFetchingRef = useRef(false);

  const refresh = useCallback(async () => {
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;
    setLoading(true);
    try {
      const result = await fetcher();
      setData(result);
      setLastFetchedAt(new Date().toISOString());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
      isFetchingRef.current = false;
    }
  }, [fetcher]);

  useEffect(() => {
    if (!enabled) {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
      return;
    }

    // Initial fetch
    refresh();

    const tick = () => {
      if (document.hidden) return;
      refresh();
    };

    const intervalMs = isActive ? activeIntervalMs : idleIntervalMs;
    intervalRef.current = setInterval(tick, intervalMs);

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    };
  }, [enabled, isActive, activeIntervalMs, idleIntervalMs, refresh]);

  // Adjust interval when isActive changes without unmounting
  useEffect(() => {
    if (!enabled || !intervalRef.current) return;
    clearInterval(intervalRef.current);
    const intervalMs = isActive ? activeIntervalMs : idleIntervalMs;
    intervalRef.current = setInterval(() => {
      if (document.hidden) return;
      refresh();
    }, intervalMs);
  }, [isActive, activeIntervalMs, idleIntervalMs, enabled, refresh]);

  return { data, loading, error, lastFetchedAt, refresh };
}
