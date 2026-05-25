// AddFrameModal — gap-tool F action. Generates a candidate image at
// the chosen timeline gap. v1 produces a standalone file in
// additions/ — manifest splicing (assigning a new frame_id + sequence
// re-numbering) is a follow-up.

import { useCallback, useEffect, useRef, useState } from 'react';

import { addFrame } from '../services/mediaTools';


interface Props {
  projectId: string;
  afterFrameId: string | null;
  beforeFrameId: string | null;
  onSuccess: (result: { frame_id: string; sequence_index: number; inserted_in_manifest: boolean }) => void;
  onClose: () => void;
}


export function AddFrameModal({ projectId, afterFrameId, beforeFrameId, onSuccess, onClose }: Props) {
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
    const trimmed = prompt.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await addFrame(projectId, {
        prompt: trimmed,
        after_frame_id: afterFrameId,
        before_frame_id: beforeFrameId,
      });
      onSuccess({
        frame_id: result.frame_id,
        sequence_index: result.sequence_index,
        inserted_in_manifest: result.inserted_in_manifest,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [projectId, afterFrameId, beforeFrameId, prompt, busy, onSuccess]);

  const anchorLabel =
    afterFrameId && beforeFrameId
      ? `${afterFrameId} → ${beforeFrameId}`
      : afterFrameId
        ? `after ${afterFrameId}`
        : beforeFrameId
          ? `before ${beforeFrameId}`
          : 'unanchored';

  return (
    <div
      className="edit-media-modal-backdrop"
      data-testid="add-frame-modal"
      onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}
    >
      <div className="edit-media-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">Add frame · {anchorLabel}</span>
          <button type="button" className="edit-media-modal-close" onClick={onClose} disabled={busy}>✕</button>
        </div>
        <div className="edit-media-modal-body">
          <textarea
            ref={ta}
            className="edit-media-modal-prompt"
            data-testid="add-frame-prompt"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the new frame. e.g. 'wide reverse shot, dusk, the reception desk empty'"
            disabled={busy}
            rows={5}
          />
          {error ? (
            <div className="edit-media-modal-error" data-testid="add-frame-error">{error}</div>
          ) : null}
          <div className="extend-clip-hint">
            Generates a candidate at <code>frames/composed/f_NNN_gen.png</code>, splices a new
            entry into <code>project_manifest.json</code> with the shuffled sequenceIndex, and
            invalidates the workspace cache so the timeline shows the new frame on the next refresh.
          </div>
        </div>
        <div className="edit-media-modal-footer">
          <button type="button" className="edit-media-modal-cancel" onClick={onClose} disabled={busy}>Cancel</button>
          <button
            type="button"
            className="edit-media-modal-apply"
            data-testid="add-frame-apply"
            onClick={apply}
            disabled={busy || !prompt.trim()}
          >{busy ? 'Generating…' : 'Generate candidate'}</button>
        </div>
      </div>
    </div>
  );
}
