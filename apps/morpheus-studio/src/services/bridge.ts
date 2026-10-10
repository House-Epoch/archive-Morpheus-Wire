import { assertCloudProjectSurface, isLocalProjectSurfaceError } from './projectSurface';
import { fetchWithTimeout, withSupportRef } from '../lib/fetchWithTimeout';
import { notifySessionLost } from '../lib/sessionLoss';
import type { Project } from '../types';
import { isCanonicalProjectName, isMetadataRevision, isServerTimestamp } from '../lib/projectMetadata';
import {
  configureBackendBaseForProject,
  markProjectRuntimeSelectStarted,
  refreshApiAccessToken,
} from './api';
import type {
  BridgeBackendState,
  BridgeCreateProjectRequest,
  BridgeProjectSummary,
  ProjectRenameCommand,
  ProjectRenameResult,
  ProjectCommandReadResult,
} from '../types/bridge';

const bridgeBaseUrl = (() => {
  const explicit = import.meta.env.VITE_BRIDGE_URL as string | undefined;
  if (explicit) {
    return explicit.replace(/\/+$/, '');
  }

  if (typeof window === 'undefined') {
    return 'http://127.0.0.1:8000';
  }

  const { origin, port } = window.location;
  // When running under the Vite dev server (5173/4173), keep bridge URLs
  // relative so they flow through the proxy in vite.config.ts → gateway
  // (web_gateway.py on :3000). The sidecar on :8000 only carries the
  // internal pipeline API and has no /bridge/* routes; pointing the
  // frontend there directly returns 404.
  if (port === '5173' || port === '4173') {
    return '';
  }
  return origin.replace(/\/+$/, '');
})();

// Supplies the Supabase access token on every bridge call so the gateway can
// resolve the current user. Set by App.tsx whenever the Supabase session
// changes so that subsequent listProjects/selectProject/createProject requests
// are authenticated and scoped to the owning user.
let bridgeAccessToken: string | null = null;
export function setBridgeAccessToken(token: string | null): void {
  bridgeAccessToken = token && token.trim() ? token : null;
}

// See selectProject() below for why calls are coalesced by project id.
const selectProjectInFlight = new Map<string, Promise<{ projectId: string; apiBaseUrl: string } | null>>();

function bridgeUrlBase(): string {
  if (bridgeBaseUrl && /^https?:\/\//i.test(bridgeBaseUrl)) {
    return bridgeBaseUrl;
  }
  if (typeof window !== 'undefined' && window.location?.origin) {
    return window.location.origin;
  }
  return 'http://localhost';
}

function shouldAttachBridgeAccessToken(pathname: string): boolean {
  return (
    pathname.startsWith('/bridge/') ||
    /^\/api\/projects\/[^/]+\/(?:file|thumbnail)\//.test(pathname) ||
    /^\/runtime\/[^/]+\/api\/projects\/[^/]+\/(?:file|thumbnail)\//.test(pathname)
  );
}

export class BridgeRequestError extends Error {
  readonly status: number;
  readonly detail: Record<string, unknown> | null;
  constructor(message: string, status: number, detail: Record<string, unknown> | null) {
    super(message);
    this.name = 'BridgeRequestError';
    this.status = status;
    this.detail = detail;
  }
}

function bridgeFailureMessage(payload: unknown, status: number): string {
  if (!payload || typeof payload !== 'object') return `HTTP ${status}`;
  const body = payload as Record<string, unknown>;
  const detail = body.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (detail && typeof detail === 'object') {
    const problem = detail as Record<string, unknown>;
    const economy = problem.economy;
    if (problem.error === 'insufficient_credits' && economy && typeof economy === 'object') {
      const balance = (economy as Record<string, unknown>).balance_credits;
      const required = (economy as Record<string, unknown>).required_credits;
      if (typeof balance === 'number' && typeof required === 'number') {
        return `This action needs ${required} credits; your balance is ${balance}. Add credits to continue.`;
      }
    }
    for (const value of [problem.message, problem.reason, problem.error]) {
      if (typeof value === 'string' && value.trim()) return value;
    }
  }
  for (const value of [body.message, body.error]) {
    if (typeof value === 'string' && value.trim()) return value;
  }
  return `HTTP ${status}`;
}

export function withBridgeAccessToken(url: string | null | undefined): string | null {
  if (!url) {
    return null;
  }
  if (!bridgeAccessToken) {
    return url;
  }
  try {
    const parsed = new URL(url, bridgeUrlBase());
    if (shouldAttachBridgeAccessToken(parsed.pathname) && !parsed.searchParams.has('access_token')) {
      parsed.searchParams.set('access_token', bridgeAccessToken);
      return parsed.toString();
    }
  } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
    return url;
  }
  return url;
}

export async function bridgeFetch<T>(path: string, options: RequestInit = {}, allowRetry = true): Promise<T> {
  const assertStillCloud = assertCloudProjectSurface(path);
  try {
    const result = await bridgeFetchUnchecked<T>(path, options, allowRetry);
    assertStillCloud();
    return result;
  } catch (error) {
    assertStillCloud();
    throw error;
  }
}

async function bridgeFetchUnchecked<T>(path: string, options: RequestInit = {}, allowRetry = true): Promise<T> {
  const authHeaders: Record<string, string> = bridgeAccessToken
    ? { Authorization: `Bearer ${bridgeAccessToken}` }
    : {};
  const callerHeaders = new Headers(options.headers || {});
  const shouldSetJsonContentType = !(options.body instanceof FormData) && !callerHeaders.has('Content-Type');
  const headers: Record<string, string> = {
    ...(shouldSetJsonContentType ? { 'Content-Type': 'application/json' } : {}),
    ...authHeaders,
  };
  callerHeaders.forEach((value, name) => {
    headers[name] = value;
  });
  const response = await fetchWithTimeout(`${bridgeBaseUrl}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    // 503 — gateway is signalling a transient Supabase/auth blip
    // (with Retry-After). Pause briefly and retry once with the same
    // token; a Cloudflare 502 against Supabase shouldn't take /bridge/*
    // down from the user's perspective.
    if (allowRetry && response.status === 503) {
      const retryAfter = response.headers.get('retry-after');
      const waitMs = Math.min(Math.max(Number(retryAfter) || 0, 0.5) * 1000, 3000);
      await new Promise((resolve) => setTimeout(resolve, waitMs));
      return bridgeFetch<T>(path, options, false);
    }
    // 401 — token is stale. Try refreshing once before surfacing the
    // error. Without this, a tab whose session just tipped past
    // expiry polls /bridge/projects forever returning 401 until the
    // user manually reloads (the 95% 401 rate observed on 2026‑04‑23).
    if (allowRetry && response.status === 401) {
      if (userLockedLocalMode || localWorkspaceModeActive) {
        throw new BridgeRequestError(withSupportRef('Local workspace request unauthorized', response), response.status, null);
      }
      const fresh = await refreshApiAccessToken();
      if (!fresh) notifySessionLost('refresh_failed');
      if (fresh) {
        bridgeAccessToken = fresh;
        // Strip any caller-provided Authorization from options.headers
        // before the retry. bridgeFetch spreads caller headers last,
        // so a caller that passed their own stale bearer via
        // options.headers would keep overriding the refreshed
        // bridgeAccessToken and the retry would 401 again.
        //
        // Convert the filtered Headers back to a plain object because
        // the retry ultimately flows through this same bridgeFetch,
        // which builds its request headers via `...(options.headers
        // || {})` — spreading a Headers instance into an object
        // literal yields {} (entries live in an internal slot, not as
        // own enumerable properties), which would silently drop ALL
        // caller headers, not just Authorization.
        const retryOptions: RequestInit = { ...options };
        if (options.headers) {
          const copy = new Headers(options.headers);
          copy.delete('Authorization');
          const plain: Record<string, string> = {};
          copy.forEach((value, name) => {
            plain[name] = value;
          });
          retryOptions.headers = plain;
        }
        return bridgeFetch<T>(path, retryOptions, false);
      }
    }
    let detail = `HTTP ${response.status}`;
    let problem: Record<string, unknown> | null = null;
    try {
      const payload = await response.json();
      if (payload?.detail && typeof payload.detail === 'object' && !Array.isArray(payload.detail)) {
        problem = payload.detail as Record<string, unknown>;
      }
      detail = bridgeFailureMessage(payload, response.status);
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      try {
        detail = (await response.text()) || detail;
      } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
        // Ignore secondary parsing failures.
      }
    }
    throw new BridgeRequestError(withSupportRef(detail, response), response.status, problem);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  // During a gateway restart the proxy can serve the SPA shell (HTML, 200)
  // for /bridge/* paths. Surfacing that as a JSON SyntaxError toast is
  // useless to the user — detect it and throw a readable, retryable error.
  const contentType = response.headers.get('content-type') || '';
  if (!contentType.includes('application/json')) {
    throw new Error('Bridge returned an unexpected response (the service may be restarting). Try again shortly.');
  }

  return response.json() as Promise<T>;
}

function toProject(summary: BridgeProjectSummary): Project {
  const lastOpenedAt = summary.lastOpenedAt ? new Date(summary.lastOpenedAt) : null;
  return {
    id: summary.id,
    ...(isMetadataRevision(summary.metadataRevision) ? { metadataRevision: summary.metadataRevision } : {}),
    name: summary.name,
    description: summary.description,
    status: (summary.status as Project['status']) || 'draft',
    createdAt: new Date(summary.createdAt),
    updatedAt: new Date(summary.updatedAt),
    lastOpenedAt,
    creativityLevel: summary.creativityLevel === 'creative' || summary.creativityLevel === 'strict'
      ? summary.creativityLevel
      : 'balanced',
    projectScope: summary.projectScope ?? 'film',
    projectScopes: summary.projectScopes?.length
      ? summary.projectScopes
      : [summary.projectScope ?? 'film'],
    beatBudget: summary.beatBudget ?? 'auto',
    generationMode: summary.generationMode,
    progress: summary.progress,
    pipelineJob: summary.pipelineJob
      ? {
          ...summary.pipelineJob,
          updatedAt: summary.pipelineJob.updatedAt
            ? new Date(summary.pipelineJob.updatedAt)
            : null,
        }
      : null,
    coverImageUrl: withBridgeAccessToken(summary.coverImageUrl) ?? null,
    coverSummary: summary.coverSummary ?? null,
    coverGenerationStatus: summary.coverGenerationStatus ?? null,
  };
}

export interface ProjectShareLink {
  id: string;
  projectId: string;
  status: 'active' | 'revoked' | 'expired';
  viewCount: number;
  lastViewedAt: string | null;
  expiresAt: string | null;
  revokedAt: string | null;
  createdAt: string;
}

// Returned only from create — the visible token/URL is never retrievable
// again (the backend stores just its hash).
export interface ProjectShareLinkCreated extends ProjectShareLink {
  token: string;
  url: string;
}

let localWorkspaceModeActive = false;
let userLockedLocalMode = false;

export function isLocalWorkspaceMode(): boolean {
  return localWorkspaceModeActive || userLockedLocalMode;
}

export function setLocalWorkspaceMode(active: boolean): void {
  localWorkspaceModeActive = active;
  userLockedLocalMode = active;
}

function getLocalFallbackProjects(): Project[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem('morpheus-local-projects');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed.map((p) => ({
          ...p,
          createdAt: new Date(p.createdAt || Date.now()),
          updatedAt: new Date(p.updatedAt || Date.now()),
          lastOpenedAt: p.lastOpenedAt ? new Date(p.lastOpenedAt) : null,
        }));
      }
    }
  } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;}
  return [];
}

export function saveLocalFallbackProject(project: Project): void {
  if (typeof window === 'undefined') return;
  try {
    const existing = getLocalFallbackProjects();
    const updated = [project, ...existing.filter((p) => p.id !== project.id)].slice(0, 50);
    window.localStorage.setItem('morpheus-local-projects', JSON.stringify(updated));
  } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;}
}

export const bridgeService = {
  isAvailable(): boolean {
    return typeof window !== 'undefined';
  },

  isLocalMode(): boolean {
    return localWorkspaceModeActive || userLockedLocalMode;
  },

  setLocalMode(active: boolean): void {
    localWorkspaceModeActive = active;
    userLockedLocalMode = active;
  },

  // Observer view links. Anyone with the URL can open the project read-only;
  // links are revocable from the same modal that creates them.
  async createShareLink(projectId: string): Promise<ProjectShareLinkCreated> {
    return bridgeFetch<ProjectShareLinkCreated>(
      `/bridge/projects/${encodeURIComponent(projectId)}/share-links`,
      { method: 'POST', body: JSON.stringify({}) },
    );
  },

  async listShareLinks(projectId: string): Promise<{ items: ProjectShareLink[] }> {
    return bridgeFetch<{ items: ProjectShareLink[] }>(
      `/bridge/projects/${encodeURIComponent(projectId)}/share-links`,
    );
  },

  async revokeShareLink(projectId: string, linkId: string): Promise<ProjectShareLink> {
    return bridgeFetch<ProjectShareLink>(
      `/bridge/projects/${encodeURIComponent(projectId)}/share-links/${encodeURIComponent(linkId)}`,
      { method: 'DELETE' },
    );
  },

  async listProjects(options: {
    limit?: number;
    offset?: number;
    sort?: 'created' | 'updated' | 'last_opened' | 'newest' | 'oldest' | 'alphabetical' | 'alphabetical_desc';
    q?: string;
    signal?: AbortSignal;
  } = {}): Promise<{
    items: Project[];
    total: number;
    limit: number;
    offset: number;
    nextOffset: number | null;
  }> {
    const limit = Math.max(1, Math.min(options.limit ?? 20, 100));
    const offset = Math.max(0, options.offset ?? 0);
    if (localWorkspaceModeActive && (typeof window === 'undefined' || !window.electronAPI?.listLocalProjects)) {
      throw new Error('The local project catalog connection is unavailable.');
    }
    if (localWorkspaceModeActive && typeof window !== 'undefined' && window.electronAPI?.listLocalProjects) {
      const localList = await window.electronAPI.listLocalProjects();
      if (!Array.isArray(localList)) throw new Error('The local project catalog returned invalid data.');
      const normalized = localList.map((project: any) => ({
        ...project,
        createdAt: new Date(project.createdAt || Date.now()),
        updatedAt: new Date(project.updatedAt || Date.now()),
        lastOpenedAt: project.lastOpenedAt ? new Date(project.lastOpenedAt) : null,
      }));
      const query = options.q?.trim().toLowerCase();
      const filtered = query ? normalized.filter((project) => project.name.toLowerCase().includes(query)) : normalized;
      return {
        items: filtered.slice(offset, offset + limit),
        total: filtered.length,
        limit,
        offset,
        nextOffset: offset + limit < filtered.length ? offset + limit : null,
      };
    }
    const params: Record<string, string> = {
      limit: String(limit),
      offset: String(offset),
      sort: options.sort ?? 'updated',
    };
    if (options.q && options.q.trim()) {
      params.q = options.q.trim();
    }
    const qs = new URLSearchParams(params).toString();
    try {
      const payload = await bridgeFetch<{
        items: BridgeProjectSummary[];
        total: number;
        limit: number;
        offset: number;
        nextOffset: number | null;
      }>(`/bridge/projects?${qs}`, { signal: options.signal });
      const items = Array.isArray(payload.items) ? payload.items.map(toProject) : [];
      if (!userLockedLocalMode) {
        localWorkspaceModeActive = false;
      }
      for (const item of items) {
        saveLocalFallbackProject(item);
      }
      return {
        items,
        total: typeof payload.total === 'number' ? payload.total : items.length,
        limit: typeof payload.limit === 'number' ? payload.limit : limit,
        offset: typeof payload.offset === 'number' ? payload.offset : offset,
        nextOffset:
          typeof payload.nextOffset === 'number'
          && Number.isInteger(payload.nextOffset)
          && payload.nextOffset >= 0
            ? payload.nextOffset
            : null,
      };
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      localWorkspaceModeActive = true;
      console.warn('[bridge] Remote /bridge/projects unavailable, reading local projects:', error);
      let localItems: Project[] = [];
      if (typeof window !== 'undefined' && window.electronAPI?.listLocalProjects) {
        try {
          const electronList = await window.electronAPI.listLocalProjects();
          if (Array.isArray(electronList) && electronList.length > 0) {
            localItems = electronList.map((p: any) => ({
              ...p,
              createdAt: new Date(p.createdAt || Date.now()),
              updatedAt: new Date(p.updatedAt || Date.now()),
              lastOpenedAt: p.lastOpenedAt ? new Date(p.lastOpenedAt) : null,
            }));
          }
        } catch (e) {
      if (isLocalProjectSurfaceError(e)) throw e;
          console.warn('[bridge] electronAPI.listLocalProjects error:', e);
        }
      }
      const stored = getLocalFallbackProjects();
      const mergedMap = new Map<string, Project>();
      for (const p of [...localItems, ...stored]) {
        if (!mergedMap.has(p.id)) mergedMap.set(p.id, p);
      }
      const merged = Array.from(mergedMap.values());
      if (options.q && options.q.trim()) {
        const query = options.q.trim().toLowerCase();
        const filtered = merged.filter((p) => p.name.toLowerCase().includes(query));
        return {
          items: filtered.slice(offset, offset + limit),
          total: filtered.length,
          limit,
          offset,
          nextOffset: null,
        };
      }
      return {
        items: merged.slice(offset, offset + limit),
        total: merged.length,
        limit,
        offset,
        nextOffset: null,
      };
    }
  },

  async getProject(projectId: string): Promise<Project | null> {
    const qs = new URLSearchParams({ id: projectId, limit: '1' }).toString();
    try {
      const payload = await bridgeFetch<{ items: BridgeProjectSummary[] }>(`/bridge/projects?${qs}`);
      const row = Array.isArray(payload.items) ? payload.items[0] : undefined;
      if (row) {
        const p = toProject(row);
        saveLocalFallbackProject(p);
        return p;
      }
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      // Fall through to local fallback
    }
    const local = getLocalFallbackProjects().find((p) => p.id === projectId);
    return local ?? null;
  },

  async createProject(payload: BridgeCreateProjectRequest): Promise<Project | null> {
    try {
      const project = await bridgeFetch<BridgeProjectSummary>('/bridge/projects', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (project) {
        const p = toProject(project);
        saveLocalFallbackProject(p);
        return p;
      }
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      console.warn('[bridge] Remote /bridge/projects POST unavailable, creating local project:', error);
    }
    const localProject: Project = {
      id: payload.creationRequestId || `local_${Date.now()}`,
      name: payload.name,
      description: payload.description || '',
      status: 'draft',
      createdAt: new Date(),
      updatedAt: new Date(),
      lastOpenedAt: new Date(),
      creativityLevel: payload.creativityLevel || 'balanced',
      projectScope: 'film',
      projectScopes: ['film'],
      beatBudget: 'auto',
      generationMode: 'assisted',
      progress: 0,
    };
    saveLocalFallbackProject(localProject);
    return localProject;
  },

  async updateProject(projectId: string, command: ProjectRenameCommand): Promise<ProjectRenameResult> {
    return bridgeFetch<ProjectRenameResult>(
      `/bridge/projects/${encodeURIComponent(projectId)}`,
      { method: 'PATCH', body: JSON.stringify(command) },
      false, // Explicit recovery retains the same command; no hidden mutation retry.
    );
  },

  async getProjectCommand(projectId: string, commandId: string): Promise<ProjectCommandReadResult> {
    return bridgeFetch<ProjectCommandReadResult>(
      `/bridge/projects/${encodeURIComponent(projectId)}/commands/${encodeURIComponent(commandId)}`,
    );
  },

  async getProjectMetadata(projectId: string): Promise<Project | null> {
    const qs = new URLSearchParams({ id: projectId, limit: '1' }).toString();
    const payload = await bridgeFetch<{ items: BridgeProjectSummary[] }>(`/bridge/projects?${qs}`);
    if (!Array.isArray(payload?.items)) throw new Error('The current project metadata could not be verified.');
    const rows = payload.items.filter(item => item?.id === projectId);
    if (rows.length === 0) return null;
    if (rows.length !== 1 || !isMetadataRevision(rows[0].metadataRevision)
        || !isCanonicalProjectName(rows[0].name) || !isServerTimestamp(rows[0].updatedAt)) {
      throw new Error('The current project metadata could not be verified.');
    }
    // Metadata review must never use getProject's cached/local fallback.
    return toProject(rows[0]);
  },

  async getProjectNotify(projectId: string): Promise<{
    enabled: boolean;
    projectOptIn: boolean | null;
    accountOptIn: boolean;
  }> {
    return bridgeFetch<{
      enabled: boolean;
      projectOptIn: boolean | null;
      accountOptIn: boolean;
    }>(`/bridge/projects/${encodeURIComponent(projectId)}/notify`);
  },

  async setProjectNotify(
    projectId: string,
    enabled: boolean,
  ): Promise<{ enabled: boolean; projectOptIn: boolean }> {
    return bridgeFetch<{ enabled: boolean; projectOptIn: boolean }>(
      `/bridge/projects/${encodeURIComponent(projectId)}/notify`,
      {
        method: 'PATCH',
        body: JSON.stringify({ enabled }),
      },
    );
  },

  async regenerateProjectCover(projectId: string): Promise<{
    accepted?: boolean;
    applied: boolean;
    projectId: string;
    path: string;
    imageUrl: string | null;
    coverImageUrl: string | null;
    coverSummary: string | null;
    generationStatus?: string | null;
    bytes?: number;
  }> {
    const result = await bridgeFetch<{
      accepted?: boolean;
      applied: boolean;
      projectId: string;
      path: string;
      imageUrl?: string | null;
      coverImageUrl?: string | null;
      coverSummary?: string | null;
      generationStatus?: string | null;
      bytes?: number;
    }>(`/bridge/projects/${encodeURIComponent(projectId)}/cover/regenerate`, { method: 'POST' });
    const coverImageUrl = withBridgeAccessToken(result.coverImageUrl || result.imageUrl) ?? null;
    return {
      ...result,
      imageUrl: coverImageUrl,
      coverImageUrl,
      coverSummary: result.coverSummary ?? null,
    };
  },

  async uploadProjectCover(projectId: string, file: File): Promise<{
    applied: boolean;
    projectId: string;
    path: string;
    imageUrl: string | null;
    coverImageUrl: string | null;
    coverSummary: string | null;
    generationStatus?: string | null;
    bytes?: number;
  }> {
    const form = new FormData();
    form.append('file', file);
    const result = await bridgeFetch<{
      applied: boolean;
      projectId: string;
      path: string;
      imageUrl?: string | null;
      coverImageUrl?: string | null;
      coverSummary?: string | null;
      generationStatus?: string | null;
      bytes?: number;
    }>(`/bridge/projects/${encodeURIComponent(projectId)}/cover`, {
      method: 'POST',
      body: form,
    });
    const coverImageUrl = withBridgeAccessToken(result.coverImageUrl || result.imageUrl) ?? null;
    return {
      ...result,
      imageUrl: coverImageUrl,
      coverImageUrl,
      coverSummary: result.coverSummary ?? null,
    };
  },

  async selectProject(projectId: string): Promise<{ projectId: string; apiBaseUrl: string } | null> {
    if (localWorkspaceModeActive) {
      return { projectId, apiBaseUrl: '' };
    }
    assertCloudProjectSurface();
    // Coalesce concurrent calls for the same project id. HomeScreen's click
    // handler and App.tsx's bridge-reconciliation effect can both fire
    // selectProject for the same project within one render cycle (the
    // reconciliation effect depends on state it itself sets via
    // selectProject/setCurrentView, so it can re-run while an earlier call
    // is still in flight) -- observed live as 3 concurrent POST /select
    // requests for a single project-open, each kicking off its own backend
    // spawn/hydrate attempt and compounding the slowness they're racing
    // against. Sharing the in-flight promise makes every caller in that
    // window await the same backend round trip instead of starting a new one.
    const existing = selectProjectInFlight.get(projectId);
    if (existing) {
      return existing;
    }
    const request = (async () => {
      markProjectRuntimeSelectStarted(projectId);
      try {
        const result = await bridgeFetch<{ projectId: string; apiBaseUrl: string }>(
          `/bridge/projects/${encodeURIComponent(projectId)}/select`,
          { method: 'POST' },
        );
        if (result) {
          configureBackendBaseForProject(result.projectId, result.apiBaseUrl);
          return { projectId: result.projectId, apiBaseUrl: result.apiBaseUrl };
        }
      } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
        console.warn('[bridge] Remote selectProject unavailable, operating in local project mode:', error);
      }
      return { projectId, apiBaseUrl: '' };
    })();
    selectProjectInFlight.set(projectId, request);
    try {
      return await request;
    } finally {
      selectProjectInFlight.delete(projectId);
    }
  },

  async getBackendState(): Promise<BridgeBackendState | null> {
    try {
      const state = await bridgeFetch<BridgeBackendState>('/bridge/backend-state');
      if (state?.running && state.apiBaseUrl && state.currentProjectId) {
        configureBackendBaseForProject(state.currentProjectId, state.apiBaseUrl);
      }
      return state;
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      return null;
    }
  },

  async returnToProjects(): Promise<BridgeBackendState | null> {
    try {
      const state = await bridgeFetch<BridgeBackendState>('/bridge/return-to-projects', { method: 'POST' });
      return state;
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      return null;
    }
  },

  // Cascading delete via the bridge. Clears user_projects, every
  // morpheuswire_* row keyed on the project id, both Storage buckets, and
  // the /data volume copy. Returns the server's full cleanup report so
  // callers can surface per-table counts if they want.
  async deleteProject(projectId: string): Promise<{ deleted: string } & Record<string, unknown>> {
    try {
      return (await bridgeFetch<{ deleted: string } & Record<string, unknown>>(
        `/bridge/projects/${encodeURIComponent(projectId)}`,
        { method: 'DELETE' },
      )) as { deleted: string } & Record<string, unknown>;
    } catch (e) {
      if (isLocalProjectSurfaceError(e)) throw e;
      console.warn('[bridge] Remote deleteProject failed, removing local fallback:', e);
      if (typeof window !== 'undefined') {
        try {
          const existing = getLocalFallbackProjects();
          const updated = existing.filter((p) => p.id !== projectId);
          window.localStorage.setItem('morpheus-local-projects', JSON.stringify(updated));
        } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;}
      }
      return { deleted: projectId };
    }
  },

  // Fallback cancel that talks to the web gateway directly (not the
  // per-project runtime sidecar) so Stop still works when the sidecar is
  // wedged or returning 5xx. Sets cancel_requested=true on every queued
  // or running pipeline_jobs row for the project; the queue worker picks
  // that up on its next poll tick.
  async cancelProjectJobsViaBridge(projectId: string): Promise<{ cancelled: string[]; count: number }> {
    return (await bridgeFetch<{ cancelled: string[]; count: number }>(
      `/bridge/projects/${encodeURIComponent(projectId)}/cancel-jobs`,
      { method: 'POST' },
    )) as { cancelled: string[]; count: number };
  },
};
