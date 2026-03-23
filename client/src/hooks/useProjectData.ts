/**
 * USE PROJECT DATA — Data fetching hook for project/sources/entities/points
 * Replaces scattered useState+useEffect patterns in Workspace.
 */

import { useState, useEffect, useCallback, useRef } from 'react';

interface ProjectData {
  project: any | null;
  sources: any[];
  entities: any[];
  points: any[];
  threads: any[];
  loading: boolean;
  error: string | null;
}

interface UseProjectDataOptions {
  projectId: string;
  apiUrl: string;
  token: string;
}

export function useProjectData({ projectId, apiUrl, token }: UseProjectDataOptions): ProjectData & {
  refreshEntities: () => Promise<void>;
  refreshPoints: () => Promise<void>;
  refreshThreads: () => Promise<void>;
} {
  const [project, setProject] = useState<any>(null);
  const [sources, setSources] = useState<any[]>([]);
  const [entities, setEntities] = useState<any[]>([]);
  const [points, setPoints] = useState<any[]>([]);
  const [threads, setThreads] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` };

  const fetchJson = useCallback(async (path: string) => {
    const res = await fetch(`${apiUrl}${path}`, { headers, signal: abortRef.current?.signal });
    if (!res.ok) throw new Error(`Failed: ${path}`);
    const json = await res.json();
    return json.data ?? json;
  }, [apiUrl, token]);

  const loadAll = useCallback(async () => {
    abortRef.current?.abort();
    abortRef.current = new AbortController();
    setLoading(true);
    setError(null);

    try {
      const proj = await fetchJson(`/projects/${projectId}`);
      setProject(proj);

      const srcs = await fetchJson(`/projects/${projectId}/sources`);
      setSources(Array.isArray(srcs) ? srcs : [srcs]);

      if (srcs.length > 0 || srcs.id) {
        const sourceId = Array.isArray(srcs) ? srcs[0]?.id : srcs.id;
        if (sourceId) {
          const [ents, pts, thrds] = await Promise.all([
            fetchJson(`/sources/${sourceId}/entities`).catch(() => []),
            fetchJson(`/sources/${sourceId}/points`).catch(() => []),
            fetchJson(`/sources/${sourceId}/threads`).catch(() => []),
          ]);
          setEntities(Array.isArray(ents) ? ents : []);
          setPoints(Array.isArray(pts) ? pts : []);
          setThreads(Array.isArray(thrds) ? thrds : []);
        }
      }
    } catch (err) {
      if (err instanceof Error && err.name !== 'AbortError') {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, [projectId, fetchJson]);

  useEffect(() => { loadAll(); return () => abortRef.current?.abort(); }, [loadAll]);

  const refreshEntities = useCallback(async () => {
    if (sources.length === 0) return;
    const ents = await fetchJson(`/sources/${sources[0].id}/entities`).catch(() => []);
    setEntities(Array.isArray(ents) ? ents : []);
  }, [sources, fetchJson]);

  const refreshPoints = useCallback(async () => {
    if (sources.length === 0) return;
    const pts = await fetchJson(`/sources/${sources[0].id}/points`).catch(() => []);
    setPoints(Array.isArray(pts) ? pts : []);
  }, [sources, fetchJson]);

  const refreshThreads = useCallback(async () => {
    if (sources.length === 0) return;
    const thrds = await fetchJson(`/sources/${sources[0].id}/threads`).catch(() => []);
    setThreads(Array.isArray(thrds) ? thrds : []);
  }, [sources, fetchJson]);

  return { project, sources, entities, points, threads, loading, error, refreshEntities, refreshPoints, refreshThreads };
}
