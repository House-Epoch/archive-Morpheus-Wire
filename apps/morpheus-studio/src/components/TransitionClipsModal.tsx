// TransitionClipsModal — gap-tool T action.
// Dispatches Replicate bytedance/seedance-2.0-fast to generate an
// AI-driven organic transition between two adjacent clips, using the
// last frame of the left and first frame of the right as anchors. A
// hidden instruction prompt is baked in by the skill; this modal only
// surfaces optional additional direction + the duration choice.

import { useCallback, useEffect, useState } from 'react';

import { transitionClips } from '../services/mediaTools';
import { useOverlayLock } from '../hooks/useOverlayLock';


interface Props {
  projectId: string;
  leftFrameId: string;
  rightFrameId: string;
  onSuccess: (outputRelPath: string) => void;
  onClose: () => void;
}


export function TransitionClipsModal({ projectId, leftFrameId, rightFrameId, onSuccess, onClose }: Props) {
  useOverlayLock('transition-clips', true);

  // -1 = let seedance choose ("recommended time" from the hidden prompt).
  // Otherwise clamp 4..15 — the model's accepted range.
  const [autoDuration, setAutoDuration] = useState(true);
  const [seconds, setSeconds] = useState(6);
  const [userPrompt, setUserPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) { e.preventDefault(); onClose(); }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [busy, onClose]);

  const apply = useCallback(async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await transitionClips(projectId, {
        left_frame_id: leftFrameId,
        right_frame_id: rightFrameId,
        duration_seconds: autoDuration ? -1 : seconds,
        user_prompt: userPrompt.trim() || undefined,
      });
      onSuccess(result.transition_rel_path);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [projectId, leftFrameId, rightFrameId, autoDuration, seconds, userPrompt, busy, onSuccess]);

  return (
    <div
      className="edit-media-modal-backdrop"
      data-testid="transition-clips-modal"
      onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}
    >
      <div className="edit-media-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">Transition {leftFrameId} → {rightFrameId}</span>
          <button type="button" className="edit-media-modal-close" onClick={onClose} disabled={busy}>✕</button>
        </div>
        <div className="edit-media-modal-body">
          <label className="extend-clip-field">
            <span className="extend-clip-field-label">Duration</span>
            <label className="transition-auto-toggle">
              <input
                type="checkbox"
                checked={autoDuration}
                onChange={(e) => setAutoDuration(e.target.checked)}
                disabled={busy}
                data-testid="transition-clips-auto-duration"
              />
              <span>Let model choose (recommended)</span>
            </label>
          </label>
          {!autoDuration ? (
            <label className="extend-clip-field">
              <span className="extend-clip-field-label">Seconds</span>
              <input
                type="number"
                min={4}
                max={15}
                step={1}
                value={seconds}
                onChange={(e) => setSeconds(Math.max(4, Math.min(15, Number(e.target.value) || 6)))}
                disabled={busy}
                data-testid="transition-clips-seconds"
                className="extend-clip-seconds-input"
              />
              <span className="extend-clip-field-hint">4–15 s</span>
            </label>
          ) : null}
          <textarea
            className="edit-media-modal-prompt"
            data-testid="transition-clips-prompt"
            value={userPrompt}
            onChange={(e) => setUserPrompt(e.target.value)}
            placeholder="Optional additional direction (e.g. 'hold the eye-line', 'drift camera left'). The base prompt about organic flow is already baked in."
            disabled={busy}
            rows={4}
          />
          {error ? (
            <div className="edit-media-modal-error" data-testid="transition-clips-error">{error}</div>
          ) : null}
          {busy ? (
            <div className="extend-clip-hint">Seedance is generating the transition — usually 30–90s.</div>
          ) : (
            <div className="extend-clip-hint">
              Renders an AI transition via <code>bytedance/seedance-2.0-fast</code> using the last frame of the left clip and the first frame of the right clip as anchors. The output is split at the midpoint and woven into both source clips so the transition sits in between them in the timeline (left clip gains the first half as a tail, right clip gains the second half as a head). The original clips are archived to the revert stack.
            </div>
          )}
        </div>
        <div className="edit-media-modal-footer">
          <button type="button" className="edit-media-modal-cancel" onClick={onClose} disabled={busy}>Cancel</button>
          <button
            type="button"
            className="edit-media-modal-apply"
            data-testid="transition-clips-apply"
            onClick={apply}
            disabled={busy}
          >{busy ? 'Generating…' : 'Generate transition'}</button>
        </div>
      </div>
    </div>
  );
}
