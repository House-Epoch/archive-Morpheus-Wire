// The video editor's calls to the Studio operator, and the timeline shapes (see the Phase 6 contract).
import { isJsonAnswer, studio, StudioUnavailable } from './api';
export type Transition = { type: 'fade' | 'dissolve'; duration: number } | null;
export type Clip = { id: string; media_id: string; start: number; in: number; out: number; volume: number; transition_in?: Transition; transition_out?: Transition; fade_in?: number; fade_out?: number };
export type Word = { text: string; start: number; end: number };
export type DialogueClip = { id: string; start: number; end: number; text: string; source_clip?: string; words?: Word[] };
export type Track =
  | { id: string; kind: 'video' | 'audio'; name: string; muted?: boolean; clips: Clip[] }
  | { id: string; kind: 'dialogue'; name: string; muted?: boolean; clips: DialogueClip[] };
export type OverlayType = 'title' | 'lower_third' | 'caption' | 'fade_black' | 'fade_white';
export type Position = 'center' | 'top' | 'bottom' | 'lower_left';
export type Overlay = { id: string; type: OverlayType; text: string; start: number; end: number; position: Position; size: number; color: string; background: string | null };
export type Timeline = { version: number; width: number; height: number; fps: number; tracks: Track[]; overlays: Overlay[]; captions: boolean };
export type MediaItem = { id: string; name: string; kind: 'video' | 'audio' | 'image'; source: string; media_id?: string; duration: number; width: number; height: number; has_audio: boolean; has_video: boolean; size: number; url: string };
export type Job = { id: string; status: 'queued' | 'running' | 'done' | 'failed'; progress: number; position?: number; error?: string; render?: Render };
export type Render = { id: string; project: string; created_at: string; duration: number; size: number; url: string; download_url: string };
export type EditorState = { timeline: Timeline; media: MediaItem[]; local_media: boolean };

export class EditorError extends Error {
  code: string;
  errors: string[];
  status: number;
  constructor(code: string, errors: string[] = [], status = 0) { super(code); this.code = code; this.errors = errors; this.status = status; }
}

const base = (project: string) => '/studio-api/editor/' + encodeURIComponent(project);

/** A JSON call to the editor routes; a failed answer throws an EditorError with the server's code. */
export async function editorCall<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: 'Bearer ' + token };
  if (init.body !== undefined && typeof init.body === 'string') headers['Content-Type'] = 'application/json';
  const r = await fetch(path, { ...init, headers: { ...headers, ...(init.headers as Record<string, string> | undefined) }, cache: 'no-store' });
  if (!isJsonAnswer(r)) throw new StudioUnavailable();
  const body = await r.json().catch(() => ({})) as { error?: string; errors?: string[] } & Record<string, unknown>;
  if (body.error === 'studio_unavailable') throw new StudioUnavailable();
  if (!r.ok) throw new EditorError(body.error || 'failed', Array.isArray(body.errors) ? body.errors.map(String) : [], r.status);
  return body as T;
}

export const loadEditor = (token: string, project: string) => editorCall<EditorState>(token, base(project));
export const saveTimeline = (token: string, project: string, timeline: Timeline) => editorCall<{ timeline: Timeline }>(token, base(project) + '/timeline', { method: 'PUT', body: JSON.stringify({ timeline }) });
export const listWorkspaces = (token: string, project: string) => editorCall<{ workspaces: { id: string; name: string; output: string }[] }>(token, base(project) + '/workspaces');
export const importWorkspace = (token: string, project: string, workspace_id: string) => editorCall<{ items: MediaItem[] }>(token, base(project) + '/media/workspace', { method: 'POST', body: JSON.stringify({ workspace_id }) });
export const transcribeClip = (token: string, project: string, clip_id: string, timeline: Timeline) => editorCall<{ dialogue: DialogueClip[]; words: number }>(token, base(project) + '/transcribe', { method: 'POST', body: JSON.stringify({ clip_id, timeline }) });
export const planEdit = (token: string, project: string, prompt: string, timeline: Timeline) => editorCall<{ summary: string; timeline: Timeline }>(token, base(project) + '/plan', { method: 'POST', body: JSON.stringify({ prompt, timeline }) });
export const startRender = (token: string, project: string, timeline: Timeline, quality: 'preview' | 'final') => editorCall<{ job: Job }>(token, base(project) + '/render', { method: 'POST', body: JSON.stringify({ timeline, quality }) });
export const getJob = (token: string, id: string) => editorCall<{ job: Job }>(token, '/studio-api/editor/jobs/' + encodeURIComponent(id));
export const listRenders = (token: string, project: string) => editorCall<{ renders: Render[] }>(token, base(project) + '/renders');
export const uploadMedia = (token: string, project: string, file: File) => editorCall<{ item: MediaItem }>(token, base(project) + '/media/upload', { method: 'POST', headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-File-Name': /^[\x20-\x7e]*$/.test(file.name) ? file.name : encodeURIComponent(file.name) }, body: file });

/** True when new video generation is paused: the same check the header's Video pill makes (an unconfigured or unreachable provider reads as paused). */
export const getVideoPaused = (token: string): Promise<boolean> =>
  studio<{ configured: boolean }>(token, '/higgsfield').then(h => !h.configured, () => true);

/** Plain words for a server code. */
export function editorErrorText(e: unknown): string {
  const code = e instanceof EditorError ? e.code : '';
  if (code === 'local_media_off') return 'Uploads are only available in the dev Studio.';
  if (code === 'invalid_plan') return "The suggested edit didn't fit the timeline. Try rephrasing.";
  if (code === 'planner_unavailable' || code === 'transcription_unavailable') return "This feature isn't set up yet.";
  if (code === 'render_busy') return 'A render is already running.';
  if (code === 'invalid_timeline' && e instanceof EditorError && e.errors.length) return "The timeline isn't valid yet: " + e.errors.slice(0, 2).join('; ') + '.';
  return 'Something went wrong. Try again.';
}
