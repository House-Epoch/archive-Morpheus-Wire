import { useEffect, useState } from 'react';
import { durationSourceLabel } from './timingLabels';

export type VoiceSelection = { voice_id: string; voice_type: 'preset' | 'element'; name: string };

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
    duration_source: 'user_edit';
  };
};

const MODE_OPTIONS: Array<{ id: TimeAnchorMode; label: string; hint: string }> = [
  {
    id: 'opus_context',
    label: 'Story estimate',
    hint: 'Estimated duration',
  },
  {
    id: 'supplied_audio',
    label: 'Supplied Audio',
    hint: 'Locked to supplied audio',
  },
  {
    id: 'audio_first_tts',
    label: 'Generate Audio First',
    hint: 'Measured TTS audio duration',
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
  onGenerateAudioFirst?: (tpId: string, voice: VoiceSelection) => void | Promise<void>;
  onLoadVoices?: (cursor?: string) => Promise<{ voices: VoiceSelection[]; next_cursor?: string | null }>;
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
  onSelectTp,
  onPatchTimePoint,
  onGenerateAudioFirst,
  onLoadVoices,
}: Props) {
  const activeTp = timePoints.find((tp) => tp.tp_id === selectedTpId) ?? timePoints[0] ?? null;
  const [draftDuration, setDraftDuration] = useState<string>(() =>
    activeTp ? String(activeTp.duration_seconds) : '4',
  );
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<TimeAnchorMode>('opus_context');
  const [voices, setVoices] = useState<VoiceSelection[]>([]);
  const [voiceIndex, selectVoice] = useState('');
  const [voiceCursor, setVoiceCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeTp) {
      setDraftDuration(String(activeTp.duration_seconds));
      setMode(activeTp.timeAnchorMode);
      setError(null);
    }
  }, [activeTp?.tp_id, activeTp?.duration_seconds]);

  if (!activeTp) {
    return (
      <section className="st-approve" data-testid="time-anchor-controls">
        <strong>Timing &amp; audio anchor</strong>
        <p className="splash-hint">No time points</p>
      </section>
    );
  }

  const commitPatch = async (duration: number) => {
    setBusy(true);
    setError(null);
    try {
      await onPatchTimePoint({
        operation: 'story.patchTimePoint',
        projectId,
        outputWorkspaceId: outputWorkspaceId ?? null,
        tpId: activeTp.tp_id,
        patch: { duration_seconds: Number(duration.toFixed(3)), duration_source: 'user_edit' },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Duration update failed.');
    } finally {
      setBusy(false);
    }
  };

  const loadVoices = async (cursor?: string) => {
    if (!onLoadVoices) return;
    setBusy(true);
    setError(null);
    try {
      const page = await onLoadVoices(cursor);
      setVoices((previous) => cursor ? [...previous, ...page.voices] : page.voices);
      setVoiceCursor(page.next_cursor ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Voice catalog unavailable.');
    } finally {
      setBusy(false);
    }
  };

  const handleNumericBlur = () => {
    const parsed = Number(draftDuration);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError('Enter a duration greater than 0 seconds.');
      return;
    }
    if (Math.abs(parsed - activeTp.duration_seconds) > 0.001) {
      void commitPatch(parsed);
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
                  #{tp.ordinal} {tp.label || tp.tp_id} ({tp.duration_seconds}s)
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span style={{ fontSize: 12, opacity: 0.8 }}>
            #{activeTp.ordinal} {activeTp.label || activeTp.tp_id}
          </span>
        )}
      </div>

      <div role="radiogroup" aria-label="Time anchor mode" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {MODE_OPTIONS.map((opt) => {
          const active = mode === opt.id;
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
              onClick={() => {
                setMode(opt.id);
                if (opt.id === 'audio_first_tts' && voices.length === 0) void loadVoices();
              }}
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
            disabled={busy || activeTp.duration_source === 'measured_audio'}
            data-testid="time-anchor-duration-slider"
            onChange={(e) => {
              const val = Number(e.target.value);
              setDraftDuration(String(val));
              void commitPatch(val);
            }}
          />
          <input
            type="number"
            min={0.1}
            step={0.1}
            value={draftDuration}
            disabled={busy || activeTp.duration_source === 'measured_audio'}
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
            {durationSourceLabel(activeTp.duration_source)}
          </span>
        </div>

        {mode === 'supplied_audio' && activeTp.audio_anchor_asset_id ? (
          <span title="Measured from the uploaded track">Audio timing locked</span>
        ) : null}

        {mode === 'audio_first_tts' ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <label>
              Voice{' '}
              <select value={voiceIndex} onChange={(event) => selectVoice(event.target.value)} disabled={busy}>
                <option value="">Choose voice</option>
                {voices.map((voice, index) => (
                  <option key={voice.voice_type + voice.voice_id} value={index}>{voice.name}</option>
                ))}
              </select>
            </label>
            {voiceCursor ? (
              <button type="button" className="cc-btn-quiet" disabled={busy} onClick={() => void loadVoices(voiceCursor)}>
                More voices
              </button>
            ) : null}
            <button
              type="button"
              className="splash-button"
              disabled={busy || !onGenerateAudioFirst || voiceIndex === ''}
              data-testid="time-anchor-generate-tts"
              onClick={() => {
                const voice = voiceIndex === '' ? null : voices[Number(voiceIndex)];
                if (!onGenerateAudioFirst || !voice) return;
                setBusy(true);
                Promise.resolve(onGenerateAudioFirst(activeTp.tp_id, voice))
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
