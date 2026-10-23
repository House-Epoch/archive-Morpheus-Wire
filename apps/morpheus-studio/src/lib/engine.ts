// The UI's only backend: the local Morpheus Wire engine (engine/server.mjs) at /api.
// In development Vite forwards /api to the engine; in the packaged app the engine serves this page itself.

export type ProviderState = 'not_installed' | 'needs_auth' | 'connected';
export interface ModelInfo { id: string; label: string; efforts: string[] }
export interface Provider { provider: string; name: string; state: ProviderState; mcp?: boolean; version?: string; detail?: string; models?: ModelInfo[]; defaultModel?: string | null }
export interface Project {
  id: string; name: string; kind: string; dir: string; created_at: string; opened_at: string | null;
  sa_project_id: string | null; sources: { file: string; added_at: string }[]; open?: boolean;
  running?: string[];   // pregraph jobs the engine is already running for this project (from POST /open)
}
export interface GraphPayload {
  graph: { project?: { id: string | null; name?: string }; timepoints: any[]; nodes: any[]; edges: any[] };
  job: { stage: string; job: string | null; done?: boolean; time_points?: string[]; last?: number; validation?: string | { rejects?: number; checked?: number } } | null;
}
/** Nodes the validator still rejects (the repair stage's remaining work), when the job reports it. */
export const openIssues = (job: GraphPayload['job']): number | null => {
  let v = job?.validation;
  if (typeof v === 'string') { try { v = JSON.parse(v); } catch { return null; } }
  return typeof (v as any)?.rejects === 'number' ? (v as any).rejects : null;
};
export interface ChatTurn { role: 'user' | 'assistant'; content: string; at?: string }
export interface MediaProvider { id: string; name: string; about: string; connected: boolean }
export interface EngineEvent { project: string | null; at: number; type: string; [k: string]: any }

const BASE = '/api';

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(BASE + path, { method, headers: body === undefined ? {} : { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data as T;
}

export const engine = {
  health: () => req<{ ok: boolean; projects_root: string }>('GET', '/health'),
  providers: () => req<{ providers: Provider[] }>('GET', '/providers'),
  stage1Plan: (id: string) => req<{ provider: string; model?: string; effort?: string; source: 'chat_selection' | 'first_connected' }>('GET', `/projects/${id}/stage1/plan`),
  install: (id: string) => req<Provider>('POST', `/providers/${id}/install`),
  authorize: (id: string) => req<Provider & { authUrl?: string }>('POST', `/providers/${id}/authorize`),

  projects: () => req<{ root: string; projects: Project[] }>('GET', '/projects'),
  createProject: (name: string, kind = 'film') => req<Project>('POST', '/projects', { name, kind }),
  openProject: (id: string) => req<Project & { storyatom: string; morpheus: string; running: string[]; queued_tasks: number }>('POST', `/projects/${id}/open`),
  closeProject: (id: string) => req('POST', `/projects/${id}/close`),
  graph: (id: string) => req<GraphPayload>('GET', `/projects/${id}/graph`),

  addSource: async (id: string, file: File) => {
    const r = await fetch(`${BASE}/projects/${id}/source?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data as { project_id: string; file: string };
  },
  stage1: (id: string, opts: { cap?: number; model?: string; effort?: string; providers?: string[] } = {}) => req('POST', `/projects/${id}/stage1`, opts),
  jobs: (id: string) => req<{ running: { kind: string; started_at: string }[] }>('GET', `/projects/${id}/jobs`),
  cancelStage1: (id: string) => req('POST', `/projects/${id}/stage1/cancel`, {}),
  cancelStage2: (id: string) => req('POST', `/projects/${id}/stage2/cancel`, {}),
  stage2: (id: string, opts: { provider?: string; model?: string; effort?: string } = {}) => req('POST', `/projects/${id}/stage2`, opts),

  chat: (id: string) => req<{ selection: { provider: string; model?: string; reasoningEffort?: string } | null; history: ChatTurn[] }>('GET', `/projects/${id}/chat`),
  select: (id: string, s: { provider: string; model?: string; effort?: string }) => req('POST', `/projects/${id}/chat/select`, s),
  send: (id: string, text: string) => req('POST', `/projects/${id}/chat`, { text }),

  mcpConfig: (id: string) => req<{ mcpServers: Record<string, { command: string; args: string[]; env: Record<string, string> }> }>('GET', `/projects/${id}/mcp-config`),
  media: (project?: string) => req<{ ready: boolean; providers: MediaProvider[] }>('GET', '/media' + (project ? `?project=${encodeURIComponent(project)}` : '')),
  mediaConnect: (provider: string, project?: string) => req<{ url: string }>('POST', `/media/${provider}/connect`, { project, return_origin: location.origin }),
  mediaCheck: (provider: string, project?: string) => req<{ provider: string; server: string | null; tools: string[] }>('POST', `/media/${provider}/check`, { project }),
  mediaDisconnect: (provider: string, project?: string) => req('POST', `/media/${provider}/disconnect`, { project }),

  /** Live engine events (progress, replies, graph changes). Returns an unsubscribe. */
  events(on: (e: EngineEvent) => void): () => void {
    const es = new EventSource(BASE + '/events');
    es.onmessage = m => { try { on(JSON.parse(m.data)); } catch { /* ignore malformed */ } };
    return () => es.close();
  },
};
