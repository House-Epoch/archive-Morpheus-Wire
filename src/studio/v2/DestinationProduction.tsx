import { useEffect, useState } from 'react';
import { TimeAnchorControls, type VoiceSelection, type PatchTimePointPayload, type TimePointAnchorItem } from './TimeAnchorControls';
import { ComicFlipbookPlayer, type ComicBalloonPatchItem, type ComicFlipbookData } from './ComicFlipbookPlayer';
import type { ShotPacketV2, SpatialStateV2, VideoQualityRow } from './v2Api';

type Props = {
  projectId: string;
  outputWorkspaceId: string | null;
  selectedShotId: string | null;
  timePoints: TimePointAnchorItem[];
  spatial: SpatialStateV2 | null;
  higgsfieldConnected?: boolean;
  videoGate: {
    resolution: '480p' | '720p' | '1080p';
    duration_seconds: number;
    approved: boolean;
    approval_token: string | null;
  } | null;
  videoQualityTable: VideoQualityRow[];
  shotPackets: ShotPacketV2[];
  generations: Array<{
    generation_id: string;
    kind: string;
    status?: 'in_progress' | 'completed' | 'failed';
    dry_run: boolean;
    mimeType?: string;
    model_or_endpoint?: string;
    provider_job_id?: string;
    url?: string;
    failure_reason?: string;
    created_at: string;
  }>;
  flipbook: ComicFlipbookData | null;
  balloonPatches: ComicBalloonPatchItem[];
  busyAction: string | null;
  onSelectTp: (tpId: string) => void;
  onPatchTimePoint: (cmd: PatchTimePointPayload) => Promise<void>;
  onGenerateAudioFirst?: (tpId: string, voice: VoiceSelection) => Promise<void>;
  onLoadVoices?: (cursor?: string) => Promise<{ voices: VoiceSelection[]; next_cursor?: string | null }>;
  onApproveVideoGate: (payload: { resolution: '480p' | '720p' | '1080p'; duration_seconds: number }) => Promise<void>;
  onCompileShot: (payload: { medium: string; tpId?: string; continuityMode: string }) => Promise<void>;
  onDispatchGenerate: (payload: { kind: 'image' | 'storyboard' | 'video' | 'comic_page'; dryRun: boolean; live?: boolean; async?: boolean; approvalToken?: string | null }) => Promise<void>;
  onPollGeneration?: (payload: { generationId?: string; providerJobId?: string; requestId?: string }) => Promise<void>;
  onSaveBalloonPatch?: (patch: ComicBalloonPatchItem) => Promise<void>;
  onBuildFlipbook: () => Promise<void>;
};

export function DestinationProduction({
  projectId,
  outputWorkspaceId,
  selectedShotId,
  timePoints,
  spatial,
  higgsfieldConnected = false,
  videoGate,
  videoQualityTable,
  shotPackets,
  generations,
  flipbook,
  balloonPatches,
  busyAction,
  onSelectTp,
  onPatchTimePoint,
  onGenerateAudioFirst,
  onLoadVoices,
  onApproveVideoGate,
  onCompileShot,
  onDispatchGenerate,
  onPollGeneration,
  onSaveBalloonPatch,
  onBuildFlipbook,
}: Props) {
  const [resolution, setResolution] = useState<'480p' | '720p' | '1080p'>(videoGate?.resolution ?? '720p');
  const [medium, setMedium] = useState<string>('film_cut');
  const [continuityMode, setContinuityMode] = useState<string>('starts');
  const [liveMode, setLiveMode] = useState<boolean>(higgsfieldConnected);
  const [gateError, setGateError] = useState<string | null>(null);

  useEffect(() => {
    if (higgsfieldConnected) setLiveMode(true);
  }, [higgsfieldConnected]);

  const pendingGenId = generations.find((g) => g.status === 'in_progress')?.generation_id ?? null;
  useEffect(() => {
    if (!pendingGenId || !onPollGeneration) return;
    const timer = setInterval(() => {
      void onPollGeneration({ generationId: pendingGenId }).catch(() => undefined);
    }, 3500);
    return () => clearInterval(timer);
  }, [pendingGenId, onPollGeneration]);

  const activeTp = timePoints.find((t) => t.tp_id === selectedShotId) ?? timePoints[0] ?? null;
  const dur = activeTp?.duration_seconds ?? videoGate?.duration_seconds ?? 5;

  const hasCheck = Boolean(spatial?.checkReport?.passed);
  const hasLocGrid = Boolean(spatial?.assets?.locationGrid);
  const requiresVideoPrevis = ['film_cut', 'trailer', 'music_video'].includes(medium);
  const hasPrevisMedia = requiresVideoPrevis
    ? Boolean(spatial?.assets?.previsVideo)
    : Boolean(spatial?.assets?.blockingStill);
  const gate3dLocked = !(hasCheck && hasLocGrid && hasPrevisMedia);

  const latestPacket = shotPackets[0] ?? null;
  const rows: VideoQualityRow[] = videoQualityTable.length
    ? videoQualityTable
    : [
        { resolution: '480p', credits_per_second: 3, duration_seconds: dur, total_credits: 3 * dur, estimated_usd: Number((3 * dur * 0.015).toFixed(2)), selected: resolution === '480p' },
        { resolution: '720p', credits_per_second: 6, duration_seconds: dur, total_credits: 6 * dur, estimated_usd: Number((6 * dur * 0.015).toFixed(2)), selected: resolution === '720p' },
        { resolution: '1080p', credits_per_second: 10, duration_seconds: dur, total_credits: 10 * dur, estimated_usd: Number((10 * dur * 0.015).toFixed(2)), selected: resolution === '1080p' },
      ];

  const runAction = async (fn: () => Promise<void>) => {
    setGateError(null);
    try {
      await fn();
    } catch (err) {
      setGateError(err instanceof Error ? err.message : 'Action failed');
    }
  };

  return (
    <section
      data-testid="dest-view-production"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      {/* Hard 3D Gate Lock Indicator */}
      <div
        data-testid="production-3d-gate-banner"
        style={{
          padding: 10,
          borderRadius: 10,
          background: '#0f1529',
          border: `1px solid ${gate3dLocked ? '#ff9f9f' : '#b5f1d1'}`,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
          flexWrap: 'wrap',
        }}
      >
        <div>
          <strong style={{ color: gate3dLocked ? '#ff9f9f' : '#b5f1d1' }}>
            {gate3dLocked ? 'Scene grounding needed' : 'Scene grounding ready'}
          </strong>
          <div style={{ fontSize: 12, color: '#b9c6ff' }}>
            Scene check: {hasCheck ? 'passed' : 'pending'} · Location: {hasLocGrid ? 'ready' : 'pending'} · Previs: {hasPrevisMedia ? 'ready' : 'pending'}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select
            aria-label="Production medium"
            data-testid="production-medium-select"
            value={medium}
            onChange={(e) => setMedium(e.target.value)}
            style={{ background: '#0b1020', color: '#f4f6fa', border: '1px solid rgba(155,170,255,0.35)', borderRadius: 6, padding: '5px 8px' }}
          >
            <option value="film_cut">Film cut</option>
            <option value="trailer">Trailer</option>
            <option value="music_video">Music video</option>
            <option value="storyboard">Storyboard</option>
            <option value="comic_book">Comic book</option>
          </select>
          <select
            aria-label="Continuity mode"
            data-testid="production-continuity-select"
            value={continuityMode}
            onChange={(e) => setContinuityMode(e.target.value)}
            style={{ background: '#0b1020', color: '#f4f6fa', border: '1px solid rgba(155,170,255,0.35)', borderRadius: 6, padding: '5px 8px' }}
          >
            <option value="starts">starts</option>
            <option value="continues">continues</option>
            <option value="closes">closes</option>
          </select>
        </div>
      </div>

      {gateError ? (
        <p className="splash-error" role="alert" data-testid="production-gate-error" style={{ margin: 0 }}>
          {gateError}
        </p>
      ) : null}

      {/* One Human Gate Video Quality Table */}
      <div
        data-testid="production-video-quality-gate"
        style={{
          padding: 12,
          borderRadius: 10,
          background: '#0f1529',
          border: '1px solid rgba(155,170,255,0.24)',
          display: 'grid',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <strong style={{ color: '#f4f6fa' }}>One Human Gate · Video Quality Table</strong>
          <span
            data-testid="video-gate-status"
            style={{ fontSize: 12, fontWeight: 700, color: videoGate?.approved ? '#b5f1d1' : '#ffd58a' }}
          >
            {videoGate?.approved ? `Approved (${videoGate.resolution})` : 'Approval required before video'}
          </span>
        </div>

        <div style={{ overflowX: 'auto', maxWidth: '100%' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, color: '#f4f6fa' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid rgba(155,170,255,0.25)', textAlign: 'left', color: '#b9c6ff' }}>
                <th style={{ padding: '6px 8px' }}>Quality</th>
                <th style={{ padding: '6px 8px' }}>Rate (cr/s)</th>
                <th style={{ padding: '6px 8px' }}>Duration</th>
                <th style={{ padding: '6px 8px' }}>Total (cr)</th>
                <th style={{ padding: '6px 8px' }}>Est. USD</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr
                  key={r.resolution}
                  data-testid={`quality-row-${r.resolution}`}
                  onClick={() => setResolution(r.resolution)}
                  style={{
                    cursor: 'pointer',
                    background: resolution === r.resolution ? 'rgba(141, 240, 255, 0.12)' : 'transparent',
                    borderBottom: '1px solid rgba(155,170,255,0.12)',
                  }}
                >
                  <td style={{ padding: '6px 8px' }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                      <input
                        type="radio"
                        name="video-quality-tier"
                        checked={resolution === r.resolution}
                        onChange={() => setResolution(r.resolution)}
                      />
                      <strong>{r.resolution}</strong>
                    </label>
                  </td>
                  <td style={{ padding: '6px 8px' }}>{r.credits_per_second}</td>
                  <td style={{ padding: '6px 8px' }}>{dur}s</td>
                  <td style={{ padding: '6px 8px' }}>{Math.round(r.credits_per_second * dur * 100) / 100}</td>
                  <td style={{ padding: '6px 8px' }}>${(r.credits_per_second * dur * 0.015).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <label
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '4px 10px',
              borderRadius: 6,
              background: liveMode ? 'rgba(181, 241, 209, 0.16)' : '#0b1020',
              border: '1px solid rgba(155,170,255,0.3)',
              color: '#f4f6fa',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            <input
              type="checkbox"
              data-testid="production-live-toggle"
              checked={liveMode}
              onChange={(e) => setLiveMode(e.target.checked)}
            />
            <span>{liveMode ? 'Live BYO Mode' : 'Dry Run ($0 preview)'}</span>
          </label>
          <button
            type="button"
            className="splash-button"
            data-testid="approve-video-gate-btn"
            disabled={busyAction === 'video-gate'}
            onClick={() => void runAction(() => onApproveVideoGate({ resolution, duration_seconds: dur }))}
          >
            Approve {resolution} Video Gate
          </button>
          <button
            type="button"
            className="splash-button"
            data-testid="compile-shot-btn"
            disabled={busyAction === 'compile-shot'}
            onClick={() => void runAction(() => onCompileShot({ medium, tpId: activeTp?.tp_id, continuityMode }))}
          >
            Prepare shot
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="generate-image-btn"
            disabled={busyAction === 'generate'}
            onClick={() => void runAction(() => onDispatchGenerate({ kind: 'image', dryRun: !liveMode, live: liveMode }))}
          >
            {busyAction === 'generate' ? 'Generating…' : 'Generate Image'}
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="generate-storyboard-btn"
            disabled={busyAction === 'generate'}
            onClick={() => void runAction(() => onDispatchGenerate({ kind: 'storyboard', dryRun: !liveMode, live: liveMode }))}
          >
            Generate Storyboard
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="generate-video-btn"
            disabled={busyAction === 'generate'}
            onClick={() =>
              void runAction(() =>
                onDispatchGenerate({ kind: 'video', dryRun: !liveMode, live: liveMode, async: liveMode, approvalToken: videoGate?.approval_token }),
              )
            }
          >
            Generate Video
          </button>
        </div>
      </div>

      {/* 5-Group Slot Strip & 7-Part Prompt Inspector */}
      {latestPacket ? (
        <div
          data-testid="production-7part-inspector"
          style={{
            padding: 12,
            borderRadius: 10,
            background: '#0f1529',
            border: '1px solid rgba(155,170,255,0.24)',
            display: 'grid',
            gap: 10,
          }}
        >
          <strong style={{ color: '#f4f6fa' }}>
            Shot direction
          </strong>
          <div data-testid="production-slot-strip" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {latestPacket.slot_strip.map((slot) => (
              <span
                key={`${slot.slot}-${slot.role}`}
                style={{
                  fontSize: 12,
                  padding: '4px 8px',
                  borderRadius: 6,
                  background: slot.banner.includes('STYLE') || slot.banner.includes('PREVIOUS') ? '#ffd400' : '#0b1020',
                  color: slot.banner.includes('STYLE') || slot.banner.includes('PREVIOUS') ? '#0b0e14' : '#f4f6fa',
                  border: '1px solid rgba(155,170,255,0.3)',
                }}
              >
                <strong>{slot.slot}</strong> {slot.role} [{slot.banner}]
              </span>
            ))}
          </div>

          <ol style={{ margin: 0, paddingLeft: 0, listStyle: 'none', display: 'grid', gap: 4, fontSize: 13, color: '#e4e8f4' }}>
            <li><strong>1. Camera:</strong> {latestPacket.seven_parts.camera}</li>
            <li><strong>2. Composition:</strong> {latestPacket.seven_parts.composition}</li>
            <li><strong>3. Moment (Ambience):</strong> {latestPacket.seven_parts.moment_ambience}</li>
            <li><strong>4. Action (Movement):</strong> {latestPacket.seven_parts.action_movement}</li>
            <li><strong>5. Performance:</strong> {latestPacket.seven_parts.performance}</li>
            <li><strong>6. Dialogue and vocals:</strong> {latestPacket.seven_parts.dialogue_and_vocals}</li>
            <li><strong>7. Grade (Color):</strong> {latestPacket.seven_parts.grade_color}</li>
          </ol>

          <div
            data-testid="production-decoupling-instruction"
            style={{ padding: 8, borderRadius: 6, background: '#05070b', color: '#8df0ff', fontSize: 12 }}
          >
            {latestPacket.decoupling_instruction}
          </div>
          {latestPacket.continuity_instruction ? (
            <div style={{ padding: 8, borderRadius: 6, background: '#ffd400', color: '#0b0e14', fontSize: 12, fontWeight: 700 }}>
              {latestPacket.continuity_instruction}
            </div>
          ) : null}
          {latestPacket.audio_timing_instruction ? (
            <div style={{ padding: 8, borderRadius: 6, background: '#05070b', color: '#b5f1d1', fontSize: 12 }}>
              {latestPacket.audio_timing_instruction}
            </div>
          ) : null}
        </div>
      ) : null}

      {generations.length > 0 ? (
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          {generations.slice(0, 6).map((g) => {
            const isVideo = g.mimeType === 'video/mp4' || Boolean(g.url && g.url.endsWith('.mp4'));
            const inProg = g.status === 'in_progress';
            const failed = g.status === 'failed';
            return (
              <figure key={g.generation_id} style={{ margin: 0, padding: 8, borderRadius: 8, background: '#0f1529', border: '1px solid rgba(155,170,255,0.2)' }}>
                <figcaption style={{ fontSize: 12, color: inProg ? '#ffd58a' : failed ? '#ffb4b4' : '#8df0ff', marginBottom: 4 }}>
                  {g.kind} {g.dry_run ? '(preview)' : '(live)'} {inProg ? '· polling…' : failed ? '· failed' : ''}
                </figcaption>
                {inProg ? (
                  <div data-testid={`generation-pending-${g.kind}`} style={{ display: 'grid', gap: 6, width: 200 }}>
                    <span style={{ fontSize: 11, color: '#b9c6ff' }}>Job {g.provider_job_id || g.generation_id}</span>
                    {onPollGeneration ? (
                      <button
                        type="button"
                        className="cc-btn-quiet"
                        data-testid="poll-generation-btn"
                        disabled={busyAction === 'poll-gen'}
                        onClick={() => void runAction(() => onPollGeneration({ generationId: g.generation_id, providerJobId: g.provider_job_id }))}
                      >
                        Poll Status
                      </button>
                    ) : null}
                  </div>
                ) : failed ? (
                  <p style={{ margin: 0, fontSize: 11, color: '#ffb4b4', maxWidth: 200 }}>{g.failure_reason || 'Generation failed'}</p>
                ) : isVideo && g.url ? (
                  <video
                    controls
                    src={g.url}
                    data-testid={`generation-video-${g.kind}`}
                    style={{ width: 220, height: 'auto', borderRadius: 4, display: 'block' }}
                  />
                ) : g.url ? (
                  <img
                    src={g.url}
                    alt={`Generated ${g.kind}`}
                    data-testid={`generation-img-${g.kind}`}
                    style={{ width: 160, height: 'auto', borderRadius: 4, display: 'block' }}
                  />
                ) : null}
              </figure>
            );
          })}
        </div>
      ) : null}

      <TimeAnchorControls
        projectId={projectId}
        outputWorkspaceId={outputWorkspaceId}
        timePoints={timePoints}
        selectedTpId={selectedShotId}
        onSelectTp={onSelectTp}
        onPatchTimePoint={onPatchTimePoint}
        onGenerateAudioFirst={onGenerateAudioFirst}
        onLoadVoices={onLoadVoices}
      />

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <strong style={{ color: '#f4f6fa' }}>Comic Page Correction &amp; Voiced Flipbook MP4</strong>
        <button
          type="button"
          className="splash-button"
          data-testid="build-voiced-flipbook-btn"
          disabled={busyAction === 'flipbook'}
          onClick={() => void runAction(onBuildFlipbook)}
        >
          {busyAction === 'flipbook' ? 'Assembling MP4…' : 'Assemble Voiced Flipbook MP4'}
        </button>
      </div>

      {flipbook ? (
        <ComicFlipbookPlayer
          projectId={projectId}
          outputWorkspaceId={outputWorkspaceId ?? flipbook.outputWorkspaceId}
          flipbook={flipbook}
          balloonPatches={balloonPatches}
          onSaveBalloonPatch={onSaveBalloonPatch}
        />
      ) : null}
    </section>
  );
}
