import { useState, type FormEvent } from 'react';
import type { SpatialBlockingInput, SpatialStateV2 } from './v2Api';

type Props = {
  scenes: Array<{ sceneId: string; title: string; summary?: string }>;
  spatial: SpatialStateV2 | null;
  busyAction: string | null;
  onBuildPrevis: (plan: SpatialBlockingInput) => Promise<void>;
  selectedBeat?: string | null;
  onPatchScene: (patch: Record<string, unknown>) => Promise<void>;
  onCheckScene: () => Promise<void>;
  onRenderCaptures: () => Promise<void>;
  onOpenStoryScene: (sceneId: string) => void;
};

export function DestinationScenes({
  scenes,
  spatial,
  busyAction,
  onBuildPrevis,
  selectedBeat,
  onPatchScene,
  onCheckScene,
  onRenderCaptures,
  onOpenStoryScene,
}: Props) {
  const [direction, setDirection] = useState('');
  const [propName, setPropName] = useState('');
  const [camLabel, setCamLabel] = useState('');
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handlePatch = async (e: FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    const patch: Record<string, unknown> = {};
    if (propName.trim()) patch.addProp = propName.trim();
    if (camLabel.trim()) patch.cameraLabel = camLabel.trim();
    if (Object.keys(patch).length === 0) return;
    try {
      await onPatchScene(patch);
      setPropName('');
      setCamLabel('');
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Patch failed');
    }
  };

  const check = spatial?.checkReport;
  const assets = spatial?.assets;

  return (
    <section
      data-testid="dest-view-scenes"
      style={{ display: 'grid', gap: 12, padding: '0 12px 12px', minWidth: 0 }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h3 style={{ margin: 0, color: '#f4f6fa' }}>Scenes</h3>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <label>
            Screen direction{' '}
            <select value={direction} onChange={(event) => setDirection(event.target.value)}>
              <option value="">Choose direction</option>
              <option value="left_to_right">Left to right</option>
              <option value="right_to_left">Right to left</option>
            </select>
          </label>
          <button
            type="button"
            className="splash-button"
            data-testid="spatial-build-btn"
            disabled={busyAction === 'spatial-build' || !direction}
            onClick={() => {
              const blocking: SpatialBlockingInput['blocking'] = direction === 'left_to_right'
                ? { from: [8, 6], to: [4, 6] }
                : { from: [4, 6], to: [8, 6] };
              void onBuildPrevis({ tpId: selectedBeat ?? undefined, blocking })
                .catch((error) => setErrMsg(error instanceof Error ? error.message : 'Build failed'));
            }}
          >
            {busyAction === 'spatial-build' ? 'Building 3D…' : 'Build scene'}
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="spatial-check-btn"
            disabled={busyAction === 'spatial-check'}
            onClick={() => void onCheckScene().catch((e) => setErrMsg(e instanceof Error ? e.message : 'Check failed'))}
          >
            Check scene
          </button>
          <button
            type="button"
            className="splash-button"
            data-testid="spatial-render-btn"
            disabled={busyAction === 'spatial-render'}
            onClick={() => void onRenderCaptures().catch((e) => setErrMsg(e instanceof Error ? e.message : 'Render failed'))}
          >
            {busyAction === 'spatial-render' ? 'Rendering…' : 'Render Previs Captures'}
          </button>
        </div>
      </div>

      {errMsg ? <p className="splash-error" role="alert" style={{ margin: 0 }}>{errMsg}</p> : null}

      {/* 7-Stage Pipeline Status */}
      <div
        data-testid="spatial-stages-strip"
        style={{
          display: 'flex',
          gap: 6,
          flexWrap: 'wrap',
          padding: 10,
          borderRadius: 10,
          background: '#0f1529',
          border: '1px solid rgba(155, 170, 255, 0.24)',
        }}
      >
        {(spatial?.stages ?? []).map((st, idx) => {
          const ok = st.status === 'built' || st.status === 'patched' || st.status === 'passed';
          return (
            <span
              key={st.stage}
              data-testid={`spatial-stage-${idx + 1}`}
              style={{
                fontSize: 12,
                padding: '4px 10px',
                borderRadius: 999,
                border: `1px solid ${ok ? '#b5f1d1' : 'rgba(155, 170, 255, 0.3)'}`,
                color: ok ? '#b5f1d1' : '#b9c6ff',
                background: '#0b1020',
              }}
            >
              {st.stage} · {st.status}
            </span>
          );
        })}
      </div>

      {/* 3-Stage CheckReport Badges */}
      {check ? (
        <div
          data-testid="spatial-check-report"
          style={{
            padding: 12,
            borderRadius: 10,
            background: '#0f1529',
            border: `1px solid ${check.passed ? '#b5f1d1' : '#ff9f9f'}`,
            display: 'grid',
            gap: 8,
          }}
        >
          <strong style={{ color: '#f4f6fa' }}>
            Scene checks · {check.passed ? 'Passed' : check.rendered?.status === 'not_run' ? 'Capture pending' : 'Review needed'}
          </strong>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 12 }}>
            <span style={{ padding: '3px 9px', borderRadius: 999, background: '#0b1020', color: check.static?.passed !== false ? '#b5f1d1' : '#ff9f9f', border: '1px solid rgba(155,170,255,0.25)' }}>
              Static: {check.static?.status}
            </span>
            <span style={{ padding: '3px 9px', borderRadius: 999, background: '#0b1020', color: check.sampled_state?.passed !== false ? '#b5f1d1' : '#ff9f9f', border: '1px solid rgba(155,170,255,0.25)' }}>
              Motion sample: {check.sampled_state?.status}
            </span>
            <span style={{ padding: '3px 9px', borderRadius: 999, background: '#0b1020', color: check.rendered?.passed !== false ? '#b5f1d1' : '#ff9f9f', border: '1px solid rgba(155,170,255,0.25)' }}>
              {check.rendered?.status === 'not_run'
                ? 'Frame checks pending'
                : `Visible subject ${check.rendered?.subjectInFramePct ?? '—'}% · Dead frames ${check.rendered?.deadFrames ?? '—'}`}
            </span>
          </div>
        </div>
      ) : null}

      {/* Incremental amend_scene_graph Patch Form */}
      <form
        onSubmit={(e) => void handlePatch(e)}
        data-testid="spatial-patch-form"
        style={{
          padding: 12,
          borderRadius: 10,
          background: '#0f1529',
          border: '1px solid rgba(155, 170, 255, 0.24)',
          display: 'grid',
          gap: 8,
        }}
      >
        <strong style={{ color: '#f4f6fa' }}>Incremental Patch (amend_scene_graph)</strong>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            type="text"
            value={propName}
            aria-label="Add prop to scene"
            placeholder="Prop name"
            data-testid="spatial-patch-prop-input"
            onChange={(e) => setPropName(e.target.value)}
            style={{ flex: '1 1 160px', minWidth: 0, background: '#0b1020', color: '#f4f6fa', border: '1px solid rgba(155,170,255,0.35)', borderRadius: 6, padding: '6px 8px' }}
          />
          <input
            type="text"
            value={camLabel}
            aria-label="Update camera label"
            placeholder="Camera framing"
            data-testid="spatial-patch-cam-input"
            onChange={(e) => setCamLabel(e.target.value)}
            style={{ flex: '1 1 160px', minWidth: 0, background: '#0b1020', color: '#f4f6fa', border: '1px solid rgba(155,170,255,0.35)', borderRadius: 6, padding: '6px 8px' }}
          />
          <button
            type="submit"
            className="cc-btn-quiet"
            data-testid="spatial-patch-submit"
            disabled={busyAction === 'spatial-patch'}
          >
            Apply Patch
          </button>
        </div>
        {spatial?.scene_jsx ? (
          <pre
            data-testid="spatial-scene-jsx"
            style={{
              margin: 0,
              padding: 8,
              borderRadius: 6,
              background: '#05070b',
              color: '#b9c6ff',
              fontSize: 11,
              overflowX: 'auto',
              maxWidth: '100%',
            }}
          >
            {spatial.scene_jsx}
          </pre>
        ) : null}
      </form>

      {/* Rendered Spatial Captures: @image1 Actor-Free Grid, Blocking Still, Previs MP4 */}
      {assets?.locationGrid || assets?.blockingStill || assets?.previsVideo ? (
        <div
          data-testid="spatial-captures-grid"
          style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}
        >
          {assets.locationGrid ? (
            <figure style={{ margin: 0, padding: 10, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)' }}>
              <figcaption style={{ fontSize: 12, fontWeight: 600, color: '#8df0ff', marginBottom: 6 }}>
                Location grid
              </figcaption>
              <img
                src={assets.locationGrid.url}
                alt="Actor-free 3D location capture grid"
                data-testid="spatial-location-grid-img"
                style={{ width: '100%', height: 'auto', borderRadius: 6, display: 'block' }}
              />
            </figure>
          ) : null}

          {assets.blockingStill ? (
            <figure style={{ margin: 0, padding: 10, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)' }}>
              <figcaption style={{ fontSize: 12, fontWeight: 600, color: '#c4a6ff', marginBottom: 6 }}>
                Blocking still
              </figcaption>
              <img
                src={assets.blockingStill.url}
                alt="Per-shot 3D blocking still"
                data-testid="spatial-blocking-still-img"
                style={{ width: '100%', height: 'auto', borderRadius: 6, display: 'block' }}
              />
            </figure>
          ) : null}

          {assets.previsVideo ? (
            <figure style={{ margin: 0, padding: 10, borderRadius: 10, background: '#0f1529', border: '1px solid rgba(155,170,255,0.24)' }}>
              <figcaption style={{ fontSize: 12, fontWeight: 600, color: '#b5f1d1', marginBottom: 6 }}>
                Per-Shot 3D Previs MP4
              </figcaption>
              <video
                controls
                preload="metadata"
                src={assets.previsVideo.url}
                data-testid="spatial-previs-video"
                style={{ width: '100%', height: 'auto', borderRadius: 6, display: 'block', background: '#05070b' }}
              />
            </figure>
          ) : null}
        </div>
      ) : null}

      {/* Story Scenes List */}
      {scenes.length ? (
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
          {scenes.map((sc) => (
            <li key={sc.sceneId} style={{ padding: 10, borderRadius: 8, background: '#0f1529', border: '1px solid rgba(155,170,255,0.2)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <strong style={{ color: '#f4f6fa' }}>{sc.title}</strong>
                <button
                  type="button"
                  className="cc-btn-quiet"
                  onClick={() => onOpenStoryScene(sc.sceneId)}
                >
                  Open in Story
                </button>
              </div>
              {sc.summary ? <p style={{ margin: '4px 0 0', fontSize: 13, color: '#b9c6ff' }}>{sc.summary}</p> : null}
            </li>
          ))}
        </ul>
      ) : (
        <p style={{ margin: 0, color: '#b9c6ff' }}>No scenes</p>
      )}
    </section>
  );
}
