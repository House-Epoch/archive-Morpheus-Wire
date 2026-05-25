// TransitionClipsModal — gap-tool T action. Renders an ffmpeg xfade
// preview between the two adjacent clips. Produces a standalone preview
// file in video/transitions/ — does not modify the source clips or
// timeline manifest (integration is a follow-up).

import { useCallback, useEffect, useState } from 'react';

import { transitionClips, type TransitionKind } from '../services/mediaTools';


const KINDS: Array<{ value: TransitionKind; label: string }> = [
  { value: 'fade',         label: 'Fade'          },
  { value: 'fadeblack',    label: 'Fade to black' },
  { value: 'fadewhite',    label: 'Fade to white' },
  { value: 'dissolve',     label: 'Dissolve'      },
  { value: 'circleopen',   label: 'Circle open'   },
  { value: 'circleclose',  label: 'Circle close'  },
  { value: 'wipeleft',     label: 'Wipe left'     },
  { value: 'wiperight',    label: 'Wipe right'    },
];


interface Props {
  projectId: string;
  leftFrameId: string;
  rightFrameId: string;
  onSuccess: (outputRelPath: string) => void;
  onClose: () => void;
}


export function TransitionClipsModal({ projectId, leftFrameId, rightFrameId, onSuccess, onClose }: Props) {
  const [kind, setKind] = useState<TransitionKind>('fade');
  const [durationMs, setDurationMs] = useState(500);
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
        kind,
        duration_ms: durationMs,
      });
      onSuccess(result.output_rel_path);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [projectId, leftFrameId, rightFrameId, kind, durationMs, busy, onSuccess]);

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
            <span className="extend-clip-field-label">Kind</span>
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as TransitionKind)}
              disabled={busy}
              data-testid="transition-clips-kind"
              className="extend-clip-seconds-input"
              style={{ width: 180 }}
            >
              {KINDS.map((k) => (
                <option key={k.value} value={k.value}>{k.label}</option>
              ))}
            </select>
          </label>
          <label className="extend-clip-field">
            <span className="extend-clip-field-label">Duration (ms)</span>
            <input
              type="number"
              min={100}
              max={2000}
              step={50}
              value={durationMs}
              onChange={(e) => setDurationMs(Math.max(100, Math.min(2000, Number(e.target.value) || 500)))}
              disabled={busy}
              data-testid="transition-clips-duration"
              className="extend-clip-seconds-input"
            />
            <span className="extend-clip-field-hint">100–2000 ms</span>
          </label>
          {error ? (
            <div className="edit-media-modal-error" data-testid="transition-clips-error">{error}</div>
          ) : null}
          {busy ? (
            <div className="extend-clip-hint">Rendering the crossfade with ffmpeg…</div>
          ) : (
            <div className="extend-clip-hint">
              Produces a preview clip at <code>video/transitions/…</code>. Timeline integration is a follow-up.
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
          >{busy ? 'Rendering…' : 'Render preview'}</button>
        </div>
      </div>
    </div>
  );
}
