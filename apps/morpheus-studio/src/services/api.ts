// API Service Layer for Morpheus Backend Integration
// Exposes all I/O paths for backend wiring

import { assertCloudProjectSurface, isLocalProjectSurfaceError } from './projectSurface';
import { CHAT_FETCH_TIMEOUT_MS, correlationIdOf, fetchWithTimeout } from '../lib/fetchWithTimeout';
import { clearObservedEdits, observeEditWorkspace, publishObservedEdit, publishNativeStage,
  type EditAuthoritySnapshot, type EditObservation } from './checkpointEdits';

/** `RequestInit` plus an optional per-request deadline (defaults live in fetchWithTimeout). */
type ApiRequestInit = RequestInit & { timeoutMs?: number };
import { notifySessionLost } from '../lib/sessionLoss';
import type {
  Project,
  CreativeConcept,
  SkeletonPlan,
  Entity,
  StoryboardFrame,
  TimelineFrame,
  ComicPage,
  BeatFrameSet,
  DialogueBlock,
  WorkerStatus,
  AgentMessage,
  CreativityLevel,
  WorkspaceSnapshot,
  WorkspaceOutput,
  FrameContext,
  VisualReferenceSeed,
} from '../types';

// API Configuration
function isViteDevSurface(): boolean {
  if (typeof window === 'undefined') return false;
  // Development ports are intentionally configurable (the REP-Box stack
  // currently runs Studio on :5273).  Vite already exposes the authoritative
  // mode flag, so do not let a non-default port bypass the same-origin HTTP/
  // WebSocket proxy and leak a host-side 127.0.0.1 into a Docker browser.
  return import.meta.env.DEV
    || window.location.port === '5173'
    || window.location.port === '4173';
}

function resolveDefaultApiBaseUrl() {
  // The Vite server owns the browser-facing origin in local development.
  // Keep browser requests same-origin so Docker/REP-Box and LAN clients do
  // not interpret a host-side 127.0.0.1 as their own loopback interface.
  if (isViteDevSurface()) {
    return '';
  }

  const explicit = import.meta.env.VITE_API_URL as string | undefined;
  if (explicit) {
    return explicit.replace(/\/+$/, '');
  }

  if (typeof window === 'undefined') {
    return 'http://localhost:8000';
  }

  const { origin, port } = window.location;
  // Under the Vite dev server (5173/4173), use relative URLs so requests
  // flow through the vite.config.ts proxy → gateway (web_gateway.py on
  // :3000). The sidecar on :8000 carries only the internal pipeline API.
  if (port === '5173' || port === '4173') {
    return '';
  }

  return origin.replace(/\/+$/, '');
}

function resolveDefaultWsBaseUrl(apiUrl: string) {
  if (isViteDevSurface()) {
    return '/ws';
  }
  const explicit = import.meta.env.VITE_WS_URL as string | undefined;
  if (explicit) {
    return explicit.replace(/\/+$/, '');
  }
  return `${apiUrl.replace(/^http/i, 'ws')}/ws`;
}

let apiBaseUrl = resolveDefaultApiBaseUrl();
let wsBaseUrl = resolveDefaultWsBaseUrl(apiBaseUrl);

// Resolve a string usable as the second argument to `new URL(input, base)`.
// `apiBaseUrl` may be an absolute origin (production), a relative path
// like `/runtime/<id>` (since the gateway started returning same-origin
// paths so the studio works behind any host — local dev, REP-Box,
// app.morpheuswire.io), or empty (no project bound). The URL constructor
// requires an absolute base, so fall back to the page origin when the
// stored base is relative or empty.
function urlBase(): string {
  if (apiBaseUrl && /^https?:\/\//i.test(apiBaseUrl)) {
    return apiBaseUrl;
  }
  if (typeof window !== 'undefined' && window.location?.origin) {
    return window.location.origin;
  }
  return 'http://localhost';
}
let apiAccessToken: string | null = null;
// Observer share token (set when the studio was opened via a /?share=<token>
// view-only link). Rides on runtime requests as an X-Share-Token header (or a
// share_token query param for media/WS URLs) instead of a bearer; the gateway
// grants strictly read-only access to the shared project.
let apiShareToken: string | null = null;
const bridgeBaseUrl = (() => {
  if (isViteDevSurface()) {
    return '';
  }
  const explicit = import.meta.env.VITE_BRIDGE_URL as string | undefined;
  if (explicit) {
    return explicit.replace(/\/+$/, '');
  }
  if (typeof window === 'undefined') {
    return 'http://127.0.0.1:8000';
  }
  const { origin, port } = window.location;
  if (port === '5173' || port === '4173') {
    return '';
  }
  return origin.replace(/\/+$/, '');
})();
const preloadedImageUrls = new Set<string>();
const preloadedVideoUrls = new Set<string>();
const mediaUrlCache = new Map<string, { url: string; expiresAt: number }>();
// Dedupe concurrent signed-URL requests for the same asset. A list of 20
// projects all rendering at once should fire one signing fetch per asset, not 20.
const mediaUrlInFlight = new Map<string, Promise<string | undefined>>();
const MEDIA_URL_CACHE_TTL_MS = 55 * 60 * 1000;

function projectIdFromEndpoint(endpoint: string): string | null {
  const match = endpoint.match(/^\/api\/projects\/([^/]+)/);
  return match?.[1] ? decodeURIComponent(match[1]) : null;
}

function projectIdFromRuntimeBase(baseUrl: string): string | null {
  // The gateway binds every runtime's API under /runtime/:projectId, so when
  // apiBaseUrl is e.g. https://app.morpheuswire.io/runtime/test_123, we can
  // pull "test_123" back out to cross-check against the endpoint's project.
  try {
    const parsed = new URL(baseUrl, typeof window === 'undefined' ? 'http://localhost' : window.location.origin);
    const match = parsed.pathname.match(/^\/runtime\/([^/]+)/);
    return match?.[1] ? decodeURIComponent(match[1]) : null;
  } catch {
    return null;
  }
}

function runtimeApiBaseForProject(projectId: string): string {
  const runtimePath = `/runtime/${encodeURIComponent(projectId)}`;
  if (apiBaseUrl && /^https?:\/\//i.test(apiBaseUrl)) {
    try {
      return `${new URL(apiBaseUrl, urlBase()).origin}${runtimePath}`;
    } catch {
      // Fall through to the bridge/same-origin base below.
    }
  }
  if (bridgeBaseUrl) {
    return `${bridgeBaseUrl}${runtimePath}`;
  }
  return runtimePath;
}

function runtimeWsBaseForProject(projectId: string): string {
  const runtimePath = `/runtime/${encodeURIComponent(projectId)}/ws`;
  if (wsBaseUrl && /^wss?:\/\//i.test(wsBaseUrl)) {
    try {
      const parsed = new URL(wsBaseUrl);
      return `${parsed.protocol}//${parsed.host}${runtimePath}`;
    } catch {
      // Fall through to the HTTP/bridge base below.
    }
  }
  if (apiBaseUrl && /^https?:\/\//i.test(apiBaseUrl)) {
    try {
      const origin = new URL(apiBaseUrl, urlBase()).origin.replace(/^http/i, 'ws');
      return `${origin}${runtimePath}`;
    } catch {
      // Fall through to the bridge/same-origin base below.
    }
  }
  if (bridgeBaseUrl) {
    return `${bridgeBaseUrl.replace(/^http/i, 'ws')}${runtimePath}`;
  }
  return runtimePath;
}

export function isGatewayEndpoint(endpoint: string): boolean {
  // Gateway routes live on the origin, never under /runtime/:projectId.
  // After select, apiBaseUrl becomes /runtime/<id>, and joining a /bridge/
  // path onto it 404s (live 2026-08-12: first workspace GET succeeded,
  // the post-select refresh hit /runtime/.../bridge/.../workspace).
  return endpoint.startsWith('/bridge/') || endpoint.startsWith('/api/feedback/');
}

function requestBaseForEndpoint(endpoint: string): string {
  if (isGatewayEndpoint(endpoint)) {
    return bridgeBaseUrl;
  }
  const endpointProjectId = projectIdFromEndpoint(endpoint);
  const baseProjectId = projectIdFromRuntimeBase(apiBaseUrl);
  if (endpointProjectId && baseProjectId && baseProjectId !== endpointProjectId) {
    return runtimeApiBaseForProject(endpointProjectId);
  }
  return apiBaseUrl;
}

export function resolveApiRequestUrl(endpoint: string): string {
  return `${requestBaseForEndpoint(endpoint)}${endpoint}`;
}

function webSocketBaseForProject(projectId: string): string {
  const baseProjectId = projectIdFromRuntimeBase(wsBaseUrl);
  if (baseProjectId && baseProjectId !== projectId) {
    return runtimeWsBaseForProject(projectId);
  }
  return wsBaseUrl;
}

// Deliverables opened directly by media elements or the export wizard need
// query authentication. Output-tab downloads use fetchApiBlob headers instead.
//
// This list is the whole reason a download works or 401s, and it had only ever
// grown to the two storyboard routes while `web/routes/frame_review.py` added
// three more. Live 2026-08-08 the Output tab showed a red `HTTP 401` on the
// comic pages ZIP of a finished 23-page issue; `video/clips.zip` and
// `bible/entities.zip` were broken the same way and had never been reported.
// `archiveEndpointsCoverRoutes` in the sibling test reads the route file and
// fails when a new archive route lands without an entry here.
export const PROJECT_ARCHIVE_ENDPOINTS = [
  'script.md',
  'storyboard/images.zip',
  'storyboard/storyboard.pdf',
  'comic/pages.zip',
  'video/clips.zip',
  'video/export.mp4',
  'bible/entities.zip',
] as const;

const PROJECT_ARCHIVE_PATH = new RegExp(
  `^(?:/runtime/[^/]+)?/api/projects/[^/]+/(?:${PROJECT_ARCHIVE_ENDPOINTS.map(
    (endpoint) => endpoint.replace(/\./g, '\\.'),
  ).join('|')})$`,
);

export function shouldAttachAccessToken(parsed: URL): boolean {
  const path = parsed.pathname;
  return (
    path.startsWith('/bridge/projects/') ||
    /^\/runtime\/[^/]+\/api\/projects\/[^/]+\/(?:file|thumbnail)\//.test(path) ||
    /^\/api\/projects\/[^/]+\/(?:file|thumbnail)\//.test(path) ||
    PROJECT_ARCHIVE_PATH.test(path)
  );
}

function withAccessTokenQuery(url: string): string {
  if (!apiAccessToken && !apiShareToken) {
    return url;
  }
  try {
    const parsed = new URL(url, urlBase());
    if (!isTrustedApiOrigin(parsed) || !shouldAttachAccessToken(parsed)) {
      return parsed.toString();
    }
    if (apiAccessToken && !parsed.searchParams.has('access_token')) {
      parsed.searchParams.set('access_token', apiAccessToken);
    } else if (apiShareToken && !parsed.searchParams.has('share_token')) {
      parsed.searchParams.set('share_token', apiShareToken);
    }
    return parsed.toString();
  } catch {
    return url;
  }
}

function isTrustedApiOrigin(parsed: URL): boolean {
  return [urlBase(), bridgeBaseUrl, typeof window === 'undefined' ? '' : window.location.origin]
    .filter(Boolean)
    .some((base) => new URL(base, urlBase()).origin === parsed.origin);
}

// Dedupe concurrent rebind attempts per project, and back off briefly after a
// failure so a down backend doesn't get hammered by every failing fetchApi.
const rebindInFlight = new Map<string, Promise<boolean>>();
const rebindCooldownUntil = new Map<string, number>();
const REBIND_FAILURE_COOLDOWN_MS = 5000;
const selectRecentlyStartedUntil = new Map<string, number>();
const SELECT_REBIND_SUPPRESSION_MS = 30_000;
let desiredProjectRuntimeId: string | null = null;

export function markProjectRuntimeSelectStarted(projectId: string): void {
  assertCloudProjectSurface();
  if (!projectId) return;
  desiredProjectRuntimeId = projectId;
  selectRecentlyStartedUntil.set(projectId, Date.now() + SELECT_REBIND_SUPPRESSION_MS);
  // The UI selects the project before the bridge's cold runtime response
  // returns. Bind optimistically so media normalization and websocket setup
  // cannot keep using the previous project's /runtime prefix in that gap.
  configureBackendBase(runtimeApiBaseForProject(projectId));
}

async function rebindProjectRuntime(projectId: string): Promise<boolean> {
  const assertStillCloud = assertCloudProjectSurface();
  if (!projectId || (!apiAccessToken && !apiShareToken)) {
    return false;
  }

  const now = Date.now();
  const selectSuppressedUntil = selectRecentlyStartedUntil.get(projectId) ?? 0;
  if (selectSuppressedUntil > now) {
    return false;
  }
  if (selectSuppressedUntil) {
    selectRecentlyStartedUntil.delete(projectId);
  }
  const cooldownUntil = rebindCooldownUntil.get(projectId) ?? 0;
  if (cooldownUntil > now) {
    return false;
  }

  const existing = rebindInFlight.get(projectId);
  if (existing) {
    return existing;
  }

  const attempt = (async (): Promise<boolean> => {
    try {
      // Observer sessions rebind through the public share select endpoint —
      // the share token is the credential; there is no bearer to send.
      const response = apiShareToken
        ? await fetchWithTimeout(`${bridgeBaseUrl}/share/projects/${encodeURIComponent(apiShareToken)}/select`, {
            method: 'POST',
          })
        : await fetchWithTimeout(`${bridgeBaseUrl}/bridge/projects/${encodeURIComponent(projectId)}/select`, {
            method: 'POST',
            headers: {
              Authorization: `Bearer ${apiAccessToken}`,
            },
          });
      if (!response.ok) {
        rebindCooldownUntil.set(projectId, Date.now() + REBIND_FAILURE_COOLDOWN_MS);
        return false;
      }
      const payload = (await response.json()) as { apiBaseUrl?: string };
      assertStillCloud();
      if (!payload.apiBaseUrl) {
        rebindCooldownUntil.set(projectId, Date.now() + REBIND_FAILURE_COOLDOWN_MS);
        return false;
      }
      if (!configureBackendBaseForProject(projectId, payload.apiBaseUrl)) {
        return false;
      }
      rebindCooldownUntil.delete(projectId);
      return true;
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      rebindCooldownUntil.set(projectId, Date.now() + REBIND_FAILURE_COOLDOWN_MS);
      return false;
    } finally {
      rebindInFlight.delete(projectId);
    }
  })();

  rebindInFlight.set(projectId, attempt);
  return attempt;
}

function schedulePreload(task: () => void): void {
  if (typeof window === 'undefined') {
    return;
  }

  const idleScheduler = (
    window as Window & {
      requestIdleCallback?: (callback: IdleRequestCallback) => number;
    }
  ).requestIdleCallback;

  if (typeof idleScheduler === 'function') {
    idleScheduler(() => task());
    return;
  }

  window.setTimeout(task, 0);
}

export function setApiBaseUrl(url: string): void {
  if (!url) return;
  apiBaseUrl = url.replace(/\/+$/, '');
}

export function setWsBaseUrl(url: string): void {
  if (!url) return;
  wsBaseUrl = url.replace(/\/+$/, '');
}

export function configureBackendBase(apiUrl: string): void {
  setApiBaseUrl(apiUrl);
  const derivedWs = apiUrl.replace(/^http/i, 'ws');
  setWsBaseUrl(`${derivedWs}/ws`);
}

export function configureBackendBaseForProject(projectId: string, apiUrl: string): boolean {
  assertCloudProjectSurface();
  if (!projectId || !apiUrl) return false;
  if (desiredProjectRuntimeId && desiredProjectRuntimeId !== projectId) {
    return false;
  }
  desiredProjectRuntimeId = projectId;
  configureBackendBase(apiUrl);
  return true;
}

export function setApiAccessToken(token: string | null): void {
  if (apiAccessToken !== (token && token.trim() ? token.trim() : null)) clearObservedEdits();
  apiAccessToken = token && token.trim() ? token.trim() : null;
}

export function getApiAccessToken(): string | null {
  return apiAccessToken;
}

export function setApiShareToken(token: string | null): void {
  clearObservedEdits();
  apiShareToken = token && token.trim() ? token.trim() : null;
}

export interface SharedProjectPayload {
  projectId: string;
  apiBaseUrl: string;
  project: {
    id: string;
    name: string | null;
    description: string | null;
    status: string | null;
    progress: number | null;
    createdAt: string | null;
    updatedAt: string | null;
    creativityLevel: string | null;
    projectScope: string | null;
    beatBudget: string | number | null;
    generationMode: string | null;
    coverSummary: string | null;
  };
}

// Open a project through a public observer share link. Mirrors
// bridgeService.selectProject but authenticates with the share token alone —
// no Supabase session required. Configures the runtime base on success so
// subsequent API/WS calls target the shared project's runtime.
export async function openSharedProject(token: string): Promise<SharedProjectPayload> {
  const assertStillCloud = assertCloudProjectSurface();
  const response = await fetchWithTimeout(`${bridgeBaseUrl}/share/projects/${encodeURIComponent(token)}/select`, {
    method: 'POST',
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = await response.json();
      detail = payload?.detail || payload?.message || detail;
    } catch {
      // Keep the status fallback.
    }
    assertStillCloud();
    throw new Error(detail);
  }
  const payload = (await response.json()) as SharedProjectPayload;
  assertStillCloud();
  markProjectRuntimeSelectStarted(payload.projectId);
  configureBackendBaseForProject(payload.projectId, payload.apiBaseUrl);
  return payload;
}

// Token-refresh bridge. App.tsx installs a handler that calls
// `supabaseClient.auth.refreshSession()` and returns the next access
// token (or null if refresh failed / the user is signed out). fetchApi
// and bridgeFetch use it to recover from a one-shot 401 —
// previously every 401 surfaced as a user-visible error and triggered
// the tab to poll forever on a stale token, producing the 95% 401 rate
// observed on /bridge/* during the 2026‑04‑23 incident.
type AuthRefreshHandler = () => Promise<string | null>;
let authRefreshHandler: AuthRefreshHandler | null = null;
// Dedupe concurrent refresh requests so 10 in-flight 401s trigger one
// Supabase refresh round-trip instead of ten.
let authRefreshInFlight: Promise<string | null> | null = null;

export function setAuthRefreshHandler(handler: AuthRefreshHandler | null): void {
  authRefreshHandler = handler;
}

// Strip any caller-provided Authorization header from a RequestInit so
// the refreshed access token can be applied on a 401 retry. Case-
// insensitive because RequestInit.headers can be a Headers, an array,
// or a plain object with arbitrary casing.
function stripAuthHeader(options: ApiRequestInit): ApiRequestInit {
  if (!options.headers) return options;
  const copy = new Headers(options.headers);
  // Headers has its own case-insensitive delete, but a caller could
  // have also used 'authorization' (lowercase) — Headers normalises.
  copy.delete('Authorization');
  return { ...options, headers: copy };
}

export async function refreshApiAccessToken(): Promise<string | null> {
  if (!authRefreshHandler) {
    return null;
  }
  if (authRefreshInFlight) {
    return authRefreshInFlight;
  }
  const attempt = (async () => {
    try {
      return await authRefreshHandler!();
    } catch {
      return null;
    }
  })();
  authRefreshInFlight = attempt;
  try {
    return await attempt;
  } finally {
    authRefreshInFlight = null;
  }
}

type ResolvableMediaKind = 'covers' | 'cast' | 'locations' | 'props' | 'frames' | 'clips' | 'exports';

const MEDIA_KIND_PREFIXES: Array<[string, ResolvableMediaKind]> = [
  ['cast/', 'cast'],
  ['locations/', 'locations'],
  ['props/', 'props'],
  ['frames/composed/', 'frames'],
  ['video/clips/', 'clips'],
  ['video/export/', 'exports'],
];

function isMirrorableMediaFilename(filename: string): boolean {
  return /\.(png|jpe?g|webp|gif|mp4|webm|mov)$/i.test(filename);
}

function assetKindForRelativePath(relPath: string): ResolvableMediaKind | null {
  const normalized = relPath.replace(/\\/g, '/').replace(/^\/+/, '');
  for (const [prefix, kind] of MEDIA_KIND_PREFIXES) {
    if (normalized.startsWith(prefix)) return kind;
  }
  return null;
}

function parseProjectMediaSource(url: string): { projectId: string; kind: ResolvableMediaKind; filename: string; cacheKey: string } | null {
  try {
    const parsed = new URL(url, urlBase());
    const normalizedPath = parsed.pathname.replace(/\/+$/, '');
    const runtimeMatch = normalizedPath.match(/^\/runtime\/([^/]+)\/api\/projects\/([^/]+)\/(?:file|thumbnail)\/(.+)$/);
    const directMatch = normalizedPath.match(/^\/api\/projects\/([^/]+)\/(?:file|thumbnail)\/(.+)$/);

    const match = runtimeMatch || directMatch;
    if (!match) {
      return null;
    }

    const projectId = decodeURIComponent((runtimeMatch ? match[2] : match[1]) || '');
    const relPath = decodeURIComponent((runtimeMatch ? match[3] : match[2]) || '').replace(/^\/+/, '');
    const kind = assetKindForRelativePath(relPath);
    if (!projectId || !kind) {
      return null;
    }
    const filename = relPath.split('/').pop() || '';
    if (!isMirrorableMediaFilename(filename)) {
      return null;
    }
    return {
      projectId,
      kind,
      filename,
      cacheKey: parsed.toString(),
    };
  } catch {
    return null;
  }
}

export interface MediaTransformOptions {
  width?: number;
  height?: number;
  resize?: 'cover' | 'contain' | 'fill';
  quality?: number;
  format?: 'jpeg' | 'png' | 'webp';
}

function transformCacheSuffix(transform?: MediaTransformOptions): string {
  if (!transform) {
    return '';
  }
  const parts: string[] = [];
  if (transform.width) parts.push(`w${Math.round(transform.width)}`);
  if (transform.height) parts.push(`h${Math.round(transform.height)}`);
  if (transform.resize) parts.push(`r${transform.resize}`);
  if (transform.quality) parts.push(`q${Math.round(transform.quality)}`);
  if (transform.format) parts.push(`f${transform.format}`);
  return parts.length ? `::${parts.join('-')}` : '';
}

interface MediaBatchEntry {
  cacheKey: string;
  fallback: string;
  parsed: { projectId: string; kind: ResolvableMediaKind; filename: string; cacheKey: string };
  transform?: MediaTransformOptions;
  resolve: (url: string | undefined) => void;
}

const mediaBatchQueues = new Map<string, MediaBatchEntry[]>();
const mediaBatchTimers = new Map<string, number>();
const MEDIA_BATCH_DELAY_MS = 16;
const MEDIA_BATCH_MAX_ITEMS = 80;

function mediaTransformPayload(transform?: MediaTransformOptions): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  if (transform?.width) payload.width = Math.round(transform.width);
  if (transform?.height) payload.height = Math.round(transform.height);
  if (transform?.resize) payload.resize = transform.resize;
  if (transform?.quality) payload.quality = Math.round(transform.quality);
  if (transform?.format) payload.format = transform.format;
  return payload;
}

function enqueueMediaSignedUrl(entry: MediaBatchEntry): void {
  const projectId = entry.parsed.projectId;
  const queue = mediaBatchQueues.get(projectId) ?? [];
  queue.push(entry);
  mediaBatchQueues.set(projectId, queue);

  const existingTimer = mediaBatchTimers.get(projectId);
  if (existingTimer === undefined) {
    const timer = window.setTimeout(() => {
      mediaBatchTimers.delete(projectId);
      void flushMediaSignedUrlBatch(projectId);
    }, MEDIA_BATCH_DELAY_MS);
    mediaBatchTimers.set(projectId, timer);
  }

  if (queue.length >= MEDIA_BATCH_MAX_ITEMS) {
    const timer = mediaBatchTimers.get(projectId);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      mediaBatchTimers.delete(projectId);
    }
    void flushMediaSignedUrlBatch(projectId);
  }
}

async function flushMediaSignedUrlBatch(projectId: string): Promise<void> {
  const entries = mediaBatchQueues.get(projectId)?.splice(0, MEDIA_BATCH_MAX_ITEMS) ?? [];
  if (!entries.length) {
    mediaBatchQueues.delete(projectId);
    return;
  }
  if ((mediaBatchQueues.get(projectId)?.length ?? 0) === 0) {
    mediaBatchQueues.delete(projectId);
  } else if (!mediaBatchTimers.has(projectId)) {
    const timer = window.setTimeout(() => {
      mediaBatchTimers.delete(projectId);
      void flushMediaSignedUrlBatch(projectId);
    }, MEDIA_BATCH_DELAY_MS);
    mediaBatchTimers.set(projectId, timer);
  }

  try {
    const assertStillCloud = assertCloudProjectSurface();
    const signedUrlHeaders: Record<string, string> = { 'Content-Type': 'application/json' };
    if (apiAccessToken) {
      signedUrlHeaders.Authorization = `Bearer ${apiAccessToken}`;
    } else if (apiShareToken) {
      signedUrlHeaders['X-Share-Token'] = apiShareToken;
    }
    const response = await fetchWithTimeout(`${bridgeBaseUrl}/bridge/projects/${encodeURIComponent(projectId)}/media/signed-urls`, {
      method: 'POST',
      headers: signedUrlHeaders,
      body: JSON.stringify({
        items: entries.map((entry) => ({
          kind: entry.parsed.kind,
          filename: entry.parsed.filename,
          ...mediaTransformPayload(entry.transform),
        })),
      }),
    });
    if (!response.ok) {
      entries.forEach((entry) => entry.resolve(normalizeAssetUrl(entry.fallback)));
      return;
    }
    const payload = (await response.json()) as {
      items?: Array<{ index?: number; signedUrl?: string | null; url?: string | null; ttlSeconds?: number; ok?: boolean }>;
    };
    assertStillCloud();
    const byIndex = new Map<number, NonNullable<typeof payload.items>[number]>();
    for (const item of payload.items ?? []) {
      if (typeof item.index === 'number') byIndex.set(item.index, item);
    }
    entries.forEach((entry, index) => {
      const item = byIndex.get(index);
      const signedUrl =
        typeof item?.signedUrl === 'string' && item.signedUrl
          ? item.signedUrl
          : typeof item?.url === 'string' && item.url
            ? item.url
            : undefined;
      if (!signedUrl) {
        entry.resolve(normalizeAssetUrl(entry.fallback));
        return;
      }
      const ttlSeconds =
        typeof item?.ttlSeconds === 'number' && item.ttlSeconds > 60
          ? item.ttlSeconds
          : Math.floor(MEDIA_URL_CACHE_TTL_MS / 1000);
      mediaUrlCache.set(entry.cacheKey, {
        url: signedUrl,
        expiresAt: Date.now() + ttlSeconds * 1000,
      });
      entry.resolve(signedUrl);
    });
  } catch {
    entries.forEach((entry) => entry.resolve(normalizeAssetUrl(entry.fallback)));
  } finally {
    entries.forEach((entry) => mediaUrlInFlight.delete(entry.cacheKey));
  }
}

/**
 * A `reports` entry is usually a media URL, but not always: `dialogueCoverage`
 * is a structured report whose own `url` points at the vendor file. Routing
 * every entry through the media resolver threw `startsWith is not a function`
 * on the first structured report and blanked the whole workspace (live
 * 2026-09-02). Strings resolve as before; objects pass through with only
 * their `url` field resolved.
 */
export async function resolveReportValue(value: unknown): Promise<unknown> {
  if (typeof value === 'string' || value === null || value === undefined) {
    return resolveProjectMediaUrl(value as string | null | undefined);
  }
  if (typeof value === 'object' && !Array.isArray(value)) {
    const record = value as Record<string, unknown>;
    if (typeof record.url === 'string') {
      return { ...record, url: await resolveProjectMediaUrl(record.url) };
    }
    return record;
  }
  return value;
}

function isLocalProjectSelected(): boolean {
  try {
    assertCloudProjectSurface();
    return false;
  } catch (error) {
    if (isLocalProjectSurfaceError(error)) return true;
    throw error;
  }
}

function localMediaReference(url: string | null | undefined): string | undefined {
  if (!url) return undefined;
  if (/^(?:data:|blob:)/i.test(url)) return url;
  try {
    const parsed = new URL(url, 'https://morpheus.invalid');
    const pathname = parsed.pathname.replace(/^\/runtime\/[^/]+(?=\/(?:api|bridge)\/projects\/)/, '');
    if (!/^\/(?:api|bridge)\/projects\//.test(pathname)) return url;
    parsed.pathname = pathname;
    parsed.searchParams.delete('access_token');
    parsed.searchParams.delete('share_token');
    return /^(?:https?:)?\/\//i.test(url)
      ? parsed.toString()
      : parsed.pathname + parsed.search + parsed.hash;
  } catch {
    return url;
  }
}

async function resolveProjectMediaUrl(
  url: string | null | undefined,
  transform?: MediaTransformOptions,
): Promise<string | undefined> {
  // Local file references bypass cloud signing and every signed-URL cache.
  if (isLocalProjectSelected()) return localMediaReference(url);
  const normalized = normalizeAssetUrl(url);
  if (!normalized) {
    return undefined;
  }
  const fallback = withAccessTokenQuery(normalized);
  if (/^(?:data:|blob:)/i.test(normalized)) {
    return normalized;
  }
  const parsed = parseProjectMediaSource(normalized);
  if (!parsed || (!apiAccessToken && !apiShareToken) || !parsed.filename) {
    return fallback;
  }

  // Transform variants need their own cache slot so a 64x64 cast strip request
  // doesn't poison a full-resolution detail-pane URL or vice versa.
  const cacheKey = `${parsed.cacheKey}${transformCacheSuffix(transform)}`;

  const cached = mediaUrlCache.get(cacheKey);
  const now = Date.now();
  if (cached && cached.expiresAt > now) {
    return cached.url;
  }

  const existing = mediaUrlInFlight.get(cacheKey);
  if (existing) {
    return existing;
  }

  const attempt = new Promise<string | undefined>((resolve) => {
    enqueueMediaSignedUrl({ cacheKey, fallback, parsed, transform, resolve });
  });

  mediaUrlInFlight.set(cacheKey, attempt);
  return attempt;
}

/** Sign the exact API source without a CDN transform, only on viewer demand. */
export function resolveLightboxMediaUrl(source: string): Promise<string | undefined> {
  return resolveProjectMediaUrl(source);
}

// Default transform sizes used across the UI. Centralising them here means the
// API layer decides bandwidth/quality tradeoffs instead of every component
// guessing. THUMBNAIL=cast strip / frame strip / left-rail card; PREVIEW=
// detail panel preview; FULL=hero / fullscreen.
//
// CONCURRENCY_ROADMAP B2 — sized per surface so the Supabase Smart CDN
// caches the right variant for the place it'll actually be drawn.
// 16:9 for timeline frames (matches Replicate's default landscape output,
// no letterbox crop). Cast references are generated at 9:16 and must keep
// that ratio all the way through the CDN; location/prop cards retain their
// existing square transforms. 960px wide is roughly 2x the largest detail
// panel slot at standard zoom.
export const MEDIA_THUMBNAIL_TRANSFORM: MediaTransformOptions = {
  width: 320,
  height: 180,
  resize: 'cover',
  quality: 70,
  format: 'webp',
};
export const MEDIA_ENTITY_THUMBNAIL_TRANSFORM: MediaTransformOptions = {
  width: 320,
  height: 320,
  resize: 'cover',
  quality: 75,
  format: 'webp',
};
export const MEDIA_CAST_THUMBNAIL_TRANSFORM: MediaTransformOptions = {
  width: 320,
  height: 568,
  resize: 'contain',
  quality: 75,
  format: 'webp',
};
export const MEDIA_PREVIEW_TRANSFORM: MediaTransformOptions = {
  width: 960,
  height: 540,
  resize: 'contain',
  quality: 80,
  format: 'webp',
};
// NOTE: comic pages are sized SERVER-side, not through these transforms.
// `comic/pages/` is not in MEDIA_KIND_PREFIXES, so parseProjectMediaSource
// returns null for a page and resolveProjectMediaUrl falls back to the plain
// routed URL — a transform passed for a page would be silently ignored. The
// portrait sizing therefore lives at the one place that does take effect:
// project_thumbnail_url's call in web/workspace_timeline.py.
export const MEDIA_ENTITY_PREVIEW_TRANSFORM: MediaTransformOptions = {
  width: 640,
  height: 640,
  // Reference inspection must retain the complete plate, including its edges.
  // Cards still use their separate cropped thumbnail transform.
  resize: 'contain',
  quality: 80,
  format: 'webp',
};
export const MEDIA_CAST_PREVIEW_TRANSFORM: MediaTransformOptions = {
  width: 576,
  height: 1024,
  resize: 'contain',
  quality: 80,
  format: 'webp',
};

// ============================================================================
// HTTP Client
// ============================================================================

export interface ApiProblemDetails {
  type?: string;
  title?: string;
  status: number;
  detail?: string;
  instance?: string;
  code?: string;
  state?: string;
  action?: string;
  retryable?: boolean;
  reason?: string;
  displayMessage?: string;
  revisions?: Record<string, unknown>;
  correlation_id?: string;
  correlationId?: string;
  [key: string]: unknown;
}

export class ApiProblemError extends Error {
  /** Message plus, on a server fault, the support reference an operator can search for (audit O-4). */
  static describe(problem: ApiProblemDetails): string {
    const base = problem.displayMessage || problem.detail || problem.title || `HTTP ${problem.status}`;
    const cid = problem.correlationId || problem.correlation_id;
    if (problem.status >= 500 && cid) {
      const ref = cid.slice(0, 8);
      return base.includes(ref) ? base : `${base} (ref ${ref})`;
    }
    return base;
  }

  readonly status: number;
  readonly code: string | null;
  readonly problem: ApiProblemDetails;

  constructor(problem: ApiProblemDetails) {
    super(ApiProblemError.describe(problem));
    this.name = 'ApiProblemError';
    this.status = problem.status;
    this.code = typeof problem.code === 'string' && problem.code.trim()
      ? problem.code.trim()
      : null;
    this.problem = problem;
  }
}

function problemFromPayload(status: number, payload: unknown): ApiProblemDetails {
  const body = payload && typeof payload === 'object'
    ? payload as Record<string, unknown>
    : {};
  const nested = body.detail && typeof body.detail === 'object'
    ? body.detail as Record<string, unknown>
    : null;
  const extensions = nested ? { ...body, ...nested } : body;
  const detail = [
    typeof body.detail === 'string' ? body.detail : null,
    typeof extensions.message === 'string' ? extensions.message : null,
    typeof extensions.reason === 'string' ? extensions.reason : null,
    typeof body.error === 'string' ? body.error : null,
  ].find((value) => value?.trim())?.trim();
  const rawCode = extensions.code ?? extensions.error;
  const code = typeof rawCode === 'string' && rawCode.trim() ? rawCode.trim() : undefined;
  return {
    ...extensions,
    status,
    detail,
    code,
    title: typeof body.title === 'string' ? body.title : undefined,
    type: typeof body.type === 'string' ? body.type : undefined,
    instance: typeof body.instance === 'string' ? body.instance : undefined,
  };
}

function generateIdempotencyKey(): string {
  // OBJ-018: stable per-logical-operation UUID. Mutated into
  // options.headers so fetchApi's internal rebind retry (see line
  // ~430 below) sends the same key on both attempts and the gateway's
  // idempotency middleware treats them as one operation.
  try {
    return crypto.randomUUID();
  } catch {
    return `idem-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
  }
}

async function fetchApi<T>(
  endpoint: string,
  options: ApiRequestInit = {},
  allowRebind = true,
  pendingRetries = 2,
): Promise<T> {
  const assertStillCloud = assertCloudProjectSurface(endpoint);
  try {
    const result = await fetchApiUnchecked<T>(endpoint, options, allowRebind, pendingRetries);
    assertStillCloud();
    return result;
  } catch (error) {
    assertStillCloud();
    throw error;
  }
}

async function fetchApiUnchecked<T>(
  endpoint: string,
  options: ApiRequestInit = {},
  allowRebind = true,
  pendingRetries = 2,
): Promise<T> {
  const endpointProjectId = projectIdFromEndpoint(endpoint);

  // Pre-flight sanity check: if the endpoint is project-scoped (/api/projects/B/...)
  // and the current apiBaseUrl is bound to a different project (/runtime/A/),
  // we'd otherwise send the request to the wrong runtime container and get a
  // 500 (see console log: /runtime/A/api/projects/B/workspace → 500). Rebind
  // BEFORE firing the request when the IDs disagree to avoid the wasted round
  // trip and the user-visible error.
  if (allowRebind && endpointProjectId) {
    const baseProjectId = projectIdFromRuntimeBase(apiBaseUrl);
    if (baseProjectId && baseProjectId !== endpointProjectId) {
      await rebindProjectRuntime(endpointProjectId);
    }
  }

  // OBJ-018: stamp mutating requests with an Idempotency-Key header on
  // first entry. Mutating the options in place means the internal
  // rebind retry sends the same key, so the gateway dedups the pair as
  // one logical operation. GET / HEAD / OPTIONS are never stamped.
  const method = (options.method || 'GET').toUpperCase();
  const isMutation = method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS';
  if (isMutation) {
    const existing = options.headers;
    const merged: Record<string, string> = {};
    if (existing instanceof Headers) {
      existing.forEach((value, key) => {
        merged[key] = value;
      });
    } else if (Array.isArray(existing)) {
      for (const [k, v] of existing) merged[k] = v;
    } else if (existing && typeof existing === 'object') {
      Object.assign(merged, existing as Record<string, string>);
    }
    const hasKey = Object.keys(merged).some((k) => k.toLowerCase() === 'idempotency-key');
    if (!hasKey) {
      merged['Idempotency-Key'] = generateIdempotencyKey();
    }
    options.headers = merged;
  }

  const requestBaseUrl = requestBaseForEndpoint(endpoint);
  const url = `${requestBaseUrl}${endpoint}`;
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers = new Headers(options.headers || {});
  if (!isFormData && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (apiAccessToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${apiAccessToken}`);
  } else if (apiShareToken && !headers.has('X-Share-Token')) {
    headers.set('X-Share-Token', apiShareToken);
  }

  const { timeoutMs, ...init } = options;
  const response = await fetchWithTimeout(url, {
    ...init,
    headers,
  }, timeoutMs);
  const projectId = endpointProjectId;

  if (!response.ok) {
    // Preserve explicit structural refusals before any resend or rebind.
    let errorAllowsRetry = true;
    try {
      errorAllowsRetry = problemFromPayload(response.status, await response.clone().json()).retryable !== false;
    } catch {
      // Unstructured proxy failures retain the existing recovery contract.
    }
    // 503 Service Unavailable — the gateway returns this when Supabase
    // GoTrue is transiently 5xx'ing (distinct from a bad token, which
    // is 401). Wait briefly and retry with the same token before the
    // rebind/refresh paths kick in, since a Cloudflare blip against
    // Supabase shouldn't force a full auth re-negotiation.
    if (allowRebind && errorAllowsRetry && response.status === 503) {
      const retryAfter = response.headers.get('retry-after');
      const waitMs = Math.min(Math.max(Number(retryAfter) || 0, 0.5) * 1000, 3000);
      await new Promise((resolve) => setTimeout(resolve, waitMs));
      return fetchApi<T>(endpoint, options, false);
    }
    // 401 Unauthorized — the token is either expired or the gateway
    // couldn't validate it. The Supabase client has autoRefreshToken
    // on its own timer, but that timer doesn't help when the tab was
    // suspended or a request beats the scheduled refresh. Pull a fresh
    // session and retry once before surfacing the error — without this,
    // every expired-token request on /bridge/* surfaces as a user error
    // and the tab polls forever on the stale token.
    if (allowRebind && response.status === 401) {
      const fresh = await refreshApiAccessToken();
      if (!fresh) notifySessionLost('refresh_failed');
      if (fresh) {
        apiAccessToken = fresh;
        // Strip any caller-provided Authorization header before the
        // retry so the fresh token actually gets applied. Without this,
        // a caller that passed its own stale bearer via options.headers
        // would keep sending the stale token on the refresh retry
        // (fetchApi only sets Authorization when the request doesn't
        // already have one), and the retry would just 401 again.
        return fetchApi<T>(endpoint, stripAuthHeader(options), false);
      }
    }
    if (
      allowRebind &&
      errorAllowsRetry &&
      projectId &&
      // Added 500 to the rebindable-status list because cross-wired requests
      // (apiBaseUrl=/runtime/A, path=/api/projects/B) come back as 500 from
      // the gateway when project A's runtime tries to serve project B's
      // payload. Without 500 here, the healer never fires.
      //
      // 409 is deliberately NOT here. A rebind heals mis-routing, and a
      // mis-routed request answers 401/404/405/500/502/503 -- never 409. A 409
      // is the server describing state it understood perfectly, and this retry
      // re-sends the *same* Idempotency-Key (mutated into `options` above), so
      // the second attempt could only ever collide with the first attempt's own
      // pending row and come back `idempotent_request_pending`.
      //
      // That overwrote the two 409 recovery contracts the UI is built on --
      // `job_dead_lettered` (action: clear_failure) and
      // `authoring_revision_mismatch` (action: replan). WorkersAPI.retry reads
      // the first to clear a dead-letter and re-issue automatically; with the
      // code replaced it saw an unknown error, skipped the clear, and surfaced
      // "Could not retry project: idempotent_request_pending" on a project that
      // then stayed stalled, because retry was the only affordance that could
      // have freed it (live 2026-08-21).
      [401, 404, 405, 500, 502, 503].includes(response.status) &&
      await rebindProjectRuntime(projectId)
    ) {
      return fetchApi<T>(endpoint, options, false);
    }
    const raw = await response.text().catch(() => '');
    let parsedPayload: unknown = null;
    if (raw.trim()) {
      try {
        parsedPayload = JSON.parse(raw);
      } catch {
        // HTML/proxy/provider bodies are operator diagnostics, not member
        // copy. Fail closed when the response is not a convertible problem.
        parsedPayload = {
          title: 'Request failed',
          detail: 'The request could not be completed. Try again.',
          code: 'unstructured_error_response',
        };
      }
    }
    const problem = problemFromPayload(response.status, parsedPayload);
    // A duplicate of a still-running command has no result yet. Retrieve the
    // same idempotent command after the server's delay; never mint a new key.
    if (response.status === 409 && problem.code === 'idempotent_request_pending'
        && headers.has('Idempotency-Key') && pendingRetries > 0) {
      const delay = Math.min(Math.max(Number(response.headers.get('retry-after')) || 5, 1), 5) * 1000;
      await new Promise((resolve) => setTimeout(resolve, delay));
      return fetchApi<T>(endpoint, options, false, pendingRetries - 1);
    }
    problem.correlationId = problem.correlationId || problem.correlation_id || correlationIdOf(response) || undefined;
    if (response.status === 402 && problem.code === 'insufficient_credits') {
      problem.detail = 'Not enough credits to run this step.';
      if (typeof window !== 'undefined') {
        window.dispatchEvent(
          new CustomEvent('morpheus:insufficient-credits', {
            detail: problem.economy ?? null,
          }),
        );
      }
    }
    throw new ApiProblemError(problem);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('text/html')) {
    if (allowRebind && projectId && await rebindProjectRuntime(projectId)) {
      return fetchApi<T>(endpoint, options, false);
    }
    throw new Error(`API returned HTML instead of JSON for ${endpoint}. Backend routing is not configured for the active project.`);
  }
  if (contentType.includes('application/json')) {
    return response.json();
  }

  return (await response.text()) as T;
}

function filenameFromContentDisposition(value: string | null): string | undefined {
  if (!value) {
    return undefined;
  }
  const utfMatch = value.match(/filename\*=UTF-8''([^;]+)/i);
  if (utfMatch?.[1]) {
    try {
      return decodeURIComponent(utfMatch[1].replace(/^"|"$/g, ''));
    } catch {
      return utfMatch[1].replace(/^"|"$/g, '');
    }
  }
  const match = value.match(/filename=("[^"]+"|[^;]+)/i);
  return match?.[1]?.replace(/^"|"$/g, '').trim() || undefined;
}

async function fetchApiBlob(
  endpoint: string,
  options: RequestInit = {},
  allowRebind = true,
): Promise<{ blob: Blob; filename?: string }> {
  const assertStillCloud = assertCloudProjectSurface(endpoint);
  try {
    const result = await fetchApiBlobUnchecked(endpoint, options, allowRebind);
    assertStillCloud();
    return result;
  } catch (error) {
    assertStillCloud();
    throw error;
  }
}

async function fetchApiBlobUnchecked(
  endpoint: string,
  options: RequestInit = {},
  allowRebind = true,
): Promise<{ blob: Blob; filename?: string }> {
  const endpointProjectId = projectIdFromEndpoint(endpoint);

  if (allowRebind && endpointProjectId) {
    const baseProjectId = projectIdFromRuntimeBase(apiBaseUrl);
    if (baseProjectId && baseProjectId !== endpointProjectId) {
      await rebindProjectRuntime(endpointProjectId);
    }
  }

  const headers = new Headers(options.headers || {});
  if (apiAccessToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${apiAccessToken}`);
  } else if (apiShareToken && !headers.has('X-Share-Token')) {
    headers.set('X-Share-Token', apiShareToken);
  }

  const requestBaseUrl = requestBaseForEndpoint(endpoint);
  const response = await fetchWithTimeout(`${requestBaseUrl}${endpoint}`, {
    ...options,
    headers,
  });
  const projectId = endpointProjectId;

  if (!response.ok) {
    if (allowRebind && response.status === 401) {
      const fresh = await refreshApiAccessToken();
      if (!fresh) notifySessionLost('refresh_failed');
      if (fresh) {
        apiAccessToken = fresh;
        return fetchApiBlob(endpoint, stripAuthHeader(options), false);
      }
    }
    if (
      allowRebind &&
      projectId &&
      [401, 404, 405, 500, 502, 503].includes(response.status) &&
      await rebindProjectRuntime(projectId)
    ) {
      return fetchApiBlob(endpoint, options, false);
    }
    const raw = await response.text().catch(() => '');
    let payload: unknown = null;
    try { payload = JSON.parse(raw); } catch { /* Proxy text is not member copy. */ }
    const problem = problemFromPayload(response.status, payload);
    problem.correlationId = problem.correlationId || problem.correlation_id || correlationIdOf(response) || undefined;
    throw new ApiProblemError(problem);
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('text/html')) {
    if (allowRebind && projectId && await rebindProjectRuntime(projectId)) {
      return fetchApiBlob(endpoint, options, false);
    }
    throw new Error(`API returned HTML instead of a download for ${endpoint}. Backend routing is not configured for the active project.`);
  }

  return {
    blob: await response.blob(),
    filename: filenameFromContentDisposition(response.headers.get('content-disposition')),
  };
}

function isProjectLike(value: unknown): value is Project {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const candidate = value as Partial<Project>;
  return (
    typeof candidate.id === 'string' &&
    typeof candidate.name === 'string' &&
    typeof candidate.createdAt === 'string' &&
    typeof candidate.updatedAt === 'string'
  );
}

function normalizeProject(project: Project): Project {
  const legacyCreativity = String(project.creativityLevel || '').toLowerCase();
  const creativityLevel: CreativityLevel = legacyCreativity === 'strict'
    ? 'strict'
    : legacyCreativity === 'creative' || legacyCreativity === 'unbounded'
      ? 'creative'
      : 'balanced';
  return {
    ...project,
    creativityLevel,
    projectScope: project.projectScope ?? 'film',
    projectScopes: project.projectScopes?.length
      ? project.projectScopes
      : [project.projectScope ?? 'film'],
    beatBudget: project.beatBudget ?? 'auto',
    createdAt: new Date(project.createdAt),
    updatedAt: new Date(project.updatedAt),
    coverImageUrl: normalizeAssetUrl(project.coverImageUrl),
  };
}

export function normalizeAssetUrl(url: string | null | undefined): string | undefined {
  if (isLocalProjectSelected()) return localMediaReference(url);
  if (!url) {
    return undefined;
  }
  if (/^(?:https?:)?\/\//i.test(url) || url.startsWith('data:') || url.startsWith('blob:')) {
    return withAccessTokenQuery(url);
  }
  if (url.startsWith('/')) {
    // An already-routed URL names the runtime it belongs to, so routing it a
    // second time prepends whichever project happens to be selected now and
    // yields /runtime/a/runtime/b/api/... — a 404, and a blank tile wherever
    // it renders. projectIdFromEndpoint is anchored at ^/api/projects, so it
    // cannot see the project through the /runtime prefix and reports null,
    // which is what sends this down the apiBaseUrl fallback below.
    if (/^\/runtime\/[^/]+\//.test(url)) {
      return withAccessTokenQuery(url);
    }
    const endpointProjectId = projectIdFromEndpoint(url);
    const assetBase = endpointProjectId
      ? runtimeApiBaseForProject(endpointProjectId)
      : apiBaseUrl;
    return withAccessTokenQuery(`${assetBase}${url}`);
  }
  return withAccessTokenQuery(url);
}

// Thumbnail sizing policy
// ------------------------
// The per-project sidecar's /api/projects/:id/thumbnail/... endpoint renders
// a resized webp and serves it with `Cache-Control: public, max-age=31536000,
// immutable`. The URL is the cache key, so every size variant is cached
// independently in the browser + any intermediary CDN. Picking tight sizes
// here directly controls bandwidth and first-paint time — a 480x480 cast
// thumb is ~65KB, the 300x300 variant lands around ~25KB at q70 webp.
//
// Targets (enforced below):
//   - Timeline frame tile      cap 200 wide, 16:9            (MAX 200 × 113)
//   - Entity card (cast/prop)  cap 300 square                (MAX 300 × 300)
//   - Entity card (location)   cap 300 wide, 16:9            (MAX 300 × 169)
//   - Frame detail preview is NOT capped here — it feeds the detail
//     panel hero, which wants crisper pixels. Keeping 640x360 there.

// Thumbnail dimension caps. Changing these is the single lever for entity-
// card / timeline thumbnail size — keep them here so it's one edit site.

function normalizeEntity(entity: Entity): Entity {
  const imageUrl = normalizeAssetUrl(entity.imageUrl);
  return {
    ...entity,
    imageUrl,
    thumbnailUrl: imageUrl,
  };
}

function normalizeStoryboardFrame(frame: StoryboardFrame): StoryboardFrame {
  const imageUrl = normalizeAssetUrl(frame.imageUrl);
  return {
    ...frame,
    imageUrl,
    thumbnailUrl: imageUrl,
  };
}

function normalizeTimelineFrame(frame: TimelineFrame): TimelineFrame {
  const imageUrl = normalizeAssetUrl(frame.imageUrl);
  const videoUrl = normalizeAssetUrl(frame.videoUrl);
  return {
    ...frame,
    imageUrl,
    videoUrl,
    thumbnailUrl: imageUrl,
  };
}

export function preloadImageAsset(url: string | null | undefined): void {
  const normalized = normalizeAssetUrl(url);
  if (!normalized || typeof window === 'undefined' || normalized.startsWith('data:') || normalized.startsWith('blob:')) {
    return;
  }
  if (preloadedImageUrls.has(normalized)) {
    return;
  }
  preloadedImageUrls.add(normalized);
  schedulePreload(() => {
    const img = new window.Image();
    img.decoding = 'async';
    img.src = normalized;
  });
}

export function preloadVideoAsset(url: string | null | undefined, posterUrl?: string | null): void {
  const normalized = normalizeAssetUrl(url);
  if (!normalized || typeof window === 'undefined' || normalized.startsWith('data:') || normalized.startsWith('blob:')) {
    return;
  }
  if (preloadedVideoUrls.has(normalized)) {
    return;
  }
  preloadedVideoUrls.add(normalized);
  schedulePreload(() => {
    const video = document.createElement('video');
    video.preload = 'metadata';
    video.muted = true;
    video.playsInline = true;
    const poster = normalizeAssetUrl(posterUrl);
    if (poster) {
      video.poster = poster;
      preloadImageAsset(poster);
    }
    video.src = normalized;
    video.load();
  });
}

export function preloadMediaWindow(
  items: Array<{
    imageUrl?: string | null;
    videoUrl?: string | null;
    posterUrl?: string | null;
    thumbnailUrl?: string | null;
  }>,
): void {
  items.forEach((item) => {
    // Preload the thumbnail — that is what renders in card / timeline
    // strips. Only fall back to the full image when no thumb exists (it
    // is then the render source). Eagerly pulling EVERY full-res frame
    // composite (~MBs each, see MediaImage's cache note) multiplied a
    // workspace open into tens of MB of background transfer and defeated
    // the in-viewport lazy loading; the detail-panel hero fetch on click
    // is the right time to pay for full resolution.
    preloadImageAsset(item.thumbnailUrl);
    if (!item.thumbnailUrl) {
      preloadImageAsset(item.imageUrl || item.posterUrl);
    }
    if (item.videoUrl) {
      preloadVideoAsset(item.videoUrl, item.posterUrl || item.imageUrl);
    }
  });
}

// Called right after hydrateWorkspace() commits. Fires a background
// <img decoding=async> for every entity / frame-review / timeline thumb
// and a <video preload=metadata> for every clip poster. The browser's HTTP
// cache keys on URL, so subsequent <img src=...> in LeftPanel / TimelineBar
// / DetailPanel hit the same cached bytes without a network round trip.
// Deduped across calls via preloadedImageUrls / preloadedVideoUrls Sets.
export function precacheWorkspaceMedia(snapshot: {
  project?: { coverImageUrl?: string | null } | null;
  entities?: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }> | null;
  storyboardFrames?: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }> | null;
  timelineFrames?: Array<{
    imageUrl?: string | null;
    videoUrl?: string | null;
    thumbnailUrl?: string | null;
  }> | null;
} | null | undefined): void {
  if (!snapshot || typeof window === 'undefined') {
    return;
  }
  if (snapshot.project?.coverImageUrl) {
    preloadImageAsset(snapshot.project.coverImageUrl);
  }
  if (snapshot.entities) {
    preloadMediaWindow(snapshot.entities);
  }
  if (snapshot.storyboardFrames) {
    preloadMediaWindow(snapshot.storyboardFrames);
  }
  if (snapshot.timelineFrames) {
    preloadMediaWindow(snapshot.timelineFrames);
  }
}

function normalizeAgentMessage(message: AgentMessage): AgentMessage {
  return {
    ...message,
    timestamp: new Date(message.timestamp),
  };
}

async function normalizeVisualReferenceAsync(reference: VisualReferenceSeed): Promise<VisualReferenceSeed> {
  return {
    ...reference,
    imageUrl: await resolveProjectMediaUrl(reference.imageUrl || undefined),
  };
}

async function normalizeCreativeConceptAsync(concept: CreativeConcept): Promise<CreativeConcept> {
  return {
    ...concept,
    visualReferences: await Promise.all((concept.visualReferences || []).map(normalizeVisualReferenceAsync)),
  };
}

async function normalizeProjectAsync(project: Project): Promise<Project> {
  return {
    ...normalizeProject(project),
    // Cover art is rendered both as a card thumbnail (project list) and as
    // a hero image (project workspace). Prefer the preview transform —
    // small-enough for cards, sharp-enough for the hero — so the same URL
    // services both views without a round trip.
    coverImageUrl: await resolveProjectMediaUrl(project.coverImageUrl, MEDIA_PREVIEW_TRANSFORM),
  };
}

async function normalizeEntityAsync(entity: Entity): Promise<Entity> {
  const normalized = normalizeEntity(entity);
  // Principals, extras, crowds, and cast-age rows all share the native 9:16
  // portrait contract. Tier is story semantics, never a different card size.
  const isCastPortrait = normalized.type === 'cast' || normalized.type === 'cast_age';
  const entityPreviewTransform = isCastPortrait
    ? MEDIA_CAST_PREVIEW_TRANSFORM
    : MEDIA_ENTITY_PREVIEW_TRANSFORM;
  const entityThumbnailTransform = isCastPortrait
    ? MEDIA_CAST_THUMBNAIL_TRANSFORM
    : MEDIA_ENTITY_THUMBNAIL_TRANSFORM;
  const [imageUrl, thumbnailUrl, stateVariants, directionalCells, locationGrid] = await Promise.all([
    resolveProjectMediaUrl(normalized.imageUrl, entityPreviewTransform),
    resolveProjectMediaUrl(normalized.thumbnailUrl || normalized.imageUrl, entityThumbnailTransform),
    Promise.all(
      (normalized.stateVariants || []).map(async (variant) => {
        const [variantImageUrl, variantThumbnailUrl] = await Promise.all([
          resolveProjectMediaUrl(variant.imageUrl, entityPreviewTransform),
          resolveProjectMediaUrl(variant.imageUrl, entityThumbnailTransform),
        ]);
        return {
          ...variant,
          imageUrl: variantImageUrl,
          thumbnailUrl: variantThumbnailUrl,
        };
      }),
    ),
    // Location (and sub-location) cardinal cells resolve through the same
    // media-URL resolver as stateVariants so each dissected cell gets a
    // signed/transformed preview URL. The backend always emits 4 cells in
    // canonical order; unavailable cells carry an imageUrl that may point at
    // a not-yet-existing file, so the UI gates on `available`.
    Promise.all(
      (normalized.directionalCells || []).map(async (cell) => ({
        ...cell,
        imageUrl: await resolveProjectMediaUrl(cell.imageUrl, MEDIA_ENTITY_PREVIEW_TRANSFORM),
      })),
    ),
    normalized.locationGrid
      ? Promise.all([
          resolveProjectMediaUrl(
            normalized.locationGrid.primary?.imageUrl,
            MEDIA_ENTITY_PREVIEW_TRANSFORM,
          ),
          resolveProjectMediaUrl(
            normalized.locationGrid.buildUp?.imageUrl,
            MEDIA_ENTITY_PREVIEW_TRANSFORM,
          ),
          resolveProjectMediaUrl(
            normalized.locationGrid.grids?.exterior?.imageUrl,
            MEDIA_ENTITY_PREVIEW_TRANSFORM,
          ),
          resolveProjectMediaUrl(
            normalized.locationGrid.grids?.interior?.imageUrl,
            MEDIA_ENTITY_PREVIEW_TRANSFORM,
          ),
          Promise.all(
            (normalized.locationGrid.cells || []).map(async (cell) => ({
              ...cell,
              imageUrl: await resolveProjectMediaUrl(
                cell.imageUrl,
                MEDIA_ENTITY_PREVIEW_TRANSFORM,
              ),
            })),
          ),
        ]).then(([primaryUrl, buildUpUrl, exteriorUrl, interiorUrl, cells]) => ({
          ...normalized.locationGrid!,
          primary: { ...normalized.locationGrid!.primary, imageUrl: primaryUrl },
          buildUp: { ...normalized.locationGrid!.buildUp, imageUrl: buildUpUrl },
          grids: {
            exterior: normalized.locationGrid!.grids?.exterior
              ? { ...normalized.locationGrid!.grids.exterior, imageUrl: exteriorUrl }
              : undefined,
            interior: normalized.locationGrid!.grids?.interior
              ? { ...normalized.locationGrid!.grids.interior, imageUrl: interiorUrl }
              : undefined,
          },
          cells,
        }))
      : undefined,
  ]);
  return {
    ...normalized,
    imageUrl,
    thumbnailUrl,
    stateVariants,
    directionalCells,
    locationGrid,
    sourceImageUrl: normalized.sourceImageUrl || normalized.imageUrl,
  };
}

async function normalizeStoryboardFrameAsync(frame: StoryboardFrame): Promise<StoryboardFrame> {
  const normalized = normalizeStoryboardFrame(frame);
  const [imageUrl, thumbnailUrl] = await Promise.all([
    resolveProjectMediaUrl(normalized.imageUrl, MEDIA_PREVIEW_TRANSFORM),
    resolveProjectMediaUrl(normalized.thumbnailUrl || normalized.imageUrl, MEDIA_THUMBNAIL_TRANSFORM),
  ]);
  return {
    ...normalized,
    imageUrl,
    thumbnailUrl,
    sourceImageUrl: normalized.sourceImageUrl || normalized.imageUrl,
  };
}

async function normalizeTimelineFrameAsync(frame: TimelineFrame): Promise<TimelineFrame> {
  const normalized = normalizeTimelineFrame(frame);
  const [imageUrl, thumbnailUrl, videoUrl] = await Promise.all([
    resolveProjectMediaUrl(normalized.imageUrl, MEDIA_PREVIEW_TRANSFORM),
    resolveProjectMediaUrl(normalized.thumbnailUrl || normalized.imageUrl, MEDIA_THUMBNAIL_TRANSFORM),
    // Videos can't be transformed, so leave them un-transformed; the helper
    // skips the transform branch automatically for non-image suffixes.
    resolveProjectMediaUrl(normalized.videoUrl),
  ]);
  return {
    ...normalized,
    imageUrl,
    thumbnailUrl,
    videoUrl,
  };
}

async function normalizeComicPageAsync(page: ComicPage): Promise<ComicPage> {
  // No transform argument: see the MEDIA_KIND_PREFIXES note above — a page is
  // not a resolvable media kind, so the server's own portrait thumbnail is the
  // sizing, and what this adds is the runtime base + access token every other
  // media list already gets.
  const [imageUrl, thumbnailUrl] = await Promise.all([
    resolveProjectMediaUrl(page.imageUrl),
    resolveProjectMediaUrl(page.thumbnailUrl || page.imageUrl),
  ]);
  return {
    ...page,
    imageUrl: imageUrl ?? null,
    thumbnailUrl: thumbnailUrl ?? null,
  };
}

type ApprovalReviewBinding = Record<string, unknown>;
interface ReviewedApprovalAuthority {
  approvalRevision: number;
  gates: Record<string, { evidence?: ApprovalReviewBinding | null }>;
}

interface ReviewedApprovalContext {
  gate: string;
  expectedApprovalRevision: number;
  reviewBinding: ApprovalReviewBinding;
}

const reviewedApprovalAuthorities = new Map<string, ReviewedApprovalAuthority>();
const approvalCommandIds = new Map<string, string>();
const approvalCommandsInFlight = new Map<string, Promise<unknown>>();
const APPROVAL_COMMAND_STORAGE_PREFIX = 'morpheuswire.approval-command.v1:';
const NATIVE_RECOVERY_STORAGE_PREFIX = 'morpheuswire.native-stage-recovery.v1:';

interface PendingNativeApprovalRecovery {
  context: ReviewedApprovalContext;
  commandId: string;
}

function nativeRecoveryStorageKey(projectId: string, gate: string): string {
  return `${NATIVE_RECOVERY_STORAGE_PREFIX}${encodeURIComponent(projectId)}:${encodeURIComponent(gate)}`;
}

function loadNativeApprovalRecovery(projectId: string, gate: string): PendingNativeApprovalRecovery | null {
  try {
    if (typeof window === 'undefined') return null;
    const raw = window.sessionStorage.getItem(nativeRecoveryStorageKey(projectId, gate));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingNativeApprovalRecovery>;
    const context = parsed.context;
    if (!context || context.gate !== gate || !Number.isInteger(context.expectedApprovalRevision)
        || !context.reviewBinding || typeof context.reviewBinding !== 'object'
        || typeof parsed.commandId !== 'string'
        || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(parsed.commandId)) {
      window.sessionStorage.removeItem(nativeRecoveryStorageKey(projectId, gate));
      return null;
    }
    return { context, commandId: parsed.commandId };
  } catch {
    return null;
  }
}

function saveNativeApprovalRecovery(
  projectId: string,
  context: ReviewedApprovalContext,
  commandId: string,
): void {
  try {
    if (typeof window !== 'undefined') {
      window.sessionStorage.setItem(
        nativeRecoveryStorageKey(projectId, context.gate),
        JSON.stringify({ context, commandId } satisfies PendingNativeApprovalRecovery),
      );
    }
  } catch {
    // The command ID itself remains in the hashed retry entry; a later click
    // can still recover if this browser permits storage again.
  }
}

function clearNativeApprovalRecovery(projectId: string, gate: string): void {
  try {
    if (typeof window !== 'undefined') {
      window.sessionStorage.removeItem(nativeRecoveryStorageKey(projectId, gate));
    }
  } catch {
    // The durable server command remains authoritative if browser storage is unavailable.
  }
}

function canonicalGateCandidates(gate: string): string[] {
  const normalized = String(gate || '').trim().toLowerCase();
  const candidates: Record<string, string[]> = {
    skeleton: ['outline', 'skeleton'],
    outline: ['outline', 'skeleton'],
    entity_review: ['entity', 'entity_review', 'pre_assets'],
    entity: ['entity', 'entity_review', 'pre_assets'],
    references: ['references', 'reference'],
    reference: ['references', 'reference'],
    script: ['script'],
    script_review: ['script', 'script_review'],
    timeline: ['timeline'],
    video: ['video'],
  };
  return candidates[normalized] || [normalized];
}

function cloneJsonValue<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function cacheReviewedApprovalAuthority(snapshot: WorkspaceSnapshot): void {
  const projectId = String(snapshot.project?.id || '').trim();
  const authority = snapshot.approvalAuthority;
  if (!projectId || !authority || !Number.isInteger(authority.approvalRevision)
      || !authority.gates || typeof authority.gates !== 'object') {
    if (projectId) reviewedApprovalAuthorities.delete(projectId);
    return;
  }
  reviewedApprovalAuthorities.set(projectId, cloneJsonValue(authority));
}

function reviewedApprovalContext(projectId: string, gate: string): ReviewedApprovalContext {
  const authority = reviewedApprovalAuthorities.get(projectId);
  if (!authority) {
    throw new Error('Refresh this project before approving or requesting changes. The reviewed gate authority is unavailable.');
  }
  const candidates = canonicalGateCandidates(gate);
  const selected = candidates.map((key) => authority.gates[key]).find((item) =>
    item && item.evidence && typeof item.evidence === 'object',
  );
  if (!selected || !selected.evidence || typeof selected.evidence !== 'object') {
    return {
      gate: String(gate || '').trim().toLowerCase(),
      expectedApprovalRevision: authority.approvalRevision ?? 0,
      reviewBinding: {},
    };
  }
  return {
    gate: String(gate || '').trim().toLowerCase(),
    expectedApprovalRevision: authority.approvalRevision,
    reviewBinding: cloneJsonValue(selected.evidence),
  };
}

function stableJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stableJson).join(',')}]`;
  if (value && typeof value === 'object') {
    const record = value as Record<string, unknown>;
    return `{${Object.keys(record).sort().map((key) => `${JSON.stringify(key)}:${stableJson(record[key])}`).join(',')}}`;
  }
  return JSON.stringify(value) ?? 'null';
}

async function approvalCommandStorageKey(value: unknown): Promise<string> {
  if (!globalThis.crypto?.subtle || typeof TextEncoder === 'undefined') {
    throw new Error('Secure approval retry storage is unavailable. Refresh the page and try again.');
  }
  const bytes = new TextEncoder().encode(stableJson(value));
  const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes);
  const hex = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${APPROVAL_COMMAND_STORAGE_PREFIX}${hex}`;
}

function newApprovalCommandId(): string {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  if (!globalThis.crypto?.getRandomValues) {
    throw new Error('Secure approval command IDs are unavailable. Refresh the page and try again.');
  }
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

async function approvalCommandIdFor(storageKey: string): Promise<string> {
  const cached = approvalCommandIds.get(storageKey);
  if (cached) return cached;
  let stored: string | null = null;
  try {
    stored = typeof window !== 'undefined' ? window.sessionStorage.getItem(storageKey) : null;
  } catch {
    // The in-memory map still protects retries within this page session.
  }
  if (stored && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(stored)) {
    approvalCommandIds.set(storageKey, stored);
    return stored;
  }
  const commandId = newApprovalCommandId();
  approvalCommandIds.set(storageKey, commandId);
  try {
    if (typeof window !== 'undefined') window.sessionStorage.setItem(storageKey, commandId);
  } catch {
    // Keep the command ID in memory if browser storage is disabled.
  }
  return commandId;
}

function clearApprovalCommand(storageKey: string, projectId: string): void {
  approvalCommandIds.delete(storageKey);
  reviewedApprovalAuthorities.delete(projectId);
  try {
    if (typeof window !== 'undefined') window.sessionStorage.removeItem(storageKey);
  } catch {
    // Clearing the in-memory authority still forces a workspace refresh.
  }
}

const DEFINITIVE_APPROVAL_CONFLICTS = new Set([
  'checkpoint_revision_conflict',
  'checkpoint_evidence_changed',
  'checkpoint_source_changed',
  'checkpoint_idempotency_conflict',
  'checkpoint_reconciliation_needed',
  'checkpoint_command_required',
  'checkpoint_withdrawn',
]);

function isDefinitiveApprovalConflict(error: unknown): boolean {
  return error instanceof ApiProblemError
    && Boolean(error.code && DEFINITIVE_APPROVAL_CONFLICTS.has(error.code));
}

/** Test seam for clearing reviewed authority and replay state between cases. */
export function resetApprovalAuthorityState(): void {
  reviewedApprovalAuthorities.clear();
  approvalCommandIds.clear();
  approvalCommandsInFlight.clear();
}

async function normalizeWorkspace(snapshot: WorkspaceSnapshot): Promise<WorkspaceSnapshot> {
  const assertStillCloud = assertCloudProjectSurface();
  if (!snapshot || typeof snapshot !== 'object' || !isProjectLike((snapshot as Partial<WorkspaceSnapshot>).project)) {
    throw new Error('Workspace payload is invalid or incomplete. The active runtime may not be selected yet.');
  }
  const [
    project,
    creativeConcept,
    entities,
    storyboardFrames,
    timelineFrames,
    comicPages,
    reports,
  ] = await Promise.all([
    normalizeProjectAsync(snapshot.project),
    snapshot.creativeConcept
      ? normalizeCreativeConceptAsync(snapshot.creativeConcept)
      : Promise.resolve(snapshot.creativeConcept),
    Promise.all((snapshot.entities || []).map(normalizeEntityAsync)),
    Promise.all((snapshot.storyboardFrames || []).map(normalizeStoryboardFrameAsync)),
    Promise.all((snapshot.timelineFrames || []).map(normalizeTimelineFrameAsync)),
    // Pages were the one media list that skipped this, so their URLs reached
    // the DOM as bare `/api/projects/...` paths with no runtime base and no
    // access token: every page in a finished 30-page issue rendered as a
    // broken image (live 2026-08-05), while cast, locations and frames — which
    // all go through the same helper — loaded fine.
    Promise.all((snapshot.comicPages || []).map(normalizeComicPageAsync)),
    snapshot.reports
      ? Promise.all(
          Object.entries(snapshot.reports).map(async ([key, value]) => [key, await resolveReportValue(value)] as const)
        ).then((entries) => Object.fromEntries(entries))
      : Promise.resolve(snapshot.reports),
  ]);
  const frameById = new Map(timelineFrames.map((frame) => [frame.id, frame]));
  const beatFrameSets: BeatFrameSet[] = (snapshot.beatFrameSets || []).map((beatSet) => ({
    ...beatSet,
    expectedFrameCount: beatSet.frameIds.length,
    frames: beatSet.frameIds
      .map((frameId) => frameById.get(frameId))
      .filter((frame): frame is TimelineFrame => Boolean(frame)),
  }));
  const normalized: WorkspaceSnapshot = {
    ...snapshot,
    project,
    creativeConcept,
    entities,
    storyboardFrames,
    timelineFrames,
    comicPages,
    beatFrameSets,
    timelineBeatSlots: snapshot.timelineBeatSlots || [],
    messages: (snapshot.messages || []).map(normalizeAgentMessage),
    reports,
  };
  assertStillCloud();
  cacheReviewedApprovalAuthority(normalized);
  return normalized;
}

// ============================================================================
// Projects API
// ============================================================================

export const ProjectsAPI = {
  // GET /api/projects - List all projects
  list: (): Promise<Project[]> =>
    fetchApi('/api/projects'),

  // GET /api/projects/:id - Get project by ID
  get: (id: string): Promise<Project> =>
    fetchApi(`/api/projects/${id}`),

  // POST /api/projects - Create new project
  create: (data: { name: string; description: string }): Promise<Project> =>
    fetchApi('/api/projects', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // PATCH /bridge/projects/:id - Update project (currently: name).
  // Lives on the gateway (not the per-project sidecar) so it works
  // even when the runtime is down for that project. See
  // bridge_update_project in web_gateway.py.
  update: (id: string, data: Partial<Project>): Promise<{ updated: string; patch: Record<string, unknown> }> =>
    fetchApi(`/bridge/projects/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  // DELETE /bridge/projects/:id - Delete project (cascade clean-up).
  delete: (id: string): Promise<void> =>
    fetchApi(`/bridge/projects/${id}`, { method: 'DELETE' }),

  // POST /api/projects/:id/duplicate - Duplicate project
  duplicate: (id: string): Promise<Project> =>
    fetchApi(`/api/projects/${id}/duplicate`, { method: 'POST' }),
};

// `/bridge/.../workspace` and `/api/projects/.../workspace` are two different
// authorities, not two routes to one answer. The gateway reconciles approvals
// against Supabase; the runtime path reads the sidecar's own
// `ui_workspace_state.json`, which lags it. Answering one poll from each is
// therefore not a retry, it is a swap of source mid-session — and it is why the
// progress button flipped between "approve" and the generating wave (live
// 2026-08-21: reported on Outline, seen on later phases too). A gateway blip
// must cost one skipped poll, which leaves the last good state on screen, and
// never a frame of a staler authority's disagreement.
//
// The fallback still exists for the case it was written for: a cold open where
// the gateway has never answered for this project. And a sustained outage may
// still degrade to the runtime rather than freezing forever.
const workspaceGatewayProven = new Set<string>();
const workspaceGatewayFailures = new Map<string, number>();
const WORKSPACE_GATEWAY_FALLBACK_AFTER_FAILURES = 3;

/** Test seam / sign-out reset for the workspace authority latch. */
export function resetWorkspaceSourceTracking(): void {
  workspaceGatewayProven.clear();
  workspaceGatewayFailures.clear();
}

export function workspaceGatewayIsProven(projectId: string): boolean {
  return workspaceGatewayProven.has(projectId);
}

export const WorkspaceAPI = {
  get: async (projectId: string, signal?: AbortSignal): Promise<WorkspaceSnapshot> => {
    if (!apiShareToken) {
      try {
        const pair = await fetchApi<{ workspace: WorkspaceSnapshot; authority: EditAuthoritySnapshot }>(
          `/bridge/projects/${encodeURIComponent(projectId)}/edit-workspace`, { signal });
        if (pair.workspace?.project?.id !== projectId) throw new Error('Edit workspace project mismatch');
        const snapshot = await normalizeWorkspace(pair.workspace);
        observeEditWorkspace(projectId, pair.authority, snapshot.timelineFrames || [], snapshot.dialogueBlocks || []);
        workspaceGatewayProven.add(projectId);
        workspaceGatewayFailures.delete(projectId);
        return snapshot;
      } catch (error) {
        if (isLocalProjectSurfaceError(error)) throw error;
        clearObservedEdits(projectId);
        if (signal?.aborted) throw error;
        // Reads stay available while edit policy is unavailable; the mutation
        // adapter requires paired authority and cannot use this legacy read.
      }
    }
    try {
      // Awaited rather than returned so an incomplete payload counts as a
      // gateway miss here instead of resolving as a proven success.
      const snapshot = await normalizeWorkspace(
        await fetchApi(`/bridge/projects/${projectId}/workspace`, { signal }),
      );
      workspaceGatewayProven.add(projectId);
      workspaceGatewayFailures.delete(projectId);
      return snapshot;
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) throw error;
      if (signal?.aborted) {
        throw error;
      }
      const failures = (workspaceGatewayFailures.get(projectId) ?? 0) + 1;
      workspaceGatewayFailures.set(projectId, failures);
      if (
        workspaceGatewayProven.has(projectId) &&
        failures < WORKSPACE_GATEWAY_FALLBACK_AFTER_FAILURES
      ) {
        throw error;
      }
      return normalizeWorkspace(
        await fetchApi(`/api/projects/${projectId}/workspace`, { signal }),
      );
    }
  },
  diagnostics: (projectId: string): Promise<Record<string, unknown>> =>
    fetchApi(`/api/projects/${projectId}/diagnostics`),
  greenlight: (projectId: string): Promise<Record<string, unknown>> =>
    fetchApi(`/api/projects/${projectId}/greenlight`),
};

// ============================================================================
// Local workflow ledger + integrity observability
// ============================================================================

export const ObservabilityAPI = {
  get: (projectId: string, verifyHashes = false): Promise<import('../types').WorkflowObservabilityReport> =>
    fetchApi(`/api/projects/${projectId}/observability?verify_hashes=${verifyHashes ? 'true' : 'false'}`),

  scan: (projectId: string, verifyHashes = true): Promise<import('../types').WorkflowObservabilityReport> =>
    fetchApi(`/api/projects/${projectId}/observability/scan?verify_hashes=${verifyHashes ? 'true' : 'false'}`, {
      method: 'POST',
    }),
};

// ============================================================================
// Creative Concept API
// ============================================================================

export const CreativeConceptAPI = {
  // GET /api/projects/:id/concept - Get creative concept
  get: (projectId: string): Promise<CreativeConcept> =>
    fetchApi<CreativeConcept>(`/api/projects/${projectId}/concept`).then(normalizeCreativeConceptAsync),

  // POST /api/projects/:id/concept - Set creative concept
  set: (projectId: string, data: {
    sourceText: string;
    mediaStyle: string;
    // projectScope mirrors the primary (first) scope for legacy readers;
    // projectScopes carries the full ordered multi-select.
    projectScope: Project['projectScope'];
    projectScopes?: Project['projectScope'][];
    /** Preferred: total stills target for Story Atom / ensemble (`auto` or int). */
    frameBudget?: number | string;
    /** Legacy: beats × 6 → frameBudget when frameBudget omitted. */
    beatCount?: number | string;
    expandPrompt?: boolean;
    creativityLevel: CreativityLevel;
    visualReferences?: VisualReferenceSeed[];
  }): Promise<CreativeConcept> =>
    fetchApi<CreativeConcept>(`/api/projects/${projectId}/concept`, {
      method: 'POST',
      body: JSON.stringify(data),
    }).then(normalizeCreativeConceptAsync),

  // POST /api/projects/:id/concept/upload - Upload source file
  uploadFile: (projectId: string, file: File): Promise<{ text: string; path: string; isImage?: boolean; imageUrl?: string | null }> => {
    const formData = new FormData();
    formData.append('file', file);
    return fetchApi<{ text: string; path: string; isImage?: boolean; imageUrl?: string | null }>(`/api/projects/${projectId}/concept/upload`, {
      method: 'POST',
      body: formData,
      headers: {}, // Let browser set content-type for FormData
    }).then(async (result) => ({
      ...result,
      imageUrl: await resolveProjectMediaUrl(result.imageUrl || undefined),
    }));
  },
};

// ============================================================================
// Media Style API — the onboarding style, changeable after the fact
// ============================================================================

/** What a style change would do, priced. Mirrors web.media_style_service. */
export interface MediaStyleQuote {
  mediaStyle: string;
  mediaStylePrefix: string;
  /** 'noop' (already active) | 'free' | 'restore' | 'restyle' (paid) */
  mode: 'noop' | 'free' | 'restore' | 'restyle';
  imageCount: number;
  restyleCredits: number;
  clipCount: number;
  branchAvailable: boolean;
  currentMediaStyle: string;
  creditsPerImage: number;
  /** Exact still + dependent-clip hold when the current plan is provable. */
  totalCredits?: number | null;
  clipCredits?: number | null;
  /** Buffered/floored wallet reservation required to enqueue; unused credits refund. */
  requiredHoldCredits?: number | null;
  affordabilityKnown?: boolean;
  affordabilityReason?: string | null;
}

export interface MediaStyleBranch {
  mediaStyle: string;
  createdAt: string;
  stillCount: number;
  clipCount: number;
}

export interface MediaStyleState {
  mediaStyle: string;
  mediaStylePrefix: string;
  renderedStills: number;
  renderedClips: number;
  changeIsFree: boolean;
  branches: MediaStyleBranch[];
}

export interface MediaStyleChangeResult extends MediaStyleQuote {
  archivedBranch?: string;
  restoredBranch?: string;
  restoredCount?: number;
  missingCount?: number;
  needsRestyleJob: boolean;
  /** Style writes happen only after this durable job owns the project fence. */
  mutationPending: boolean;
  targetMediaStyle: string;
  unchanged?: boolean;
  job?: {
    id: string;
    name?: string;
    status?: string;
    progress?: number;
    message?: string;
    targetPhase?: number;
  } | null;
}

export const MediaStyleAPI = {
  get: (projectId: string): Promise<MediaStyleState> =>
    fetchApi<MediaStyleState>(`/api/projects/${projectId}/media-style`),

  quote: (projectId: string, style: string): Promise<MediaStyleQuote> =>
    fetchApi<MediaStyleQuote>(
      `/api/projects/${projectId}/media-style/quote?style=${encodeURIComponent(style)}`,
    ),

  set: (projectId: string, style: string): Promise<MediaStyleChangeResult> =>
    fetchApi<MediaStyleChangeResult>(`/api/projects/${projectId}/media-style`, {
      method: 'POST',
      body: JSON.stringify({ mediaStyle: style }),
    }),
};

export const ContextReviewAPI = {
  saveIdea: (projectId: string, sourceText: string, visualReferences?: VisualReferenceSeed[]): Promise<WorkspaceSnapshot> =>
    fetchApi<WorkspaceSnapshot>(`/api/projects/${projectId}/context-review/idea`, {
      method: 'PUT',
      body: JSON.stringify({ sourceText, visualReferences }),
    }).then(normalizeWorkspace),
};

// ============================================================================
// Skeleton Plan API
// ============================================================================

export const SkeletonAPI = {
  // GET /api/projects/:id/skeleton - Get creative outline plan
  get: (projectId: string): Promise<SkeletonPlan> =>
    fetchApi(`/api/projects/${projectId}/skeleton`),

  // POST /api/projects/:id/skeleton/generate - Generate skeleton from concept
  generate: (projectId: string): Promise<{ jobId: string; status: string; message: string }> =>
    fetchApi(`/api/projects/${projectId}/skeleton/generate`, { method: 'POST' }),

  // POST /api/projects/:id/skeleton/approve - Approve skeleton
  approve: (projectId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/skeleton/approve`, { method: 'POST' }),

  // POST /api/projects/:id/skeleton/edit-request - Request edits
  requestEdit: (projectId: string, feedback: string): Promise<SkeletonPlan> =>
    fetchApi(`/api/projects/${projectId}/skeleton/edit-request`, {
      method: 'POST',
      body: JSON.stringify({ feedback }),
    }),

  // PUT /api/projects/:id/skeleton/scenes/:sceneId - Update scene
  updateScene: (projectId: string, sceneId: string, data: {
    description?: string;
    location?: string;
    characters?: string[];
  }): Promise<SkeletonPlan> =>
    fetchApi(`/api/projects/${projectId}/skeleton/scenes/${sceneId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
};

export type MediaSpendStage = 'references' | 'frames' | 'clips' | 'pages';

export interface MediaSpendPlan {
  schemaVersion: number;
  projectId: string;
  stage: MediaSpendStage;
  authoringHash: string;
  expectedItems: string[];
  provider: string;
  model: string;
  unitMaxUsd: number;
  estimatedMaxUsd: number;
  planHash: string;
  currency: 'USD';
}

/** Paid media stages started by a human gate click. */
export const PAID_STAGES_BY_GATE: Readonly<
  Partial<Record<'skeleton' | 'entity_review' | 'script' | 'timeline', readonly MediaSpendStage[]>>
> = {
  // The entity gate (reference-upload window) is the click that starts
  // reference rendering for whatever the user did not upload; outline
  // approval only runs the LLM spatial build.
  entity_review: ['references'],
  script: ['frames'],
  // Timeline spawns clips and/or pages; inactive scopes return plan:null.
  timeline: ['clips', 'pages'],
};

/**
 * Worker job keys that spend provider budget when retried.
 *
 * A job does not map to ONE stage: video_generation renders clips for a film,
 * pages for a comic, and both for a comic+trailer mix. Listing every stage the
 * job might render is safe because the server answers `plan: null` for a stage
 * the active scopes do not render, and `authorizeStage` treats that as a no-op
 * — the same shape as PAID_STAGES_BY_GATE.timeline above.
 */
export const PAID_STAGES_BY_WORKER: Readonly<Partial<Record<string, readonly MediaSpendStage[]>>> = {
  reference_build: ['references'],
  frame_generation: ['frames'],
  video_generation: ['clips', 'pages'],
};

function dispatchEconomyRefresh(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new Event('morpheus:economy-refresh'));
  window.dispatchEvent(new Event('morpheus:pipeline-refresh'));
}

export const MediaSpendAPI = {
  // plan is null (spendRequired false) when the stage has nothing payable,
  // e.g. the clips stage on a comic-only project that renders no video.
  getPlan: (
    projectId: string,
    stage: MediaSpendStage,
  ): Promise<{ plan: MediaSpendPlan | null; spendRequired?: boolean }> =>
    fetchApi(`/api/projects/${projectId}/media-spend-plans/${stage}`),

  authorize: (projectId: string, plan: MediaSpendPlan): Promise<unknown> =>
    fetchApi(`/api/projects/${projectId}/media-spend-authorizations`, {
      method: 'POST',
      body: JSON.stringify({
        stage: plan.stage,
        planHash: plan.planHash,
        // Ceiling matches the step-approval model: authorize the plan max.
        // Server gate vouchers may raise a Stage-2 buffer on /approve.
        maxUsd: plan.estimatedMaxUsd,
      }),
    }),

  /** Authorize the current plan for a stage if payable (no-op when plan is null). */
  authorizeStage: async (projectId: string, stage: MediaSpendStage): Promise<boolean> => {
    const { plan } = await MediaSpendAPI.getPlan(projectId, stage);
    if (!plan) return false;
    await MediaSpendAPI.authorize(projectId, plan);
    dispatchEconomyRefresh();
    return true;
  },
};

export interface ProductionRun {
  user_id?: string;
  run_id: string;
  version: number;
  status: 'pending_preparation' | 'ready' | 'closed';
  context_reference: Record<string, string>;
  context: {
    format: 'ms.director_runtime/v1'; mode: 'ms.director'; project_id: string;
    authoring_revision: string; revision_stamp: Record<string, string>;
    refs: Record<string, unknown>; prerequisites: string[];
  };
}

export interface ProductionVideoDecision {
  format: 'ms.video-tools/2.0.0';
  selection: { route_id: string; request_profile_id: string;
    visual_input_mode: 'single_frame' | 'reference_set' | 'storyboard' | 'video_source' | 'editorial';
    board_artifact_id: string | null; visual_guidance: string };
  envelope: { schema_version: string; agent_role: 'video_director'; context_id: string; status: 'ready';
    result: Record<string, unknown> & { clip_id: string; decision_summary: string };
    missing_ids: string[]; errors: unknown[]; decision_summary: string };
}

export interface ProductionBootstrap {
  authoring_revision: string;
  scenes: { scene_id: string; title: string; scope: string | null }[];
  scopes: string[];
  prerequisites: string[];
  tariff_revision?: string;
  capability_revision?: string;
  desired_frame_count?: number | null;
}

export interface ProductionDiagnostic {
  job_id: string; message: string; error_type?: string; reference?: Record<string, string>;
  reason?: string;
  stage?: string;
  repairability?: 'machine_repairable' | 'human_input_required' | 'capability_blocked';
  repair_causes?: string[];
  replacement?: { attempt_id: string; stage: 'prepare' | 'frames' | 'clips'; failure_kind?: 'provider_storage_limit' | 'provider_response_unavailable' };
  resolution?: { action: 'operator_attention' }
    | { action: 'resume_saved_work'; stage: 'frames' | 'clips'; attempt_ids: string[] }
    | { action: 'resume_authorized_replacement'; stage: 'prepare' | 'frames' | 'clips' }
    | { action: 'resume_authorized_look_repair'; stage: 'prepare' }
    | { action: 'resume_authorized_coverage_repair'; stage: 'prepare' }
    | { action: 'resume_verified_frame_context'; stage: 'frames' };
}

export interface ProductionExecution {
  automatic: boolean;
  stage: 'prepare' | 'frames' | 'clips';
  status: 'preparing' | 'queued' | 'generating' | 'examining' | 'repairing' | 'recovering' | 'directing' | 'assembling' | 'continuing' | 'completed' | 'stopped' | 'blocked';
  message: string;
  requires_user_action: boolean;
  lanes: Record<'frames' | 'clips', { accepted: number; total: number; next_target: string | null }>;
}

export interface ProductionApprovalAuthority {
  revision: number;
  command_id: string;
  required_gate: string;
  source_assets: Array<Record<string, unknown>>;
}

/** All mutations require an explicit owner action; reads never start work. */
export const ProductionRunsAPI = {
  mode: (projectId: string): Promise<{ enabled: boolean }> => fetchApi(`/api/projects/${projectId}/production-mode`),
  bootstrap: (projectId: string): Promise<ProductionBootstrap> =>
    fetchApi(`/api/projects/${projectId}/production-runs/bootstrap`),
  current: (projectId: string): Promise<{ enabled: boolean; run: ProductionRun | null }> =>
    fetchApi(`/api/projects/${projectId}/production-runs/current`),
  create: (projectId: string, value: {
    mode: 'ms.director'; director_contract_version?: 'storyatom.director_semantics/v2'; run_id: string; authoring_revision: string;
    refs?: Record<string, unknown>;
    authorize_clip_timing?: boolean; scope: string;
  }): Promise<ProductionRun> => fetchApi(`/api/projects/${projectId}/production-runs`, {
    method: 'POST', body: JSON.stringify(value),
  }),
  get: (projectId: string, runId: string, summaryOnly = false): Promise<{
    run: ProductionRun; budget: Record<string, unknown>; diagnostic?: ProductionDiagnostic | null;
    latest_job?: { id: string; job_key: string; status: string; run_id: string } | null;
    next_stage?: 'frames' | 'clips' | null;
    video_pending?: boolean;
    execution?: ProductionExecution;
  }> => fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(runId)}${summaryOnly ? "?summary_only=true" : ""}`),
  generatedMediaPreview: (projectId: string, runId: string, generatedMediaId: string): Promise<{ preview_url: string }> =>
    fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(runId)}/generated-media/${encodeURIComponent(generatedMediaId)}/preview`),
  attach: (projectId: string, runId: string, expectedVersion: number, refs: Record<string, unknown>): Promise<ProductionRun> =>
    fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(runId)}/artifacts`, {
      method: 'POST', body: JSON.stringify({ expected_version: expectedVersion, refs }),
    }),
  close: (projectId: string, run: ProductionRun, reason: string): Promise<ProductionRun> =>
    fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(run.run_id)}/close`, {
      method: 'POST', body: JSON.stringify({ expected_version: run.version, reason }),
    }),
  approveStage: (projectId: string, run: ProductionRun, stage: 'prepare' | 'frames' | 'clips',
    approvalAuthority?: ProductionApprovalAuthority): Promise<Record<string, unknown>> => {
    assertCloudProjectSurface();
    if (!approvalAuthority) return Promise.reject(new Error('Review and approve this checkpoint before continuing production.'));
    let owner = run.user_id || '';
    if (!owner && apiAccessToken) {
      try { owner = String(JSON.parse(atob(apiAccessToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub || ''); }
      catch { /* only used as a retry namespace; server verifies the actor */ }
    }
    return publishNativeStage(owner, projectId, { runId: run.run_id, stage, authorize: true,
      expected_version: run.version, authoring_revision: run.context.authoring_revision, approvalAuthority }, (intent, headers) => {
      const { runId, ...body } = intent;
      return fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(String(runId))}/stages`, {
        method: 'POST', headers, body: JSON.stringify(body),
      });
    });
  },
  authorizeReplacement: (projectId: string, run: ProductionRun, attemptId: string, reason: string,
    failureKind?: 'provider_storage_limit' | 'provider_response_unavailable'): Promise<Record<string, unknown>> =>
    fetchApi(`/api/projects/${projectId}/production-runs/${encodeURIComponent(run.run_id)}/replacements`, {
      method: 'POST', body: JSON.stringify({ expected_version: run.version, attempt_id: attemptId,
        reason, acknowledge_uncertain_charge: true, ...(failureKind ? { failure_kind: failureKind } : {}) }),
    }),
  /**
   * Start or continue sequential Director production from canonical project
   * state. No client BudgetPlan and no confirmation form: the Progress Approve
   * click is the only owner action.
   */
  startFromProject: async (projectId: string, preferred: 'frames' | 'clips' = 'frames',
    approvalAuthority?: ProductionApprovalAuthority): Promise<ProductionRun | Record<string, unknown>> => {
    const current = await ProductionRunsAPI.current(projectId);
    if (current.run) {
      const full = await ProductionRunsAPI.get(projectId, current.run.run_id);
      if (full.diagnostic?.replacement) {
        throw new Error('Review and authorize the replacement before resuming production. The original charge remains uncertain.');
      }
      const resolution = full.diagnostic?.resolution;
      if (resolution && (resolution.action === 'resume_saved_work' || resolution.action === 'resume_authorized_replacement'
          || resolution.action === 'resume_authorized_look_repair' || resolution.action === 'resume_authorized_coverage_repair'
          || resolution.action === 'resume_verified_frame_context')
          && 'stage' in resolution) {
        return approvalAuthority
          ? ProductionRunsAPI.approveStage(projectId, full.run, resolution.stage, approvalAuthority)
          : ProductionRunsAPI.approveStage(projectId, full.run, resolution.stage);
      }
      if (full.diagnostic) {
        throw new Error(full.diagnostic.message);
      }
      const stage = full.run.status === 'pending_preparation' ? 'prepare' : (full.next_stage || preferred);
      return approvalAuthority
        ? ProductionRunsAPI.approveStage(projectId, full.run, stage, approvalAuthority)
        : ProductionRunsAPI.approveStage(projectId, full.run, stage);
    }
    const bootstrap = await ProductionRunsAPI.bootstrap(projectId);
    if (bootstrap.prerequisites?.length) {
      throw new Error('Production prerequisites: ' + bootstrap.prerequisites.join(', '));
    }
    const scope = bootstrap.scopes[0];
    if (!scope) throw new Error('Authored scenes are required before sequential production');
    const run = await ProductionRunsAPI.create(projectId, {
      mode: 'ms.director', director_contract_version: 'storyatom.director_semantics/v2', run_id: crypto.randomUUID(),
      authoring_revision: bootstrap.authoring_revision, scope,
    });
    // The same owner click authorizes the first durable stage. If dispatch
    // fails, the saved run remains the retry target on the next click.
    const initialStage = run.status === 'pending_preparation' ? 'prepare' : preferred;
    return approvalAuthority
      ? ProductionRunsAPI.approveStage(projectId, run, initialStage, approvalAuthority)
      : ProductionRunsAPI.approveStage(projectId, run, initialStage);
  },
};

export const WorkflowAPI = {
  /**
   * Approve a human gate. That click *is* the spend approval for the paid
   * media the step starts: the server writes a gate voucher + plan auth,
   * places wallet holds when the job is spawned, and ProjectSpendTracker
   * stacks settled/held charges on the "cr used" control.
   *
   * Client no longer shows a confirmation modal. Script/timeline Approve
   * starts sequential Director production when that runtime is enabled.
   */
  approve: async (projectId: string, gate: 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video'): Promise<WorkspaceSnapshot> => {
    assertCloudProjectSurface();
    // Capture the exact snapshot the user reviewed before any await. In
    // particular, a mode probe or retry never refreshes and silently rebases
    // this click onto newer evidence.
    const nativeCandidate = gate === 'script' || gate === 'timeline';
    const pendingNativeRecovery = nativeCandidate
      ? loadNativeApprovalRecovery(projectId, String(gate).toLowerCase())
      : null;
    const context = pendingNativeRecovery?.context || reviewedApprovalContext(projectId, gate);
    const mode = pendingNativeRecovery
      ? { enabled: true }
      : nativeCandidate
        ? await ProductionRunsAPI.mode(projectId)
        : { enabled: false };
    if (nativeCandidate && mode.enabled) {
      let result: {
        workspace: WorkspaceSnapshot;
        replayed: boolean;
        admission: ProductionApprovalAuthority;
      };
      try {
        result = await sendApprovalCommand(
          projectId,
          'approve',
          context,
          undefined,
          async (body) => {
            // Persist the reviewed context before the network call. If this
            // command or the next stage RPC loses its acknowledgement, the
            // next click repeats this same payload and admission.
            saveNativeApprovalRecovery(projectId, context, body.commandId);
            const response = await fetchApi<{
              command: Record<string, unknown> & {
                admission?: ProductionApprovalAuthority;
                dispatchCurrent?: boolean;
              };
              workspace: WorkspaceSnapshot;
              replayed: boolean;
            }>(`/api/projects/${projectId}/approval-command`, {
              method: 'POST',
              headers: { 'Idempotency-Key': body.commandId },
              body: JSON.stringify(body),
            });
            if (response.command?.dispatchCurrent === false) {
              throw new ApiProblemError({
                status: 409,
                code: 'checkpoint_withdrawn',
                detail: 'This approval was withdrawn. Refresh the project and review the current checkpoint before continuing.',
              });
            }
            const admission = response.command?.admission;
            if (!admission || admission.command_id !== body.commandId
                || !Number.isInteger(admission.revision)
                || !Array.isArray(admission.source_assets)
                || !admission.required_gate) {
              throw new Error('The approval was recorded, but its native production admission is unavailable. Retry this exact approval.');
            }
            return {
              workspace: await normalizeWorkspace(response.workspace),
              replayed: response.replayed === true,
              admission,
            };
          },
          pendingNativeRecovery?.commandId,
        );
      } catch (error) {
        if (isDefinitiveApprovalConflict(error)) {
          clearNativeApprovalRecovery(projectId, context.gate);
        }
        throw error;
      }
      // Replaying this exact command passes the same admission into the
      // durable stage RPC, which can recover its existing queue/outbox work
      // after a lost acknowledgement without minting another command.
      try {
        await ProductionRunsAPI.startFromProject(
          projectId,
          gate === 'timeline' ? 'clips' : 'frames',
          result.admission,
        );
      } catch (error) {
        if (isDefinitiveApprovalConflict(error)) {
          clearNativeApprovalRecovery(projectId, context.gate);
        }
        throw error;
      }
      const snapshot = await WorkspaceAPI.get(projectId);
      clearNativeApprovalRecovery(projectId, context.gate);
      dispatchEconomyRefresh();
      return snapshot;
    }

    const result = await sendApprovalCommand(projectId, 'approve', context, undefined, async (body) => {
      const response = await fetchApi<WorkspaceSnapshot & { approvalCommandReplayed?: boolean }>(
        `/api/projects/${projectId}/approve`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': body.commandId },
          body: JSON.stringify(body),
        },
      );
      return {
        workspace: await normalizeWorkspace(response),
        replayed: response.approvalCommandReplayed === true,
      };
    });
    dispatchEconomyRefresh();
    return result.workspace;
  },

  // I2 fix: /request-changes now returns the full workspace snapshot
  // (parity with /approve). Callers can drop the follow-up
  // `API.workspace.get()` round-trip and hydrateWorkspace() with the
  // returned snapshot directly. The legacy `changeRequests` list lives
  // at `snapshot.workflow?.changeRequests`.
  requestChanges: async (projectId: string, gate: 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video', feedback: string): Promise<WorkspaceSnapshot> => {
    assertCloudProjectSurface();
    const context = reviewedApprovalContext(projectId, gate);
    const result = await sendApprovalCommand(projectId, 'request_changes', context, feedback, async (body) => {
      const response = await fetchApi<WorkspaceSnapshot>(`/api/projects/${projectId}/request-changes`, {
        method: 'POST',
        headers: { 'Idempotency-Key': body.commandId },
        body: JSON.stringify(body),
      });
      return { workspace: await normalizeWorkspace(response), replayed: false };
    });
    return result.workspace;
  },
};

interface ApprovalCommandBody extends ReviewedApprovalContext {
  commandId: string;
  feedback?: string;
}

async function sendApprovalCommand<T>(
  projectId: string,
  action: 'approve' | 'request_changes',
  context: ReviewedApprovalContext,
  feedback: string | undefined,
  send: (body: ApprovalCommandBody) => Promise<T>,
  commandIdOverride?: string,
): Promise<T> {
  const identity = {
    action,
    projectId,
    gate: context.gate,
    expectedApprovalRevision: context.expectedApprovalRevision,
    reviewBinding: context.reviewBinding,
    ...(feedback !== undefined ? { feedback } : {}),
  };
  const storageKey = await approvalCommandStorageKey(identity);
  const pending = approvalCommandsInFlight.get(storageKey) as Promise<T> | undefined;
  if (pending) return pending;
  if (commandIdOverride) approvalCommandIds.set(storageKey, commandIdOverride);

  const work = (async () => {
    const commandId = await approvalCommandIdFor(storageKey);
    const body: ApprovalCommandBody = {
      ...context,
      commandId,
      ...(feedback !== undefined ? { feedback } : {}),
    };
    try {
      return await send(body);
    } catch (error) {
      if (error instanceof ApiProblemError && error.code
          && DEFINITIVE_APPROVAL_CONFLICTS.has(error.code)) {
        clearApprovalCommand(storageKey, projectId);
      }
      throw error;
    } finally {
      approvalCommandsInFlight.delete(storageKey);
    }
  })();
  approvalCommandsInFlight.set(storageKey, work);
  return work;
}

// ============================================================================
// Entities API (Cast, Locations, Props)
// ============================================================================

/** Outcome of applying one uploaded image to one additional entity state. */
export interface AppliedStateResult {
  stateTag: string;
  applied: boolean;
  label?: string;
  path?: string;
  imageUrl?: string;
  /** Filename the state's previous image was versioned aside to, if any. */
  replaced?: string;
  error?: string;
}

export interface EntityUploadResult {
  imageUrl: string;
  cancelledJobs?: string[];
  /** Present only when applyStateTags was sent. */
  appliedStates?: AppliedStateResult[];
  appliedStateCount?: number;
  failedStates?: AppliedStateResult[];
}

export const EntitiesAPI = {
  // GET /api/projects/:id/entities - List all entities
  //
  // We return through the async normalizer so thumbnail URLs get
  // resolved to Supabase signed + transformed CDN URLs up front. If we
  // returned the sync-normalized value, components would momentarily
  // render against /api/projects/:id/thumbnail/... which re-hits the
  // web pod for every tile.
  list: async (projectId: string): Promise<Entity[]> =>
    Promise.all((await fetchApi<Entity[]>(`/api/projects/${projectId}/entities`)).map(normalizeEntityAsync)),

  // GET /api/projects/:id/entities/:entityId - Get entity
  get: async (projectId: string, entityId: string): Promise<Entity> =>
    normalizeEntityAsync(await fetchApi<Entity>(`/api/projects/${projectId}/entities/${entityId}`)),

  // POST /api/projects/:id/entities - Create entity
  create: (projectId: string, data: Omit<Entity, 'id' | 'status'>): Promise<Entity> =>
    fetchApi<Entity>(`/api/projects/${projectId}/entities`, {
      method: 'POST',
      body: JSON.stringify(data),
    }).then(normalizeEntityAsync),

  // PUT /api/projects/:id/entities/:entityId - Update entity
  update: (projectId: string, entityId: string, data: Partial<Entity>): Promise<Entity> =>
    fetchApi<Entity>(`/api/projects/${projectId}/entities/${entityId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }).then(normalizeEntityAsync),

  // DELETE /api/projects/:id/entities/:entityId - Delete entity
  delete: (projectId: string, entityId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/entities/${entityId}`, { method: 'DELETE' }),

  // POST /api/projects/:id/entities/:entityId/upload - Upload entity image.
  // Pass stateTag ("state_id" or "age_id:state_id") to target one specific
  // entity state instead of the base reference — the server writes the file
  // to that state's canonical variant path so reference generation skips it.
  //
  // applyStateTags occupies additional states with the SAME image, so one
  // photograph can fill a whole age branch in a single action. Cast and prop
  // only. The response names every target and its outcome; a state that could
  // not be written comes back under failedStates rather than failing the call,
  // because the primary upload has already landed by then.
  uploadImage: (
    projectId: string,
    entityId: string,
    file: File,
    label?: string,
    stateTag?: string,
    applyStateTags?: string[],
  ): Promise<EntityUploadResult> => {
    const formData = new FormData();
    formData.append('image', file);
    if (label?.trim()) {
      formData.append('label', label.trim());
    }
    if (stateTag?.trim()) {
      formData.append('state_tag', stateTag.trim());
    }
    const fanOut = (applyStateTags || []).map((tag) => tag.trim()).filter(Boolean);
    if (fanOut.length > 0) {
      formData.append('apply_state_tags', JSON.stringify(fanOut));
    }
    return fetchApi<EntityUploadResult>(`/api/projects/${projectId}/entities/${entityId}/upload`, {
      method: 'POST',
      body: formData,
      headers: {},
    }).then((result) => ({ ...result, imageUrl: normalizeAssetUrl(result.imageUrl) || result.imageUrl }));
  },

  // POST /api/projects/:id/entities/:entityId/generate - Generate AI image
  generateImage: (projectId: string, entityId: string): Promise<{ imageUrl: string }> =>
    fetchApi(`/api/projects/${projectId}/entities/${entityId}/generate`, { method: 'POST' }),

  // POST /api/projects/:id/entities/generate-all - Generate all entity images
  generateAll: (projectId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/entities/generate-all`, { method: 'POST' }),

  /** Unoccupy a base or state plate. The story node stays. */
  clearImage: (
    projectId: string,
    entityId: string,
    stateTag?: string,
  ): Promise<{ ok: boolean; cid?: string; cleared?: string | null }> => {
    const query = stateTag?.trim()
      ? `?state_tag=${encodeURIComponent(stateTag.trim())}`
      : '';
    return fetchApi(`/api/projects/${projectId}/entities/${entityId}/reference${query}`, {
      method: 'DELETE',
    });
  },
};

export const GraphAPI = {
  getNode: (projectId: string, nodeType: 'cast' | 'location' | 'prop' | 'scene' | 'frame' | 'cast_frame_state' | 'prop_frame_state' | 'location_frame_state', nodeId: string): Promise<Record<string, unknown>> =>
    fetchApi(`/api/projects/${projectId}/graph/${nodeType}/${nodeId}`),

  updateNode: (projectId: string, nodeType: 'cast' | 'location' | 'prop' | 'scene' | 'frame' | 'cast_frame_state' | 'prop_frame_state' | 'location_frame_state', nodeId: string, updates: Record<string, unknown>): Promise<WorkspaceSnapshot> =>
    fetchApi<WorkspaceSnapshot>(`/api/projects/${projectId}/graph/${nodeType}/${nodeId}`, {
      method: 'PATCH',
      body: JSON.stringify({ updates }),
    }).then(normalizeWorkspace),

  getFrameContext: (projectId: string, frameId: string): Promise<FrameContext> =>
    fetchApi(`/api/projects/${projectId}/graph/frame/${frameId}/context`),
};

// ============================================================================
// Frame-review compatibility API
// ============================================================================

export const StoryboardAPI = {
  // GET /api/projects/:id/storyboard - Get frame-review records
  //
  // Async normalizer resolves thumbnail URLs through the Supabase CDN
  // signed-URL path so the browser never hits /api/projects/:id/thumbnail
  // (which would require the file on the web pod's local disk).
  get: async (projectId: string): Promise<StoryboardFrame[]> =>
    Promise.all((await fetchApi<StoryboardFrame[]>(`/api/projects/${projectId}/storyboard`)).map(normalizeStoryboardFrameAsync)),

  // POST /api/projects/:id/storyboard/generate - Ensure frame-review records exist
  generate: (projectId: string): Promise<StoryboardFrame[]> =>
    fetchApi<StoryboardFrame[]>(`/api/projects/${projectId}/storyboard/generate`, { method: 'POST' })
      .then((frames) => Promise.all(frames.map(normalizeStoryboardFrameAsync))),

  // POST /api/projects/:id/storyboard/approve - Approve reference assets and continue
  approve: (projectId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/storyboard/approve`, { method: 'POST' }),

  // PUT /api/projects/:id/storyboard/:frameId - Update frame
  updateFrame: (projectId: string, frameId: string, data: {
    description?: string;
    shotType?: string;
  }): Promise<StoryboardFrame> =>
    fetchApi<StoryboardFrame>(`/api/projects/${projectId}/storyboard/${frameId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }).then(normalizeStoryboardFrameAsync),

  // POST /api/projects/:id/storyboard/:frameId/regenerate - Regenerate frame
  regenerateFrame: (projectId: string, frameId: string): Promise<StoryboardFrame> =>
    fetchApi<StoryboardFrame>(`/api/projects/${projectId}/storyboard/${frameId}/regenerate`, { method: 'POST' }).then(normalizeStoryboardFrameAsync),

  // POST /api/projects/:id/storyboard/:frameId/upload - Upload custom frame reference
  uploadFrame: (projectId: string, frameId: string, file: File): Promise<{ imageUrl: string }> => {
    const formData = new FormData();
    formData.append('image', file);
    return publishObservedHumanEdit<{ imageUrl: string }>(projectId, 'upload', { frameId, filename: file.name },
      `/api/projects/${projectId}/storyboard/${frameId}/upload`, {
      method: 'POST',
      body: formData,
      headers: {},
    }, file).then((result) => ({ imageUrl: normalizeAssetUrl(result.imageUrl) || result.imageUrl }));
  },

  // Frames tab export style 1: every frame image plus a .txt of its prompt.
  downloadImagesZipUrl: (projectId: string): string =>
    normalizeAssetUrl(`/api/projects/${projectId}/storyboard/images.zip`) || `/api/projects/${projectId}/storyboard/images.zip`,
  downloadImagesZip: (projectId: string): Promise<{ blob: Blob; filename?: string }> =>
    fetchApiBlob(`/api/projects/${projectId}/storyboard/images.zip`),

  // Frames tab export style 2: paged storyboard, six frames per sheet.
  downloadStoryboardPdfUrl: (projectId: string): string =>
    normalizeAssetUrl(`/api/projects/${projectId}/storyboard/storyboard.pdf`) || `/api/projects/${projectId}/storyboard/storyboard.pdf`,
  downloadStoryboardPdf: (projectId: string): Promise<{ blob: Blob; filename?: string }> =>
    fetchApiBlob(`/api/projects/${projectId}/storyboard/storyboard.pdf`),
};

// ============================================================================
// Timeline API
// ============================================================================

export function publishObservedHumanEdit<T>(projectId: string, operation: string,
  payload: Record<string, unknown>, endpoint: string, options: ApiRequestInit,
  file?: File, observation?: EditObservation): Promise<T> {
  assertCloudProjectSurface(endpoint);
  return publishObservedEdit(projectId, operation, payload, headers => {
    const merged = new Headers(options.headers);
    Object.entries(headers).forEach(([key, value]) => merged.set(key, value));
    return fetchApi<T>(endpoint, { ...options, headers: merged });
  }, file, observation);
}

export interface TimelineEditFields {
  duration?: number; prompt?: string; dialogueId?: string; trimStart?: number; trimEnd?: number;
}

export const TimelineAPI = {
  // GET /api/projects/:id/timeline - Get timeline frames
  //
  // Timeline frames are the hottest thumbnail surface — 100+ tiles on
  // screen at once. Always route through the async normalizer so every
  // tile's thumbnail URL is a Supabase CDN signed URL with the WebP
  // transform baked in. Avoids 100+ requests to /api/projects/.../thumbnail
  // that would otherwise pin the web pod's event loop.
  getFrames: async (projectId: string): Promise<TimelineFrame[]> =>
    Promise.all((await fetchApi<TimelineFrame[]>(`/api/projects/${projectId}/timeline`)).map(normalizeTimelineFrameAsync)),

  // GET /api/projects/:id/timeline/dialogue - Get dialogue blocks
  getDialogue: (projectId: string): Promise<DialogueBlock[]> =>
    fetchApi(`/api/projects/${projectId}/timeline/dialogue`),

  // POST /api/projects/:id/timeline/generate - Generate timeline frames
  generate: (projectId: string): Promise<TimelineFrame[]> =>
    fetchApi<TimelineFrame[]>(`/api/projects/${projectId}/timeline/generate`, { method: 'POST' })
      .then((frames) => Promise.all(frames.map(normalizeTimelineFrameAsync))),

  // POST /api/projects/:id/timeline/approve - Approve timeline
  approve: (projectId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/timeline/approve`, { method: 'POST' }),

  selectHeroFrame: (projectId: string, beatId: string, frameId: string, observation?: EditObservation): Promise<BeatFrameSet> =>
    publishObservedHumanEdit<BeatFrameSet>(projectId, 'hero', { beatId, frameId },
      `/api/projects/${projectId}/timeline/beats/${encodeURIComponent(beatId)}/hero-frame`, {
      method: 'PUT',
      body: JSON.stringify({ frameId }),
    }, undefined, observation),

  // PUT /api/projects/:id/timeline/:frameId - Update frame
  updateFrame: (projectId: string, frameId: string, data: TimelineEditFields): Promise<TimelineFrame> =>
    publishObservedHumanEdit<TimelineFrame>(projectId, 'frame', { frameId, ...data }, `/api/projects/${projectId}/timeline/${frameId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }).then(normalizeTimelineFrameAsync),

  updateFrames: (projectId: string, frames: Array<TimelineEditFields & { frameId: string }>,
    observation?: EditObservation): Promise<TimelineFrame[]> =>
    publishObservedHumanEdit<TimelineFrame[]>(projectId, 'frame_batch', { frames },
      `/api/projects/${projectId}/timeline/frames/batch`, { method: 'PUT', body: JSON.stringify({ frames }) },
      undefined, observation).then(frames => Promise.all(frames.map(normalizeTimelineFrameAsync))),

  // POST /api/projects/:id/timeline/:frameId/upload - Upload custom frame image
  uploadFrame: (projectId: string, frameId: string, file: File): Promise<{ imageUrl: string }> => {
    const formData = new FormData();
    formData.append('image', file);
    return publishObservedHumanEdit<{ imageUrl: string }>(projectId, 'upload', { frameId, filename: file.name },
      `/api/projects/${projectId}/timeline/${frameId}/upload`, {
      method: 'POST',
      body: formData,
    }, file).then((result) => ({ imageUrl: normalizeAssetUrl(result.imageUrl) || result.imageUrl }));
  },

  // POST /api/projects/:id/timeline/:frameId/regenerate - Regenerate frame
  regenerateFrame: (projectId: string, frameId: string): Promise<TimelineFrame> =>
    fetchApi<TimelineFrame>(`/api/projects/${projectId}/timeline/${frameId}/regenerate`, { method: 'POST' }).then(normalizeTimelineFrameAsync),

  // POST /api/projects/:id/timeline/:frameId/edit - Edit frame image via nano-banana
  editFrame: (projectId: string, frameId: string, prompt: string): Promise<TimelineFrame> =>
    fetchApi<TimelineFrame>(`/api/projects/${projectId}/timeline/${frameId}/edit`, {
      method: 'POST',
      body: JSON.stringify({ prompt }),
    }).then(normalizeTimelineFrameAsync),

  // DELETE /api/projects/:id/timeline/:frameId - Remove frame
  removeFrame: (projectId: string, frameId: string): Promise<void> =>
    publishObservedHumanEdit(projectId, 'remove', { frameId }, `/api/projects/${projectId}/timeline/${frameId}`, { method: 'DELETE' }),

  // POST /api/projects/:id/timeline/:frameId/expand - Expand frame
  expandFrame: (projectId: string, frameId: string, direction: 'before' | 'after'): Promise<TimelineFrame[]> =>
    publishObservedHumanEdit<TimelineFrame[]>(projectId, 'expand', { frameId, direction }, `/api/projects/${projectId}/timeline/${frameId}/expand`, {
      method: 'POST',
      body: JSON.stringify({ direction }),
    }).then((frames) => Promise.all(frames.map(normalizeTimelineFrameAsync))),

  // PUT /api/projects/:id/timeline/dialogue/:dialogueId - Update dialogue
  updateDialogue: (projectId: string, dialogueId: string, data: {
    text?: string;
    character?: string;
    startFrame?: number;
    endFrame?: number;
    duration?: number;
  }): Promise<DialogueBlock> =>
    publishObservedHumanEdit(projectId, 'dialogue', { dialogueId, ...data }, `/api/projects/${projectId}/timeline/dialogue/${dialogueId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
};

// ============================================================================
// Video API
// ============================================================================

export const VideoAPI = {
  // POST /api/projects/:id/video/generate - Generate video from timeline
  generate: (projectId: string, options: {
    resolution?: '720p' | '1080p' | '4K';
    fps?: number;
    format?: 'mp4' | 'webm';
  } = {}): Promise<{ jobId: string }> =>
    fetchApi(`/api/projects/${projectId}/video/generate`, {
      method: 'POST',
      body: JSON.stringify(options),
    }),

  downloadClipsZipUrl: (projectId: string): string =>
    normalizeAssetUrl(`/api/projects/${projectId}/video/clips.zip`) || `/api/projects/${projectId}/video/clips.zip`,
  downloadClipsZip: (projectId: string): Promise<{ blob: Blob; filename?: string }> =>
    fetchApiBlob(`/api/projects/${projectId}/video/clips.zip`),
  downloadExportUrl: (projectId: string, scope?: string): string => {
    const query = scope ? `?scope=${encodeURIComponent(scope)}` : '';
    return (
      normalizeAssetUrl(`/api/projects/${projectId}/video/export.mp4${query}`)
      || `/api/projects/${projectId}/video/export.mp4${query}`
    );
  },

  // GET /api/video/jobs/:jobId/status - Get generation status
  getJobStatus: (jobId: string): Promise<{
    status: 'pending' | 'processing' | 'completed' | 'failed';
    progress: number;
    url?: string;
    error?: string;
  }> =>
    fetchApi(`/api/video/jobs/${jobId}/status`),
};

// ============================================================================
// Output API — Stage 6 deliverables per active scope
// ============================================================================

export const OutputAPI = {
  // GET /api/projects/:id/output - List available deliverables per scope
  // (final video, clips/images zips, comic pages zip + PDF). Item URLs are
  // normalized so file-backed deliverables resolve like other project media.
  get: async (projectId: string): Promise<WorkspaceOutput> => {
    const payload = await fetchApi<WorkspaceOutput>(`/api/projects/${projectId}/output`);
    return {
      ...payload,
      outputs: (payload.outputs || []).map((item) => ({
        ...item,
        url: item.url ? normalizeAssetUrl(item.url) || item.url : item.url,
      })),
    };
  },
  download: async (url: string): Promise<{ blob: Blob; filename?: string }> => {
    const parsed = new URL(url, urlBase());
    if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) {
      throw new Error('Unsupported download URL.');
    }
    const endpoint = parsed.pathname.replace(/^\/runtime\/[^/]+(?=\/api\/projects\/)/, '');
    if (isTrustedApiOrigin(parsed) && /^\/api\/projects\/[^/]+\//.test(endpoint)) {
      // Resolve the active runtime once, refresh expired auth normally, and
      // keep credentials out of the URL even if a legacy response included them.
      parsed.searchParams.delete('access_token');
      parsed.searchParams.delete('share_token');
      return fetchApiBlob(`${endpoint}${parsed.search}`);
    }
    // Signed Storage/asset URLs authorize themselves. Never give an external
    // host the Studio bearer, share token, or cookies.
    const response = await fetchWithTimeout(parsed.toString(), { credentials: 'omit' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    if ((response.headers.get('content-type') || '').includes('text/html')) {
      throw new Error('The download returned a page instead of a file.');
    }
    return {
      blob: await response.blob(),
      filename: filenameFromContentDisposition(response.headers.get('content-disposition')),
    };
  },
};

// ============================================================================
// Agent Chat API
// ============================================================================

export interface ChatConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  preview: string;
}

// ============================================================================
// AlphaFeedbackAPI — let internal teammates drop a quick note from the
// Help menu while alpha-testing. Server-side requires a Supabase JWT;
// list endpoint is staff-only (see web_gateway.list_alpha_feedback).
// ============================================================================

export interface AlphaFeedbackInput {
  note: string;
  severity?: 'info' | 'suggestion' | 'bug' | 'blocker';
  project_id?: string | null;
  surface?: string | null;
  metadata?: Record<string, unknown>;
}

export const AlphaFeedbackAPI = {
  // /api/feedback/alpha lives on the GATEWAY, not the per-project
  // sidecar — fetchApi() routes through apiBaseUrl which gets
  // rebound to /runtime/<projectId>/ when a project is selected, so
  // a project-context POST went to the sidecar (no route → 405
  // Method Not Allowed). Use bridgeBaseUrl + a manual fetch so the
  // request always hits the gateway origin regardless of project
  // rebind. Auth + idempotency headers are still honored.
  submit: async (payload: AlphaFeedbackInput): Promise<void> => {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (apiAccessToken) headers.Authorization = `Bearer ${apiAccessToken}`;
    headers['Idempotency-Key'] = generateIdempotencyKey();
    const url = bridgeBaseUrl
      ? `${bridgeBaseUrl}/api/feedback/alpha`
      : '/api/feedback/alpha';
    const response = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const text = await response.text().catch(() => '');
      throw new Error(text || `Request failed with status ${response.status}`);
    }
  },
  // Staff-only.
  list: async (params: { limit?: number; project_id?: string; only_open?: boolean } = {}): Promise<unknown[]> => {
    const qs = new URLSearchParams();
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.project_id) qs.set('project_id', params.project_id);
    qs.set('only_open', String(params.only_open ?? true));
    const headers: Record<string, string> = {};
    if (apiAccessToken) headers.Authorization = `Bearer ${apiAccessToken}`;
    const url = bridgeBaseUrl
      ? `${bridgeBaseUrl}/api/feedback/alpha?${qs.toString()}`
      : `/api/feedback/alpha?${qs.toString()}`;
    const response = await fetch(url, { headers });
    if (!response.ok) {
      throw new Error(`Request failed with status ${response.status}`);
    }
    const payload = (await response.json()) as { feedback: unknown[] };
    return payload.feedback || [];
  },
};

export const AgentChatAPI = {
  // GET /api/projects/:id/chat - Returns {conversation_id, messages}.
  // Older callers that only need the messages can pass through .messages;
  // new callers receive the conversation_id for state binding.
  getHistory: async (
    projectId: string,
    conversationId?: string,
  ): Promise<{ conversationId: string; messages: AgentMessage[] }> => {
    const qs = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : '';
    const payload = await fetchApi<{ conversation_id: string; messages: AgentMessage[] } | AgentMessage[]>(
      `/api/projects/${projectId}/chat${qs}`,
    );
    // Tolerate the legacy bare-array shape so a stale gateway during
    // rolling deploy doesn't break the studio mid-deploy.
    if (Array.isArray(payload)) {
      return { conversationId: '', messages: payload.map(normalizeAgentMessage) };
    }
    return {
      conversationId: payload.conversation_id || '',
      messages: (payload.messages || []).map(normalizeAgentMessage),
    };
  },

  // POST /api/projects/:id/chat - Send message to agent.
  sendMessage: async (projectId: string, data: {
    content: string;
    mode?: 'suggest' | 'apply' | 'regenerate';
    conversationId?: string;
    focusTarget?: {
      type: string;
      id: string;
      name: string;
      context?: string;
      editSectionType?: string;
      editEntityId?: string;
    };
    focusTargets?: Array<{
      type: string;
      id: string;
      name: string;
      context?: string;
      editSectionType?: string;
      editEntityId?: string;
    }>;
  }): Promise<{ response: AgentMessage; conversationId: string }> => {
    // A turn runs the whole agent loop on the runtime (44-117 s live on
    // 2026-09-04). One long POST does not survive that: the edge closes the
    // idle request near 100 s and the browser re-sends it, which collides
    // with its own pending idempotency row (`idempotent_request_pending`).
    // So: start the turn (202 + id), then poll it until it lands.
    let started: ChatTurnStatus;
    try {
      started = await fetchApi<ChatTurnStatus>(`/api/projects/${projectId}/chat/turns`, {
        method: 'POST',
        body: JSON.stringify(data),
      });
    } catch (error) {
      // A runtime still on the previous image has no turns route; fall back
      // to the synchronous send so a rollout never strands a message.
      if (error instanceof ApiProblemError && (error.status === 404 || error.status === 405)) {
        const payload = await fetchApi<{ response: AgentMessage; conversation_id?: string }>(
          `/api/projects/${projectId}/chat`,
          { method: 'POST', body: JSON.stringify(data), timeoutMs: CHAT_FETCH_TIMEOUT_MS },
        );
        return {
          response: normalizeAgentMessage(payload.response),
          conversationId: payload.conversation_id || data.conversationId || '',
        };
      }
      throw error;
    }
    const turn = await waitForChatTurn(projectId, started);
    return {
      response: normalizeAgentMessage(turn.response as AgentMessage),
      conversationId: turn.conversation_id || data.conversationId || '',
    };
  },

  // POST /api/projects/:id/chat/focus - Set focus context.
  setFocus: (projectId: string, focus: {
    type: string;
    id: string;
    name: string;
  } | null, signal?: AbortSignal): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/chat/focus`, {
      method: 'POST',
      body: JSON.stringify({ focus }),
      signal,
    }),

  // DELETE /api/projects/:id/chat - Clear current (or specified) conversation's messages.
  clear: (projectId: string, conversationId?: string): Promise<void> => {
    const qs = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : '';
    return fetchApi(`/api/projects/${projectId}/chat${qs}`, { method: 'DELETE' });
  },

  // GET /api/projects/:id/chat/conversations - List all conversations for the project.
  listConversations: async (projectId: string): Promise<ChatConversationSummary[]> => {
    const payload = await fetchApi<{ conversations: ChatConversationSummary[] }>(
      `/api/projects/${projectId}/chat/conversations`,
    );
    return payload.conversations || [];
  },

  // POST /api/projects/:id/chat/conversations - Create a new conversation slot.
  createConversation: async (
    projectId: string,
    title?: string,
  ): Promise<ChatConversationSummary> => {
    const payload = await fetchApi<{ conversation: ChatConversationSummary }>(
      `/api/projects/${projectId}/chat/conversations`,
      {
        method: 'POST',
        body: JSON.stringify({ title: title || null }),
      },
    );
    return payload.conversation;
  },

  // PATCH /api/projects/:id/chat/conversations/:conv_id - Rename a conversation.
  renameConversation: async (
    projectId: string,
    conversationId: string,
    title: string,
  ): Promise<ChatConversationSummary> => {
    const payload = await fetchApi<{ conversation: ChatConversationSummary }>(
      `/api/projects/${projectId}/chat/conversations/${encodeURIComponent(conversationId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ title }),
      },
    );
    return payload.conversation;
  },

  // DELETE /api/projects/:id/chat/conversations/:conv_id - Remove a conversation entirely.
  deleteConversation: (projectId: string, conversationId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/chat/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'DELETE',
    }),
};

// ============================================================================
// Workers API
// ============================================================================

export interface PipelineEvent {
  id: string;
  project_id: string;
  job_key: string | null;
  run_id: string | null;
  phase: string | null;
  stage: string | null;
  event: string;
  level: 'debug' | 'info' | 'warning' | 'error' | 'critical';
  kind: string | null;
  item_id: string | null;
  message: string | null;
  error_type: string | null;
  details: Record<string, unknown>;
  created_at: string;
  /** Promoted from details JSONB by the server (Task 3.2). Used for deep-link badges. */
  correlation_id?: string | null;
  /** OTel trace_id from CorrelationLogFilter, promoted alongside correlation_id. */
  trace_id?: string | null;
}

export interface PipelineEventsResponse {
  items: PipelineEvent[];
  supported: boolean;
  error?: string;
}

/**
 * True for the 409 the spawn guard raises when a job is dead-lettered.
 *
 * Problem extensions survive `fetchApi`, so recovery branches on the stable
 * code and is unaffected by user-facing copy edits.
 */
export function isDeadLetteredJobError(err: unknown): boolean {
  return err instanceof ApiProblemError && err.code === 'job_dead_lettered';
}

const PIPELINE_WAIT_CONFLICT_CODES = new Set([
  'approval_gate_producer_incomplete',
  'authoring_revision_mismatch',
  'authoring_revision_changed_during_retry',
  'cancel_in_progress',
  'already_generating',
  'already_queued',
]);

/**
 * True when a 409 means "keep waiting", not a member-facing failure.
 *
 * Story Atom can move the package fingerprint after a durable fact is
 * already true. The queue row stays running while Morpheus retraces, and
 * Studio must poll instead of toasting retry/continue errors.
 */
export function isAuthoringPackageBlock(err: unknown): boolean {
  if (err instanceof ApiProblemError) {
    const code = err.code || '';
    if (
      code === 'storyatom_package_incomplete' ||
      code === 'authoring_incomplete'
    ) {
      return true;
    }
    const text = `${err.message} ${err.problem.detail || ''}`.toLowerCase();
    if (text.includes('authoring_incomplete')) {
      return true;
    }
  }
  const message = err instanceof Error ? err.message.toLowerCase() : '';
  return message.includes('authoring_incomplete');
}

export function isPipelineWaitConflict(err: unknown): boolean {
  if (err instanceof ApiProblemError) {
    if (err.status === 409 && err.code && PIPELINE_WAIT_CONFLICT_CODES.has(err.code)) {
      return true;
    }
    if (err.problem.resolutionAction === 'wait_current_revision') {
      return true;
    }
  }
  const message = err instanceof Error ? err.message.toLowerCase() : '';
  return (
    message.includes('not in a retryable failed state') ||
    message.includes('story atom is refreshing the package') ||
    message.includes('still stopping') ||
    message.includes('previous generation step is still running')
  );
}

export const WorkersAPI = {
  // GET /api/projects/:id/workers - Get worker statuses
  getStatus: (projectId: string, signal?: AbortSignal): Promise<WorkerStatus[]> =>
    fetchApi(`/api/projects/${projectId}/workers`, { signal }),

  // GET /api/projects/:id/events - Recent structured pipeline events
  // (errors, warnings, checkpoints, substages) backed by the
  // morpheuswire_pipeline_events table. Returns { supported: false } while
  // the migration is pending; callers should hide the panel in that case.
  getEvents: (
    projectId: string,
    params: { level?: 'warning' | 'error' | 'critical'; event?: string; limit?: number; since?: string } = {},
  ): Promise<PipelineEventsResponse> => {
    const query = new URLSearchParams();
    if (params.level) query.set('level', params.level);
    if (params.event) query.set('event', params.event);
    if (params.limit) query.set('limit', String(params.limit));
    if (params.since) query.set('since', params.since);
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return fetchApi(`/api/projects/${projectId}/events${suffix}`);
  },

  // GET /api/projects/:id/events/:eventId - Full event row including complete
  // details JSONB. Used by the Worker Overlay failure inspector (Task 3.2).
  getEventDetail: (projectId: string, eventId: string): Promise<PipelineEvent> =>
    fetchApi(`/api/projects/${projectId}/events/${eventId}`),

  // POST /api/projects/:id/workers/cancel - Cancel all workers
  // Answers which jobs it actually flagged. An empty list is a refusal, not a
  // success: the route walks the project's active jobs and skips any it does
  // not consider stoppable, so a caller that only checks for a thrown error
  // reports "stopped" over a run that is still going.
  cancelAll: (projectId: string): Promise<{ cancelled: string[] }> =>
    fetchApi(`/api/projects/${projectId}/workers/cancel`, { method: 'POST' }),

  // POST /api/projects/:id/workers/:workerId/clear-failure - Reset a failed /
  // dead-lettered row (clears attempt_count + the dead_lettered payload flag)
  // so it can be queued again. The row stays in `error` until a retry.
  clearFailure: (projectId: string, workerId: string): Promise<void> =>
    fetchApi(`/api/projects/${projectId}/workers/${workerId}/clear-failure`, { method: 'POST' }),

  // POST /api/projects/:id/workers/:workerId/retry - Retry a failed worker
  // The retry route owns paid-stage authorization and queueing as one server-side
  // operation. Do not pre-authorize here: video_generation can map to both clips
  // and pages, and the old client loop synchronously rebuilt each spend plan
  // before the real retry was even sent. On a hydrated 48-frame project that
  // added 49+ seconds per lane and left the button apparently stuck on
  // "retrying". Keeping one authoritative call also prevents authorization
  // state from being written without a matching queue transition.
  retry: async (projectId: string, workerId: string): Promise<void> => {
    const retryEndpoint = `/api/projects/${projectId}/workers/${workerId}/retry`;
    try {
      await fetchApi(retryEndpoint, { method: 'POST' });
    } catch (err) {
      // A job that exhausted its attempts is dead-lettered, and the spawn guard
      // rejects it with 409 until the failure is cleared. Retry was the ONLY
      // recovery affordance in the UI, so a dead-lettered job (the terminal
      // state of a repeatedly-failing phase) was unrecoverable from the app --
      // the 409 body itself tells you to POST clear-failure first. Do that once,
      // then re-issue the retry, so the red retry button actually recovers.
      if (!isDeadLetteredJobError(err)) throw err;
      await WorkersAPI.clearFailure(projectId, workerId);
      await fetchApi(retryEndpoint, { method: 'POST' });
    }
    dispatchEconomyRefresh();
  },

  // POST /api/workers/:workerId/cancel - Cancel specific worker
  cancel: (workerId: string): Promise<void> =>
    fetchApi(`/api/workers/${workerId}/cancel`, { method: 'POST' }),
};

// ============================================================================
// WebSocket Connection for Real-time Updates
// ============================================================================

export type WebSocketMessage =
  // WS payload audit 2026-05-13:
  // - workspace_update is the only full workspace payload and is normalized
  //   through normalizeWorkspace before store hydration.
  // - worker_* payloads are WorkerStatus summaries, not graph nodes.
  // - media/progress events carry scalar ids and URLs only.
  // - no Studio component consumes raw storyboard or packet payloads from WS.
  | { type: 'workspace_update'; data: WorkspaceSnapshot; seq?: number }
  | { type: 'worker_snapshot'; data: WorkerStatus[] }
  | { type: 'worker_update'; data: WorkerStatus }
  | { type: 'worker_complete'; data: { workerId: string; result: unknown } }
  | { type: 'frame_generated'; data: { frameId: string; imageUrl: string; eventId?: string; durableRevision?: number } }
  | { type: 'entity_image_generated'; data: { entityId: string; imageUrl: string; eventId?: string; durableRevision?: number } }
  | { type: 'video_progress'; data: { jobId: string; progress: number } }
  | { type: 'video_complete'; data: { jobId: string; url: string } }
  | { type: 'agent_typing'; data: { isTyping: boolean } }
  | { type: 'agent_message'; data: AgentMessage }
  | { type: 'progressive_run_event'; scope: 'project' | 'run'; runId: string | null; seq: number; data: Record<string, unknown> }
  | { type: 'project_update'; data: Partial<Project> };

export class WebSocketService {
  private ws: WebSocket | null = null;
  private projectId: string | null = null;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private reconnectDelay = 1000;
  private listeners: Map<string, Set<(data: unknown) => void>> = new Map();
  // A2 fix: a pending reconnect timer must be cancellable when the caller
  // intentionally disconnects (project switch, sign-out). Without this,
  // `disconnect()` → `onclose` → `attemptReconnect()` schedules a timer
  // that fires a moment later and opens a second WS behind the caller's
  // back, so every event arrives twice and each triggers a workspace refetch.
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  // Distinguishes a caller-driven teardown from a network-level close so
  // the onclose handler knows not to schedule a reconnect.
  private intentionallyClosed = false;
  // Generation counter: every fresh `connect(...)` bumps it, and in-flight
  // `doConnect()` invocations check before wiring up a socket. Prevents
  // a stale reconnect timer from racing with a new connect for a different
  // project and leaving both sockets alive.
  private connectionGeneration = 0;
  private lastWorkspaceSeq = 0;
  private fallbackWorkspaceSeq = 0;
  private seenAssetEvents = new Set<string>();
  private progressiveProjectSequence = 0;
  private progressiveRunSequence = 0;
  private progressiveRunId: string | null = null;

  connect(projectId: string): void {
    assertCloudProjectSurface();
    const projectChanged = this.projectId !== projectId;
    this.clearReconnectTimer();
    this.intentionallyClosed = false;
    this.projectId = projectId;
    this.reconnectAttempts = 0;
    this.lastWorkspaceSeq = 0;
    this.fallbackWorkspaceSeq = 0;
    this.seenAssetEvents.clear();
    if (projectChanged) {
      this.progressiveProjectSequence = 0;
      this.progressiveRunSequence = 0;
      this.progressiveRunId = null;
    }
    this.connectionGeneration++;
    void this.doConnect(this.connectionGeneration);
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private async doConnect(generation: number): Promise<void> {
    try {
      await this.doConnectCloud(generation);
    } catch (error) {
      if (isLocalProjectSurfaceError(error)) {
        this.disconnect();
        return;
      }
      throw error;
    }
  }

  private async doConnectCloud(generation: number): Promise<void> {
    const assertStillCloud = assertCloudProjectSurface();
    if (!this.projectId) return;
    // A2 fix: abandon a reconnect that was scheduled against a prior
    // `connect()` / project. The current generation wins.
    if (generation !== this.connectionGeneration) return;

    if (apiAccessToken || apiShareToken) {
      try {
        const currentPath = new URL(wsBaseUrl, window.location.origin).pathname;
        if (!currentPath.startsWith(`/runtime/${encodeURIComponent(this.projectId)}/ws`)) {
          await rebindProjectRuntime(this.projectId);
        }
      } catch {
        await rebindProjectRuntime(this.projectId);
      }
    }
    if (generation !== this.connectionGeneration) return;
    assertStillCloud();

    // A2 fix: don't leak a prior socket if one is still attached. The
    // previous disconnect() path nulled `this.ws` but didn't guarantee
    // the underlying connection had fully torn down before doConnect
    // runs again.
    if (this.ws && this.ws.readyState !== WebSocket.CLOSED) {
      try {
        this.ws.close();
      } catch {
        // Already closing — no-op.
      }
    }

    // wsBaseUrl may be a relative path (e.g. "/runtime/<id>/ws") when the
    // gateway returns same-origin paths after rebind. `new URL(relative)`
    // throws "Failed to construct 'URL': Invalid URL" without an explicit
    // base, so resolve against window.location.origin first, then swap
    // the http(s) scheme to ws(s) for the WebSocket constructor.
    const effectiveWsBaseUrl = webSocketBaseForProject(this.projectId);
    const resolvedHttp = new URL(
      `${effectiveWsBaseUrl}/projects/${encodeURIComponent(this.projectId)}`,
      window.location.origin,
    );
    const wsUrl = new URL(resolvedHttp.toString());
    wsUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    if (apiShareToken) {
      wsUrl.searchParams.set('share_token', apiShareToken);
    }
    wsUrl.searchParams.set('after_project_sequence', String(this.progressiveProjectSequence));
    wsUrl.searchParams.set('after_run_sequence', String(this.progressiveRunSequence));
    if (this.progressiveRunId) wsUrl.searchParams.set('after_run_id', this.progressiveRunId);
    // Browser WebSockets cannot set an Authorization header. Carry bearer
    // auth in an offered subprotocol instead of the URL so a failed socket
    // cannot print the signed credential in console/network error text. The
    // gateway authenticates the credential-bearing protocol but negotiates
    // only the stable public protocol name.
    const socket = apiAccessToken
      ? new WebSocket(wsUrl.toString(), [
          'morpheuswire-v1',
          `morpheuswire-bearer.${apiAccessToken}`,
        ])
      : new WebSocket(wsUrl.toString());
    this.ws = socket;

    socket.onopen = () => {
      if (generation !== this.connectionGeneration) {
        // Generation changed while this socket was opening — retire it
        // cleanly before its messages leak into the current one's listeners.
        try { socket.close(); } catch { /* no-op */ }
        return;
      }
      if (isLocalProjectSelected()) { this.disconnect(); return; }
      console.log('[WebSocket] Connected');
      this.reconnectAttempts = 0;
      this.emit('connected', {});
    };

    socket.onmessage = (event) => {
      if (generation !== this.connectionGeneration) return;
      void (async () => {
        try {
          assertStillCloud();
          const message: WebSocketMessage = JSON.parse(event.data);
          if (message.type === 'workspace_update') {
            const seq = typeof message.seq === 'number' ? message.seq : ++this.fallbackWorkspaceSeq;
            const normalized = await normalizeWorkspace(message.data);
            if (generation !== this.connectionGeneration) return;
            if (seq >= this.lastWorkspaceSeq) {
              this.lastWorkspaceSeq = seq;
              assertStillCloud();
              this.emit(message.type, normalized);
            }
            return;
          }
          if (message.type === 'progressive_run_event') {
            const envelope = message;
            const sequence = Number(envelope.seq || 0);
            if (envelope.scope === 'project') {
              this.progressiveProjectSequence = Math.max(this.progressiveProjectSequence, sequence);
            } else if (envelope.scope === 'run') {
              if (envelope.runId && envelope.runId !== this.progressiveRunId) {
                this.progressiveRunId = envelope.runId;
                this.progressiveRunSequence = 0;
              }
              this.progressiveRunSequence = Math.max(this.progressiveRunSequence, sequence);
            }
            assertStillCloud();
            this.emit(message.type, message);
            return;
          }
          if (message.type === 'frame_generated' || message.type === 'entity_image_generated') {
            const identity = message.data.eventId
              || `${message.type}:${'frameId' in message.data ? message.data.frameId : message.data.entityId}:${message.data.imageUrl}`;
            if (this.seenAssetEvents.has(identity)) return;
            this.seenAssetEvents.add(identity);
            const resolved = {
              ...message.data,
              imageUrl: await resolveProjectMediaUrl(message.data.imageUrl),
            };
            // B5 fix: same generation re-check after the await. Per-frame
            // sequence tracking isn't worth the bookkeeping cost — if two
            // frame_generated events for the same frameId arrive close
            // together, either is acceptable; we just need to make sure
            // we don't emit into a stale connection.
            if (generation !== this.connectionGeneration) return;
            assertStillCloud();
            this.emit(message.type, resolved);
            return;
          }
          if (message.type === 'video_complete') {
            const resolved = {
              ...message.data,
              url: await resolveProjectMediaUrl(message.data.url),
            };
            if (generation !== this.connectionGeneration) return;
            assertStillCloud();
            this.emit(message.type, resolved);
            return;
          }
          assertStillCloud();
          this.emit(message.type, message.data);
        } catch (err) {
          if (isLocalProjectSurfaceError(err)) return;
          console.error('[WebSocket] Failed to parse message:', err);
        }
      })();
    };

    socket.onclose = (event) => {
      if (isLocalProjectSelected()) return;
      if (generation !== this.connectionGeneration) return;
      console.log('[WebSocket] Disconnected', event.code);
      // Schedule the reconnect BEFORE notifying listeners: emit runs
      // arbitrary app callbacks, and a throwing listener must not be able
      // to skip the reconnect and leave the socket permanently dead.
      if (!this.intentionallyClosed) {
        this.attemptReconnect(event.code);
      }
      this.emit('disconnected', { code: event.code });
    };

    socket.onerror = (error) => {
      if (isLocalProjectSelected()) return;
      if (generation !== this.connectionGeneration) return;
      console.error('[WebSocket] Error:', error);
      this.emit('error', error);
    };
  }

  private attemptReconnect(closeCode?: number): void {
    if (this.intentionallyClosed) return;
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      console.error('[WebSocket] Max reconnect attempts reached');
      this.emit('reconnect_exhausted', { closeCode });
      const generationAtSchedule = this.connectionGeneration;
      this.clearReconnectTimer();
      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null;
        if (this.intentionallyClosed) return;
        if (generationAtSchedule !== this.connectionGeneration) return;
        void (async () => {
          try {
            await refreshApiAccessToken();
          } catch (err) {
            console.warn('[WebSocket] Token refresh before slow retry failed:', err);
          }
          if (generationAtSchedule !== this.connectionGeneration) return;
          await this.doConnect(generationAtSchedule);
        })();
      }, 30000);
      return;
    }

    this.reconnectAttempts++;
    // A3 fix: if the close looks auth-shaped (1008 "policy violation" that
    // Supabase-gated backends use for expired tokens, or 4401 which some
    // gateways return for JWT invalid), proactively refresh the access
    // token before the next attempt. Otherwise the reconnect loop just
    // re-attaches the same stale token and fails again.
    const authShaped = closeCode === 1008 || closeCode === 4401 || closeCode === 4001;
    const shouldRefreshToken = authShaped || this.reconnectAttempts >= 2;
    // D3 fix: add ±25 % jitter so N reconnecting tabs don't thunder-herd
    // after a shared Supabase outage.
    const base = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1);
    const jitter = base * (Math.random() * 0.5 - 0.25);
    const delay = Math.max(250, Math.round(base + jitter));
    const generationAtSchedule = this.connectionGeneration;

    console.log(`[WebSocket] Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts}, closeCode=${closeCode ?? 'n/a'})`);

    this.clearReconnectTimer();
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (this.intentionallyClosed) return;
      if (generationAtSchedule !== this.connectionGeneration) return;
      void (async () => {
        if (shouldRefreshToken) {
          try {
            await refreshApiAccessToken();
          } catch (err) {
            console.warn('[WebSocket] Token refresh before reconnect failed:', err);
          }
        }
        if (generationAtSchedule !== this.connectionGeneration) return;
        await this.doConnect(generationAtSchedule);
      })();
    }, delay);
  }

  disconnect(): void {
    this.intentionallyClosed = true;
    this.clearReconnectTimer();
    this.connectionGeneration++;
    const socket = this.ws;
    this.ws = null;
    this.projectId = null;
    this.lastWorkspaceSeq = 0;
    this.fallbackWorkspaceSeq = 0;
    if (socket) {
      try {
        socket.close();
      } catch {
        // Already closing — no-op.
      }
    }
  }

  on<T>(event: string, callback: (data: T) => void): () => void {
    if (!this.listeners.has(event)) {
      this.listeners.set(event, new Set());
    }
    this.listeners.get(event)!.add(callback as (data: unknown) => void);

    return () => {
      this.listeners.get(event)?.delete(callback as (data: unknown) => void);
    };
  }

  private emit(event: string, data: unknown): void {
    this.listeners.get(event)?.forEach((callback) => {
      try {
        callback(data);
      } catch (err) {
        // Isolate listener failures: one throwing handler must not block
        // the remaining listeners for this event, escape into the WS event
        // dispatch, or get mislabeled as a message parse failure upstream.
        console.error(`[WebSocket] Listener for "${event}" threw:`, err);
      }
    });
  }

  send(message: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    }
  }
}

// Singleton instance
export const wsService = new WebSocketService();

// ============================================================================
// Export all APIs
// ============================================================================

export interface ChatTurnStatus {
  turn_id: string;
  conversation_id: string;
  status: 'running' | 'complete' | 'failed';
  elapsed_seconds?: number;
  response?: unknown;
  error?: { error?: string; detail?: string; recovery?: string };
}

/** How often the Studio asks the runtime whether a chat turn has landed. */
export const CHAT_TURN_POLL_INTERVAL_MS = 2_000;

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Poll a started chat turn until it completes, fails, or the overall chat
 * deadline passes. A 404 from the poll means the runtime restarted and lost
 * the turn table; the reply may still be in the conversation history.
 */
export async function waitForChatTurn(
  projectId: string,
  started: ChatTurnStatus,
  deadlineMs: number = CHAT_FETCH_TIMEOUT_MS,
): Promise<ChatTurnStatus> {
  const startedAt = Date.now();
  let current = started;
  while (current.status === 'running') {
    if (Date.now() - startedAt > deadlineMs) {
      throw new Error(`Morpheus is still working after ${Math.round(deadlineMs / 1000)}s. The reply will appear in the conversation when it lands.`);
    }
    await sleep(CHAT_TURN_POLL_INTERVAL_MS);
    try {
      current = await fetchApi<ChatTurnStatus>(
        `/api/projects/${projectId}/chat/turns/${encodeURIComponent(started.turn_id)}`,
        { method: 'GET' },
      );
    } catch (error) {
      if (error instanceof ApiProblemError && error.status === 404) {
        throw new Error('The Morpheus runtime restarted while working on this message. Reload the conversation to see whether the reply landed.');
      }
      throw error;
    }
  }
  if (current.status === 'failed') {
    const detail = current.error?.detail || current.error?.error || 'Agent failed';
    throw new Error(detail);
  }
  return current;
}

export const API = {
  workspace: WorkspaceAPI,
  observability: ObservabilityAPI,
  projects: ProjectsAPI,
  concept: CreativeConceptAPI,
  contextReview: ContextReviewAPI,
  skeleton: SkeletonAPI,
  entities: EntitiesAPI,
  graph: GraphAPI,
  storyboard: StoryboardAPI,
  timeline: TimelineAPI,
  video: VideoAPI,
  output: OutputAPI,
  chat: AgentChatAPI,
  feedback: AlphaFeedbackAPI,
  workflow: WorkflowAPI,
  productionRuns: ProductionRunsAPI,
  mediaSpend: MediaSpendAPI,
  workers: WorkersAPI,
  ws: wsService,
};

export const backendConfig = {
  get apiBaseUrl(): string {
    return apiBaseUrl;
  },
  get wsBaseUrl(): string {
    return wsBaseUrl;
  },
};

export default API;
