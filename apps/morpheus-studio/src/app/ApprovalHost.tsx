import { useCallback, useEffect, useRef, useState } from 'react';
import type { EngineEvent, Project } from '../lib/engine';

/**
 * Approval host. When a paid media wave waits for the person, Story Atom's own SDK approval widget (served as-is at
 * /api/sdk/graph-widget.html) opens in a modal over the workspace. Nothing here approves anything: only the widget's own
 * Approve button does (its callTool is forwarded to the engine, which forwards only the three widget tools to Story Atom).
 * Closing the modal neither approves nor declines.
 */
type Pending = { wave_id: string; workspace_id: string; wave: string; manifest_hash: string; version: number; estimate_credits: number; items_count: number | null; expires_at: string | null };
type Preview = { structuredContent?: unknown; _meta?: Record<string, unknown> };
type Previewed = Preview & { widget_session?: string };

async function api<T>(project: string, path: string, body?: unknown, session?: string, keepalive = false): Promise<T> {
  const r = await fetch(`/api/projects/${encodeURIComponent(project)}${path}`, { method: body === undefined ? 'GET' : 'POST', keepalive,
    headers: body === undefined ? {} : { 'content-type': 'application/json', ...(session ? { 'x-widget-session': session } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j as { error?: string }).error || `HTTP ${r.status}`);
  return j as T;
}
const keyOf = (w: Pending) => `${w.wave_id}:${w.version}`;

export function ApprovalHost({ project, lastEvent }: { project: Project; lastEvent: EngineEvent | null }) {
  // session: the per-modal secret. It lives only in this state and in the iframe bridge closure; never in a URL, in chat, in a log or in the widget's globals.
  const [shown, setShown] = useState<{ wave: Pending; preview: Preview; session: string } | null>(null);
  const [settled, setSettled] = useState(false);   // the shown wave is no longer waiting (approved, expired or replaced)
  const dismissed = useRef(new Set<string>());     // wave+version the person closed or that already left the pending state
  const busy = useRef(false);
  const frame = useRef<HTMLIFrameElement | null>(null);
  const shownRef = useRef(shown); shownRef.current = shown;

  const poll = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const { approvals } = await api<{ approvals: Pending[] }>(project.id, '/approvals');
      const cur = shownRef.current;
      if (cur) {
        if (!approvals.some(w => keyOf(w) === keyOf(cur.wave))) { dismissed.current.add(keyOf(cur.wave)); setSettled(true); }
        return;
      }
      const next = approvals.find(w => !dismissed.current.has(keyOf(w)));
      if (!next) return;
      const { widget_session, ...preview } = await api<Previewed>(project.id, '/approvals/preview', { wave_id: next.wave_id, workspace_id: next.workspace_id });
      if (!widget_session) return;
      setSettled(false); setShown({ wave: next, preview, session: widget_session });
    } catch { /* the engine may be busy; the next poll tries again */ } finally { busy.current = false; }
  }, [project.id]);

  useEffect(() => { poll(); const t = window.setInterval(poll, 3000); return () => window.clearInterval(t); }, [poll]);
  useEffect(() => { if (lastEvent?.project === project.id && lastEvent.type === 'chat_reply') poll(); }, [lastEvent, project.id, poll]);
  // the engine revokes the secret when the modal goes away (Close, settled, unmount)
  const sessionRef = useRef<string | null>(null); sessionRef.current = shown?.session ?? null;
  useEffect(() => () => { if (sessionRef.current) void api(project.id, '/approvals/close', { session: sessionRef.current }, undefined, true).catch(() => {}); }, [project.id]);
  useEffect(() => { if (!settled) return; const t = window.setTimeout(() => { if (sessionRef.current) void api(project.id, '/approvals/close', { session: sessionRef.current }).catch(() => {}); setShown(null); }, 4000); return () => window.clearTimeout(t); }, [settled]);

  const close = () => {
    if (shown) { dismissed.current.add(keyOf(shown.wave)); void api(project.id, '/approvals/close', { session: shown.session }).catch(() => {}); }
    setShown(null); setSettled(false);
  };

  // hand the widget its host: window.openai with the preview and a callTool that the engine restricts to the widget's own tools
  const onLoad = () => {
    const win = frame.current?.contentWindow as (Window & { openai?: unknown }) | null | undefined;
    if (!win || !shown) return;
    const { session } = shown, meta = shown.preview._meta ?? {};
    win.openai = {
      toolResponseMetadata: meta,
      toolOutput: shown.preview.structuredContent ?? null,
      callTool: (name: string, args: unknown) => api(project.id, '/sdk-tool', { name, arguments: args ?? {} }, session),
      sendFollowUpMessage: async ({ prompt }: { prompt: string }) => { await api(project.id, '/chat', { text: prompt }); },
      notifyIntrinsicHeight: () => {},
      setWidgetState: () => {},
    };
    win.dispatchEvent(new (win as unknown as { CustomEvent: typeof CustomEvent }).CustomEvent('openai:set_globals', { detail: { globals: { toolResponseMetadata: meta } } }));
  };

  if (!shown) return null;
  return (
    <div className="mw-modal-back" data-testid="approval-host">
      <div className="mw-modal" role="dialog" aria-label="Approve media" style={{ width: 'min(780px, calc(100vw - 32px))', padding: 12 }}>
        <iframe ref={frame} title="Approve media" src="/api/sdk/graph-widget.html" onLoad={onLoad}
          style={{ width: '100%', height: 'min(680px, calc(100vh - 140px))', border: 0, borderRadius: 10, background: 'transparent' }} />
        <div className="mw-actions" style={{ marginTop: 10 }}>
          {settled && <span className="mw-muted">This request is no longer waiting for approval.</span>}
          <button className="mw-btn" onClick={close}>Close</button>
        </div>
      </div>
    </div>
  );
}
