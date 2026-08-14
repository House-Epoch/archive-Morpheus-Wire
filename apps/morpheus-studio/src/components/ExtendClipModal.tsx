// ExtendClipModal — duration + optional motion prompt for the gap-tool
// "Extend left clip" action. Long-running (video extend ~minutes) — the
// modal keeps a working spinner until the bridge route returns.

import { useCallback, useEffect, useRef, useState } from 'react';

import { extendClip } from '../services/mediaTools';
import { useOverlayLock } from '../hooks/useOverlayLock';


interface Props {
  projectId: string;
  frameId: string;       // the clip's anchor frame (left side of the gap)
  onSuccess: (commitId: string | null, addedSeconds: number) => void;
  onClose: () => void;
}


export function ExtendClipModal({ projectId, frameId, onSuccess, onClose }: Props) {
  useOverlayLock('extend-clip', true);

  const [seconds, setSeconds] = useState(3);
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ta = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => ta.current?.focus(), 0);
    return () => window.clearTimeout(t);
  }, []);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) { e.preventDefault(); onClose(); }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [busy, onClose]);

  const apply = useCallback(async () => {
    if (busy || seconds <= 0) return;
    setBusy(true);
    setError(null);
    try {
      const result = await extendClip(projectId, frameId, {
        extend_seconds: seconds,
        prompt: prompt.trim() || undefined,
      });
      onSuccess(result.manifest_commit_id ?? null, result.added_seconds ?? seconds);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [projectId, frameId, seconds, prompt, busy, onSuccess]);

  return (
    <div
      className="edit-media-modal-backdrop"
      data-testid="extend-clip-modal"
      onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}
    >
      <div className="edit-media-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">Extend clip {frameId}</span>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onClose}
            disabled={busy}
          >✕</button>
        </div>
        <div className="edit-media-modal-body">
          <label className="extend-clip-field">
            <span className="extend-clip-field-label">Add seconds</span>
            <input
              type="number"
              min={1}
              max={15}
              step={0.5}
              value={seconds}
              onChange={(e) => setSeconds(Math.max(0.5, Math.min(15, Number(e.target.value) || 0)))}
              disabled={busy}
              data-testid="extend-clip-seconds"
              className="extend-clip-seconds-input"
            />
            <span className="extend-clip-field-hint">1–15 seconds</span>
          </label>
          <textarea
            ref={ta}
            className="edit-media-modal-prompt"
            data-testid="extend-clip-prompt"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Optional motion / mood (e.g. 'continue camera push-in, hold the gaze')"
            disabled={busy}
            rows={4}
          />
          {error ? (
            <div className="edit-media-modal-error" data-testid="extend-clip-error">{error}</div>
          ) : null}
          {busy ? (
            <div className="extend-clip-hint">Video extends take a minute or two — keep this open.</div>
          ) : null}
        </div>
        <div className="edit-media-modal-footer">
          <button
            type="button"
            className="edit-media-modal-cancel"
            onClick={onClose}
            disabled={busy}
          >Cancel</button>
          <button
            type="button"
            className="edit-media-modal-apply"
            data-testid="extend-clip-apply"
            onClick={apply}
            disabled={busy || seconds <= 0}
          >{busy ? 'Extending…' : `Extend +${seconds}s`}</button>
        </div>
      </div>
    </div>
  );
}
