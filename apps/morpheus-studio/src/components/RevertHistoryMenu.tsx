// RevertHistoryMenu — shows the ≤3 prior versions of a frame as
// thumbnails. Click one to restore it as the current head. Driven by
// the new restore_revision_at_index primitive so picking rev_2 directly
// works (the existing pop_revision_to_head only handles single-step
// undo via swap semantics).

import { useCallback, useEffect, useRef, useState } from 'react';

import {
  listFrameRevisions,
  restoreFrameRevision,
  type FrameRevisionEntry,
} from '../services/mediaTools';


interface Props {
  projectId: string;
  frameId: string;
  onRestored: (index: number) => void;
  onClose: () => void;
}


export function RevertHistoryMenu({ projectId, frameId, onRestored, onClose }: Props) {
  const [revisions, setRevisions] = useState<FrameRevisionEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyIndex, setBusyIndex] = useState<number | null>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    cancelled.current = false;
    void (async () => {
      try {
        const result = await listFrameRevisions(projectId, frameId);
        if (!cancelled.current) setRevisions(result.revisions);
      } catch (err) {
        if (!cancelled.current) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => { cancelled.current = true; };
  }, [projectId, frameId]);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && busyIndex === null) { e.preventDefault(); onClose(); }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [busyIndex, onClose]);

  const restore = useCallback(
    async (index: number) => {
      if (busyIndex !== null) return;
      setBusyIndex(index);
      setError(null);
      try {
        await restoreFrameRevision(projectId, frameId, index);
        onRestored(index);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusyIndex(null);
      }
    },
    [projectId, frameId, busyIndex, onRestored],
  );

  return (
    <div
      className="edit-media-modal-backdrop"
      data-testid="revert-history-menu"
      onClick={(e) => { if (e.target === e.currentTarget && busyIndex === null) onClose(); }}
    >
      <div className="edit-media-modal revert-history-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">Revision history — {frameId}</span>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onClose}
            disabled={busyIndex !== null}
          >✕</button>
        </div>
        <div className="edit-media-modal-body revert-history-body">
          {revisions === null && !error ? (
            <div className="extend-clip-hint">Loading revisions…</div>
          ) : null}
          {error ? (
            <div className="edit-media-modal-error">{error}</div>
          ) : null}
          {revisions !== null && revisions.length === 0 ? (
            <div className="extend-clip-hint">No prior revisions yet. Edits will appear here once made.</div>
          ) : null}
          {revisions !== null && revisions.length > 0 ? (
            <div className="revert-history-grid" data-testid="revert-history-grid">
              {revisions.map((rev) => (
                <button
                  key={rev.index}
                  type="button"
                  className={`revert-history-card ${busyIndex === rev.index ? 'busy' : ''}`}
                  data-testid={`revert-history-card-${rev.index}`}
                  onClick={() => restore(rev.index)}
                  disabled={busyIndex !== null || !!rev.error}
                  title={`Restore rev_${rev.index} (${rev.rel_path ?? '?'})`}
                >
                  {rev.preview_data_url ? (
                    <img
                      src={rev.preview_data_url}
                      alt={`Revision ${rev.index}`}
                      className="revert-history-thumb"
                    />
                  ) : (
                    <div className="revert-history-thumb revert-history-thumb-empty">no preview</div>
                  )}
                  <div className="revert-history-card-meta">
                    <span className="revert-history-card-label">rev_{rev.index}</span>
                    {rev.size_bytes ? (
                      <span className="revert-history-card-size">{Math.round(rev.size_bytes / 1024)} KB</span>
                    ) : null}
                    {busyIndex === rev.index ? <span className="revert-history-card-busy">restoring…</span> : null}
                  </div>
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
