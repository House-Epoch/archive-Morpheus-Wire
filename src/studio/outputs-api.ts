// Typed calls to the operator's output endpoints (the Comic export), as the signed-in person.
import { isJsonAnswer, StudioUnavailable } from './api';

export type OutputKind = 'film' | 'trailer' | 'social' | 'music_video' | 'comic';
export type OutputWorkspace = { id: string; name: string; output: OutputKind };
export type ComicPage = { media_id: string; index: number; width: number; height: number; mime_type: string; url: string };
export type ComicPages = { workspace: OutputWorkspace; pages: ComicPage[]; expires_at: number };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

const base = '/studio-api';
const enc = encodeURIComponent;
const headers = (token: string): Record<string, string> => ({ Authorization: 'Bearer ' + token });

async function fail(r: Response): Promise<never> {
  const body = await r.json().catch(() => ({})) as { error?: string };
  if (!isJsonAnswer(r) || body.error === 'studio_unavailable') throw new StudioUnavailable();
  throw new ApiError(r.status, body.error || 'That did not go through.');
}

export async function getJson<T>(token: string, path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(base + path, { headers: headers(token), signal, cache: 'no-store' });
  if (!r.ok) return fail(r);
  if (!isJsonAnswer(r)) throw new StudioUnavailable();
  return await r.json() as T;
}

/** A protected file (the zip) as a Blob; a plain link cannot carry the sign-in header. */
export async function fetchBlob(token: string, path: string, signal?: AbortSignal): Promise<Blob> {
  const r = await fetch(path.startsWith('/') ? path : base + path, { headers: headers(token), signal, cache: 'no-store' });
  if (!r.ok) return fail(r);
  return await r.blob();
}

/** Saves a Blob through a temporary download link. */
export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export const fileName = (name: string, suffix: string) => (name.replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'morpheus') + suffix;
export const errorText = (e: unknown) => e instanceof Error ? e.message : 'Something went wrong.';

export const listWorkspaces = (token: string, project: string, signal?: AbortSignal) =>
  getJson<{ workspaces: OutputWorkspace[] }>(token, `/outputs/${enc(project)}/workspaces`, signal).then(r => r.workspaces ?? []);
export const getComicPages = (token: string, project: string, ws: string, signal?: AbortSignal) =>
  getJson<ComicPages>(token, `/comic/${enc(project)}/${enc(ws)}/pages`, signal);
export const comicZipPath = (project: string, ws: string) => `${base}/comic/${enc(project)}/${enc(ws)}/zip`;

/** Saves the page order (media ids, first page first). */
export async function saveComicOrder(token: string, project: string, ws: string, ids: string[], signal?: AbortSignal): Promise<string[]> {
  const r = await fetch(`${base}/comic/${enc(project)}/${enc(ws)}/order`, {
    method: 'PUT',
    headers: { ...headers(token), 'Content-Type': 'application/json' },
    body: JSON.stringify({ media_ids: ids }),
    signal,
    cache: 'no-store',
  });
  if (!r.ok) return fail(r);
  const body = await r.json().catch(() => ({})) as { media_ids?: string[] };
  return body.media_ids ?? ids;
}
