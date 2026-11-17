import { useEffect, useState } from 'react';

export type TimeAnchorMode = 'opus_context' | 'supplied_audio' | 'audio_first_tts';

export type TimePointAnchorItem = {
  tp_id: string;
  ordinal: number;
  label?: string;
  duration_seconds: number;
  duration_source: 'model_estimate' | 'user_edit' | 'workspace_override' | 'measured_audio' | 'media_observed';
  timeAnchorMode: TimeAnchorMode;
  audio_anchor_asset_id?: string | null;
  duration_range?: [number, number];
  timing_group_ref?: string | null;
};

export type PatchTimePointPayload = {
  operation: 'story.patchTimePoint';
  projectId: string;
  outputWorkspaceId?: string | null;
  tpId: string;
  patch: {
    duration_seconds: number;
    duration_source: TimePointAnchorItem['duration_source'];
    timeAnchorMode: TimeAnchorMode;
    audio_anchor_asset_id?: string | null;
  };
};

const MODE_OPTIONS: Array<{ id: TimeAnchorMode; label: string; hint: string }> = [
  {
    id: 'opus_context',
    label: 'Opus Context Duration',
    hint: 'Duration estimated from story pacing and dialogue length.',
  },
  {
    id: 'supplied_audio',
    label: 'Supplied Audio',
    hint: 'Lock timing to an uploaded or selected audio file before generating visuals.',
  },
  {
    id: 'audio_first_tts',
    label: 'Generate Audio First',
    hint: 'Generate spoken dialogue with Text2Speech v2 first to lock measured duration.',
  },
];

type Props = {
  projectId: string;
  outputWorkspaceId?: string | null;
  timePoints: TimePointAnchorItem[];
  selectedTpId?: string | null;
  audioAssets?: Array<{ assetId: string; label: string; durationSeconds?: number }>;
  onSelectTp?: (tpId: string) => void;
  onPatchTimePoint: (cmd: PatchTimePointPayload) => void | Promise<void>;
  onGenerateAudioFirst?: (tpId: string) => void | Promise<void>;
};

/**
 * Dual Time-Anchor & mutable `tp.duration_seconds` controls.
 * Supports switching between Opus Context Duration, Supplied Audio, and Generate Audio First (TTS),
 * and dragging/editing fluid `tp.duration_seconds` via `story.patchTimePoint`.
 */
export function TimeAnchorControls({
  projectId,
  outputWorkspaceId,
  timePoints,
  selectedTpId,
  audioAssets = [],
  onSelectTp,
  onPatchTimePoint,
  onGenerateAudioFirst,
}: Props) {
  const activeTp = timePoints.find((tp) => tp.tp_id === selectedTpId) ?? timePoints[0] ?? null;
  const [draftDuration, setDraftDuration] = useState<string>(() =>
    activeTp ? String(activeTp.duration_seconds) : '4',
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeTp) {
      setDraftDuration(String(activeTp.duration_seconds));
      setError(null);
    }
  }, [activeTp?.tp_id, activeTp?.duration_seconds]);

  if (!activeTp) {
    return (
      <section className="st-approve" data-testid="time-anchor-controls">
        <strong>Timing &amp; audio anchor</strong>
        <p className="splash-hint">No time points are available for this selection yet.</p>
      </section>
    );
  }

  const commitPatch = async (next: {
    duration_seconds?: number;
    duration_source?: TimePointAnchorItem['duration_source'];
    timeAnchorMode?: TimeAnchorMode;
    audio_anchor_asset_id?: string | null;
  }) => {
    const duration = next.duration_seconds ?? activeTp.duration_seconds;
    if (!Number.isFinite(duration) || duration <= 0) {
      setError('Duration must be greater than 0 seconds.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onPatchTimePoint({
        operation: 'story.patchTimePoint',
        projectId,
        outputWorkspaceId: outputWorkspaceId ?? null,
        tpId: activeTp.tp_id,
        patch: {
          duration_seconds: Number(duration.toFixed(3)),
          duration_source: next.duration_source ?? activeTp.duration_source,
          timeAnchorMode: next.timeAnchorMode ?? activeTp.timeAnchorMode,
          audio_anchor_asset_id:
            next.audio_anchor_asset_id !== undefined
              ? next.audio_anchor_asset_id
              : activeTp.audio_anchor_asset_id ?? null,
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update time point duration.');
    } finally {
      setBusy(false);
    }
  };

  const handleModeSwitch = (mode: TimeAnchorMode) => {
    const source: TimePointAnchorItem['duration_source'] =
      mode === 'opus_context'
        ? 'model_estimate'
        : activeTp.audio_anchor_asset_id
          ? 'measured_audio'
          : activeTp.duration_source;
    void commitPatch({ timeAnchorMode: mode, duration_source: source });
  };

  const handleNumericBlur = () => {
    const parsed = Number(draftDuration);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError('Enter a duration greater than 0 seconds.');
      return;
    }
    if (Math.abs(parsed - activeTp.duration_seconds) > 0.001) {
      void commitPatch({ duration_seconds: parsed, duration_source: 'user_edit' });
    }
  };

  return (
    <section
      className="st-approve"
      aria-label="Time anchor controls"
      data-testid="time-anchor-controls"
      style={{ display: 'grid', gap: 10, padding: 12, borderRadius: 10 }}
    >
      <div className="st-card-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <strong>Time anchor &amp; duration</strong>
        {timePoints.length > 1 ? (
          <label style={{ fontSize: 12 }}>
            <span style={{ marginRight: 6 }}>Beat:</span>
            <select
              value={activeTp.tp_id}
              data-testid="time-anchor-tp-select"
              onChange={(e) => onSelectTp?.(e.target.value)}
            >
              {timePoints.map((tp) => (
                <option key={tp.tp_id} value={tp.tp_id}>
                  #{tp.ordinal + 1} {tp.label || tp.tp_id} ({tp.duration_seconds}s)
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span style={{ fontSize: 12, opacity: 0.8 }}>
            #{activeTp.ordinal + 1} {activeTp.label || activeTp.tp_id}
          </span>
        )}
      </div>

      <div role="radiogroup" aria-label="Time anchor mode" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {MODE_OPTIONS.map((opt) => {
          const active = activeTp.timeAnchorMode === opt.id;
          return (
            <button
              key={opt.id}
              type="button"
              role="radio"
              aria-checked={active}
              className={active ? 'splash-button' : 'cc-btn-quiet'}
              disabled={busy}
              data-testid={`time-anchor-mode-${opt.id}`}
              title={opt.hint}
              onClick={() => handleModeSwitch(opt.id)}
            >
              {opt.label}
            </button>
          );
        })}
      </div>

      <div style={{ display: 'grid', gap: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <label htmlFor={`tp-slider-${activeTp.tp_id}`} style={{ fontSize: 13 }}>
            Duration (s):
          </label>
          <input
            id={`tp-slider-${activeTp.tp_id}`}
            type="range"
            min={0.5}
            max={60}
            step={0.25}
            value={Math.min(60, Math.max(0.5, Number(draftDuration) || activeTp.duration_seconds))}
            disabled={busy}
            data-testid="time-anchor-duration-slider"
            onChange={(e) => {
              const val = Number(e.target.value);
              setDraftDuration(String(val));
              void commitPatch({ duration_seconds: val, duration_source: 'user_edit' });
            }}
          />
          <input
            type="number"
            min={0.1}
            step={0.1}
            value={draftDuration}
            disabled={busy}
            aria-label="Duration in seconds"
            data-testid="time-anchor-duration-input"
            style={{ width: 76 }}
            onChange={(e) => setDraftDuration(e.target.value)}
            onBlur={handleNumericBlur}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleNumericBlur();
            }}
          />
          <span style={{ fontSize: 12, opacity: 0.8 }} data-testid="time-anchor-source">
            Source: {activeTp.duration_source}
          </span>
        </div>

        {activeTp.timeAnchorMode === 'supplied_audio' ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <label style={{ fontSize: 13 }}>
              <span>Supplied audio: </span>
              <select
                value={activeTp.audio_anchor_asset_id ?? ''}
                disabled={busy}
                data-testid="time-anchor-supplied-select"
                onChange={(e) => {
                  const assetId = e.target.value || null;
                  const found = audioAssets.find((a) => a.assetId === assetId);
                  void commitPatch({
                    timeAnchorMode: 'supplied_audio',
                    audio_anchor_asset_id: assetId,
                    ...(found?.durationSeconds
                      ? { duration_seconds: found.durationSeconds, duration_source: 'measured_audio' as const }
                      : {}),
                  });
                }}
              >
                <option value="">Select supplied audio…</option>
                {audioAssets.map((a) => (
                  <option key={a.assetId} value={a.assetId}>
                    {a.label}{a.durationSeconds ? ` (${a.durationSeconds}s)` : ''}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : null}

        {activeTp.timeAnchorMode === 'audio_first_tts' ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="splash-button"
              disabled={busy || !onGenerateAudioFirst}
              data-testid="time-anchor-generate-tts"
              onClick={() => {
                if (!onGenerateAudioFirst) return;
                setBusy(true);
                Promise.resolve(onGenerateAudioFirst(activeTp.tp_id))
                  .catch((err) => setError(err instanceof Error ? err.message : 'TTS generation failed.'))
                  .finally(() => setBusy(false));
              }}
            >
              {busy ? 'Generating audio…' : 'Generate Audio First (Text2Speech v2)'}
            </button>
            {activeTp.audio_anchor_asset_id ? (
              <span style={{ fontSize: 12, opacity: 0.85 }} data-testid="time-anchor-locked-audio">
                Locked audio: {activeTp.audio_anchor_asset_id}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      {error ? <p className="splash-error" role="alert" data-testid="time-anchor-error">{error}</p> : null}
    </section>
  );
}
