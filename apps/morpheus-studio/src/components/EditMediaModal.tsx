// EditMediaModal — preview thumbnail + prompt textarea for single-frame
// edits. Wraps the editFrame service. On Apply, hits the backend, shows
// a working state, and surfaces success/error inline. The parent decides
// when to close (auto-close on success, leave open on error).

import { useCallback, useEffect, useRef, useState } from 'react';

import { editFrame } from '../services/mediaTools';


interface Props {
  projectId: string;
  frameId: string;
  thumbnailUrl: string | null;
  onSuccess: (commitId: string | null) => void;
  onClose: () => void;
}


export function EditMediaModal({ projectId, frameId, thumbnailUrl, onSuccess, onClose }: Props) {
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ta = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    // Focus textarea on open. Defer one tick to avoid the click that opened
    // the modal stealing focus back.
    const t = window.setTimeout(() => ta.current?.focus(), 0);
    return () => window.clearTimeout(t);
  }, []);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [busy, onClose]);

  const apply = useCallback(async () => {
    const trimmed = prompt.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await editFrame(projectId, frameId, trimmed);
      onSuccess(result.manifest_commit_id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [projectId, frameId, prompt, busy, onSuccess]);

  return (
    <div
      className="edit-media-modal-backdrop"
      data-testid="edit-media-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div className="edit-media-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">Edit frame {frameId}</span>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onClose}
            disabled={busy}
            data-testid="edit-media-modal-close"
          >
            ✕
          </button>
        </div>
        <div className="edit-media-modal-body">
          {thumbnailUrl ? (
            <img
              src={thumbnailUrl}
              alt={`Frame ${frameId} preview`}
              className="edit-media-modal-thumbnail"
              data-testid="edit-media-modal-thumbnail"
            />
          ) : (
            <div className="edit-media-modal-thumbnail edit-media-modal-thumbnail-empty">
              no preview
            </div>
          )}
          <textarea
            ref={ta}
            className="edit-media-modal-prompt"
            data-testid="edit-media-modal-prompt"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the change. e.g. 'warmer light, tighten composition on the left third'"
            disabled={busy}
            rows={5}
          />
          {error ? (
            <div className="edit-media-modal-error" data-testid="edit-media-modal-error">
              {error}
            </div>
          ) : null}
        </div>
        <div className="edit-media-modal-footer">
          <button
            type="button"
            className="edit-media-modal-cancel"
            onClick={onClose}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            type="button"
            className="edit-media-modal-apply"
            data-testid="edit-media-modal-apply"
            onClick={apply}
            disabled={busy || !prompt.trim()}
          >
            {busy ? 'Editing…' : 'Apply'}
          </button>
        </div>
      </div>
    </div>
  );
}
