// Outline review panel for the skeleton (outline) gate.
//
// Phase 1 review parks the pipeline at the `skeleton_review` checkpoint.
// This panel makes the outline the reviewable artifact: story premise,
// entity counts, narrative spine (Q4), and — G-H1 — a three-level tree
// Scenes → Beats → Cameras with Gate A (per-scene, auto S0) and Gate B
// (full graph) controls.
//
// Data comes from `skeletonPlan.scenes` (flat legacy) and
// `skeletonPlan.outlineTree` (ontology tree). Flat scenes remain for
// shot-list / chat consumers; the tree is the Gate A/B surface.

import { useCallback, useEffect, useMemo, useState } from 'react';
import { API, type SpatialDirtyBanner, type SpatialDirtyResponse } from '../services/api';
import { useMorpheusStore } from '../store';
import type {
  NarrativeFinding,
  OutlineTree,
  OutlineTreeBeat,
  OutlineTreeCamera,
  OutlineTreeScene,
  Scene,
  StorySpine,
} from '../types';

function chipList(values: string[] | undefined, max: number): string[] {
  return (values ?? []).map((value) => String(value).trim()).filter(Boolean).slice(0, max);
}

function beatMetaLine(scene: Scene): string {
  return [
    scene.timeOfDay ? String(scene.timeOfDay) : '',
    scene.location || scene.locationId || '',
    scene.estimatedFrames ? `${scene.estimatedFrames} frame${scene.estimatedFrames === 1 ? '' : 's'}` : '',
  ].filter(Boolean).join(' · ');
}

function sectionCount(plan: { outlineSections?: Array<{ kind?: string; items?: unknown[] }> } | null | undefined, kind: string): number {
  const section = plan?.outlineSections?.find((entry) => entry.kind === kind);
  return Array.isArray(section?.items) ? section.items.length : 0;
}

// Graph-era beats have no authored summary; the workspace synthesizes a
// "dusk Location: loc_x" description that just echoes the meta line. Hide
// that echo so the card reads once.
function isRedundantDescription(scene: Scene): boolean {
  const description = (scene.description || '').trim().toLowerCase();
  if (!description) return true;
  const time = String(scene.timeOfDay || '').trim().toLowerCase();
  const location = String(scene.location || scene.locationId || '').trim().toLowerCase();
  const echo = [time, location ? `location: ${location}` : ''].filter(Boolean).join(' ');
  return description === echo || description === time || description === location;
}

function beatHeading(scene: Scene): string {
  const heading = (scene.title || scene.heading || '').trim();
  if (!heading || heading === scene.id || /^(scene_)?beat_?\d+$/i.test(heading)) return '';
  return heading;
}

function entryExitLine(scene: Scene): string {
  const entry = String(scene.entryState || scene.entryConditions || '').trim();
  const exit = String(scene.exitState || scene.exitConditions || '').trim();
  if (!entry && !exit) return '';
  if (entry && exit) return `In: ${entry} → Out: ${exit}`;
  if (entry) return `In: ${entry}`;
  return `Out: ${exit}`;
}

function spineHasContent(spine: StorySpine | null | undefined): boolean {
  if (!spine) return false;
  return Boolean(
    (spine.logline && spine.logline.trim()) ||
      (spine.throughline && spine.throughline.trim()) ||
      (Array.isArray(spine.arc) && spine.arc.some((a) => String(a || '').trim())),
  );
}

function findingTone(severity?: string): string {
  if (severity === 'warning') return 'outline-finding-warning';
  if (severity === 'info') return 'outline-finding-info';
  return 'outline-finding-advisory';
}

function gateALabel(status?: string): string {
  if (status === 'approved') return 'Gate A approved';
  return 'Gate A pending';
}

function gateBLabel(status?: string): string {
  if (status === 'approved') return 'Gate B approved';
  if (status === 'skipped_spatial') return 'Gate B — spatial skipped';
  return 'Gate B pending';
}

function scopeChip(status?: string): string {
  const s = (status || 'none').toLowerCase();
  if (s === 'draft') return 'S0 draft';
  if (s === 'skipped') return 'S0 skipped';
  if (s === 'superseded') return 'S0 superseded';
  if (s === 'stale') return 'S0 stale';
  if (s === 'none' || !s) return 'S0 none';
  return `S0 ${s}`;
}

function CameraLeaf({ camera }: { camera: OutlineTreeCamera }) {
  const act = camera.actFrame;
  const hasPov = Boolean(act?.hasPovPreview || act?.povPath);
  const isHero =
    camera.isHeroCamera === true ||
    camera.rank === 1 ||
    (camera.includeInVideo !== false && (camera.rank == null || Number(camera.rank) === 1));
  return (
    <li className="outline-tree-camera" data-testid={`outline-camera-${camera.id}`}>
      <span className="outline-tree-camera-rank">Cam {camera.localFrame ?? camera.rank ?? '·'}</span>
      <span className="outline-tree-camera-title">{camera.title || camera.id}</span>
      {isHero ? (
        <span
          className="outline-tree-meta-chip outline-tree-hero-badge"
          data-testid={`outline-camera-hero-${camera.id}`}
        >
          hero
        </span>
      ) : (
        <span
          className="outline-tree-meta-chip outline-tree-coverage-badge"
          data-testid={`outline-camera-coverage-${camera.id}`}
        >
          coverage
        </span>
      )}
      {camera.shotType ? <span className="outline-tree-meta-chip">{camera.shotType}</span> : null}
      {hasPov ? (
        <span
          className="outline-tree-pov"
          data-testid={`outline-camera-pov-${camera.id}`}
          title={act?.povPath || 'POV preview'}
        >
          POV
          {act?.povPath ? (
            <span className="outline-tree-pov-path">{act.povPath}</span>
          ) : null}
        </span>
      ) : (
        <span className="outline-tree-meta-chip muted">no act POV</span>
      )}
    </li>
  );
}

function BeatBranch({ beat }: { beat: OutlineTreeBeat }) {
  const cameras = beat.cameras ?? [];
  return (
    <li className="outline-tree-beat" data-testid={`outline-tree-beat-${beat.id}`}>
      <div className="outline-tree-beat-head">
        <span className="outline-artifact-kicker">
          Beat {beat.number}
          {beat.virtual ? ' · virtual' : ''}
        </span>
        <strong>{beat.title || beat.id}</strong>
        {beat.beatIntent ? <p className="outline-beat-intent">{beat.beatIntent}</p> : null}
        <div className="outline-artifact-counts">
          <span>{cameras.length} camera{cameras.length === 1 ? '' : 's'}</span>
          {beat.locationId ? <span>{beat.locationId}</span> : null}
        </div>
      </div>
      {cameras.length > 0 ? (
        <ul className="outline-tree-camera-list" data-testid={`outline-cameras-${beat.id}`}>
          {cameras.map((camera) => (
            <CameraLeaf key={camera.id} camera={camera} />
          ))}
        </ul>
      ) : (
        <p className="outline-tree-empty">No camera shells yet</p>
      )}
    </li>
  );
}

function SceneBranch({
  scene,
  busy,
  onApproveGateA,
}: {
  scene: OutlineTreeScene;
  busy: boolean;
  onApproveGateA: (sceneId: string) => void;
}) {
  const beats = scene.beats ?? [];
  const gateA = scene.gateA;
  const approved = gateA?.status === 'approved';
  return (
    <div className="outline-tree-scene" data-testid={`outline-tree-scene-${scene.id}`}>
      <div className="outline-tree-scene-head">
        <div>
          <span className="outline-artifact-kicker">Scene {scene.number}</span>
          <strong>{scene.title || scene.id}</strong>
          {scene.sceneIntent ? <p className="outline-beat-intent">{scene.sceneIntent}</p> : null}
          <div className="outline-artifact-counts">
            <span>{scene.beatCount ?? beats.length} beat{(scene.beatCount ?? beats.length) === 1 ? '' : 's'}</span>
            <span>{scene.cameraCount ?? 0} camera{(scene.cameraCount ?? 0) === 1 ? '' : 's'}</span>
            {scene.locationId ? <span>{scene.locationId}</span> : null}
            <span data-testid={`outline-gate-a-status-${scene.id}`}>{gateALabel(gateA?.status)}</span>
            <span data-testid={`outline-s0-status-${scene.id}`}>{scopeChip(gateA?.mapcogScopeStatus)}</span>
          </div>
          {(gateA?.warnings?.length ?? 0) > 0 ? (
            <ul className="outline-tree-warnings" data-testid={`outline-gate-a-warnings-${scene.id}`}>
              {gateA!.warnings!.slice(0, 3).map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}
        </div>
        <button
          type="button"
          className="outline-gate-btn"
          data-testid={`outline-gate-a-approve-${scene.id}`}
          disabled={busy || approved}
          onClick={() => onApproveGateA(scene.id)}
          title="Approve scene (Gate A) — auto-runs MapCog S0 scope draft"
        >
          {approved ? 'Approved' : 'Approve scene · Gate A'}
        </button>
      </div>
      <ul className="outline-tree-beat-list">
        {beats.map((beat) => (
          <BeatBranch key={beat.id} beat={beat} />
        ))}
      </ul>
    </div>
  );
}

export function OutlineReview() {
  const { skeletonPlan, currentProject, setSkeletonPlan, hydrateWorkspace } = useMorpheusStore();
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [spatialDirty, setSpatialDirty] = useState<SpatialDirtyResponse | null>(null);

  const scenes = skeletonPlan?.scenes ?? [];
  const tree: OutlineTree | null = skeletonPlan?.outlineTree ?? null;
  const treeScenes = tree?.scenes ?? [];
  const hasTree = treeScenes.length > 0;

  const summary = skeletonPlan?.summary ?? skeletonPlan?.bible?.summary;
  const castCount = summary?.entityCounts?.cast || skeletonPlan?.bible?.cast?.length || sectionCount(skeletonPlan, 'cast');
  const locationCount = summary?.entityCounts?.locations || skeletonPlan?.bible?.locations?.length || sectionCount(skeletonPlan, 'locations');
  const propCount = summary?.entityCounts?.props || skeletonPlan?.bible?.props?.length || sectionCount(skeletonPlan, 'props');
  const spine = skeletonPlan?.storySpine ?? null;
  const findings: NarrativeFinding[] = skeletonPlan?.narrativeFindings ?? [];
  const advisoryCount = skeletonPlan?.narrativeAdvisoryCount ?? findings.filter((f) => f.severity === 'advisory' || f.severity === 'warning').length;

  const gateB = tree?.gateB ?? skeletonPlan?.spatialGates?.gateB;
  const levelLine = useMemo(() => {
    if (!hasTree) return null;
    return `${tree?.sceneCount ?? treeScenes.length} scenes · ${tree?.beatCount ?? 0} beats · ${tree?.cameraCount ?? 0} cameras`;
  }, [hasTree, tree, treeScenes.length]);

  const projectId = currentProject?.id;

  const refreshSpatialDirty = useCallback(async () => {
    if (!projectId) {
      setSpatialDirty(null);
      return;
    }
    try {
      const res = await API.spatialGates.getDirty(projectId);
      setSpatialDirty(res);
    } catch {
      // Non-blocking: dirty panel is advisory
      setSpatialDirty(null);
    }
  }, [projectId]);

  useEffect(() => {
    void refreshSpatialDirty();
  }, [refreshSpatialDirty, gateB?.status, gateB?.worldVersion]);

  const mergeTreeIntoPlan = useCallback(
    (nextTree: OutlineTree | null | undefined) => {
      if (!nextTree || !skeletonPlan) return;
      setSkeletonPlan({
        ...skeletonPlan,
        outlineTree: nextTree,
        spatialGates: {
          ...(skeletonPlan.spatialGates || {}),
          gateB: nextTree.gateB,
          levels: nextTree.levels,
        },
      });
    },
    [setSkeletonPlan, skeletonPlan],
  );

  const onApproveGateA = useCallback(
    async (sceneId: string) => {
      if (!projectId) {
        setError('No project selected');
        return;
      }
      setError(null);
      setBusyKey(`a:${sceneId}`);
      try {
        const res = await API.spatialGates.approveScene(projectId, sceneId);
        if (res.outlineTree) {
          mergeTreeIntoPlan(res.outlineTree);
        }
        if (res.snapshot && typeof hydrateWorkspace === 'function') {
          hydrateWorkspace(res.snapshot);
        } else if (!res.outlineTree) {
          // Refresh skeleton plan if tree missing from response
          const plan = await API.skeleton.get(projectId);
          setSkeletonPlan(plan);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Gate A approve failed');
      } finally {
        setBusyKey(null);
      }
    },
    [projectId, mergeTreeIntoPlan, hydrateWorkspace, setSkeletonPlan],
  );

  const onApproveGateB = useCallback(async () => {
    if (!projectId) {
      setError('No project selected');
      return;
    }
    setError(null);
    setBusyKey('b');
    try {
      const res = await API.spatialGates.approveGraph(projectId);
      if (res.outlineTree) {
        mergeTreeIntoPlan(res.outlineTree);
      }
      if (res.snapshot && typeof hydrateWorkspace === 'function') {
        hydrateWorkspace(res.snapshot);
      } else if (!res.outlineTree) {
        const plan = await API.skeleton.get(projectId);
        setSkeletonPlan(plan);
      }
      await refreshSpatialDirty();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gate B approve failed');
    } finally {
      setBusyKey(null);
    }
  }, [projectId, mergeTreeIntoPlan, hydrateWorkspace, setSkeletonPlan, refreshSpatialDirty]);

  const onResolveSpatialDirty = useCallback(
    async (kind: 'place' | 'camera' | 'world') => {
      if (!projectId) {
        setError('No project selected');
        return;
      }
      setError(null);
      setBusyKey(`dirty:${kind}`);
      try {
        await API.spatialGates.resolveDirty(projectId, {
          kind,
          confirmWorld: kind === 'world',
        });
        await refreshSpatialDirty();
      } catch (err) {
        setError(err instanceof Error ? err.message : `Spatial ${kind} resolve failed`);
      } finally {
        setBusyKey(null);
      }
    },
    [projectId, refreshSpatialDirty],
  );

  const dirtyBanners: SpatialDirtyBanner[] = spatialDirty?.banners ?? [];
  const placeDirtyN = spatialDirty?.state?.placeDirtyFrames?.length ?? 0;
  const cameraDirtyN = spatialDirty?.state?.cameraDirtyFrames?.length ?? 0;
  const worldStale = Boolean(spatialDirty?.state?.worldStale);

  if (scenes.length === 0 && !hasTree) {
    return null;
  }

  return (
    <div className="outline-artifact-review" data-testid="outline-review">
      <div className="outline-artifact-summary">
        <div>
          <span className="outline-artifact-kicker">Outline</span>
          <h3>{summary?.storyPremise || spine?.logline || 'Story outline'}</h3>
          {summary?.arcSummary ? <p>{summary.arcSummary}</p> : null}
        </div>
        <div className="outline-artifact-counts">
          {hasTree && levelLine ? (
            <span data-testid="outline-tree-counts">{levelLine}</span>
          ) : (
            <span>{scenes.length} beat{scenes.length === 1 ? '' : 's'}</span>
          )}
          <span>{castCount} cast</span>
          <span>{locationCount} locations</span>
          <span>{propCount} props</span>
          {advisoryCount > 0 ? (
            <span data-testid="outline-advisory-count">{advisoryCount} advisory</span>
          ) : null}
        </div>
        {summary?.thematicThroughLines?.length ? (
          <div className="outline-artifact-themes">
            {summary.thematicThroughLines.slice(0, 4).map((theme) => (
              <span key={theme}>{theme}</span>
            ))}
          </div>
        ) : null}
      </div>

      {spineHasContent(spine) ? (
        <div className="outline-artifact-panel" data-testid="outline-story-spine">
          <span className="outline-artifact-kicker">Story spine</span>
          {spine?.logline ? <p><strong>Logline.</strong> {spine.logline}</p> : null}
          {Array.isArray(spine?.arc) && spine!.arc!.length > 0 ? (
            <ol className="outline-spine-arc">
              {spine!.arc!.map((movement, index) => (
                <li key={`arc-${index}`}>{movement}</li>
              ))}
            </ol>
          ) : null}
          {spine?.throughline ? <p><strong>Throughline.</strong> {spine.throughline}</p> : null}
        </div>
      ) : null}

      {findings.length > 0 ? (
        <div className="outline-artifact-panel" data-testid="outline-narrative-findings">
          <span className="outline-artifact-kicker">Narrative checks (advisory)</span>
          <ul className="outline-findings-list">
            {findings.slice(0, 12).map((finding) => (
              <li
                key={finding.id || finding.message}
                className={findingTone(finding.severity)}
                data-finding-kind={finding.kind || ''}
              >
                {finding.message || finding.kind}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {error ? (
        <div className="outline-artifact-panel outline-gate-error" data-testid="outline-gate-error">
          {error}
        </div>
      ) : null}

      {/* Primary: narrative chapters → beats (agent-editable showcase) */}
      {hasTree ? (
        <div className="outline-narrative" data-testid="outline-tree" data-levels="scene,beat">
          <div className="outline-narrative-intro">
            <span className="outline-artifact-kicker">Story outline</span>
            <p>
              Chapters and beats Morpheus can revise in chat — rosters, intent, and what happens.
              Expand a chapter to review its beats.
            </p>
          </div>
          <div className="outline-narrative-list">
            {treeScenes.map((scene, sceneIndex) => {
              const beats = scene.beats ?? [];
              const cast = chipList(scene.castPresent, 6);
              const sceneBlurb = String(scene.sceneIntent || scene.whatHappens || '')
                .replace(/\s+/g, ' ')
                .trim();
              return (
                <details
                  key={scene.id}
                  className="outline-narrative-scene"
                  data-testid={`outline-tree-scene-${scene.id}`}
                  open={sceneIndex === 0}
                >
                  <summary className="outline-narrative-scene-head">
                    <span className="outline-artifact-kicker">
                      Scene {scene.number}
                      {scene.locationId
                        ? ` · ${String(scene.locationId).replace(/^loc_/, '').replace(/_/g, ' ')}`
                        : ''}
                    </span>
                    <strong>{scene.title || scene.id}</strong>
                    {sceneBlurb ? (
                      <p className="outline-narrative-blurb">
                        {sceneBlurb.length > 180 ? `${sceneBlurb.slice(0, 179).trimEnd()}…` : sceneBlurb}
                      </p>
                    ) : null}
                    <div className="outline-artifact-counts">
                      <span>
                        {beats.length} beat{beats.length === 1 ? '' : 's'}
                      </span>
                      {cast.map((name) => (
                        <span key={`${scene.id}-cast-${name}`}>
                          {name.replace(/^cast_/, '').replace(/_/g, ' ')}
                        </span>
                      ))}
                    </div>
                  </summary>
                  <ol className="outline-narrative-beat-list">
                    {beats.map((beat) => {
                      const raw = [
                        beat.whatHappens,
                        beat.proseSpan,
                        beat.beatIntent,
                        beat.line,
                      ]
                        .map((v) => String(v || '').replace(/\s+/g, ' ').trim())
                        .find((v) => v.length >= 36) ||
                        String(beat.whatHappens || beat.beatIntent || beat.line || '')
                          .replace(/\s+/g, ' ')
                          .trim();
                      const preview =
                        raw.length > 220 ? `${raw.slice(0, 219).trimEnd()}…` : raw;
                      return (
                        <li
                          key={beat.id}
                          className="outline-narrative-beat"
                          data-testid={`outline-tree-beat-${beat.id}`}
                        >
                          <span className="outline-artifact-kicker">Beat {beat.number}</span>
                          <strong>{beat.title || beat.id}</strong>
                          {preview ? <p>{preview}</p> : null}
                          <div className="outline-artifact-themes">
                            {(beat.castPresent || []).slice(0, 5).map((name) => (
                              <span key={`${beat.id}-${name}`}>
                                {String(name).replace(/^cast_/, '').replace(/_/g, ' ')}
                              </span>
                            ))}
                            {beat.locationId ? (
                              <span>
                                {String(beat.locationId).replace(/^loc_/, '').replace(/_/g, ' ')}
                              </span>
                            ) : null}
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                </details>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="outline-scene-pack-list">
          {scenes.map((scene) => (
            <div key={scene.id} className="outline-scene-pack" data-testid={`outline-beat-${scene.id}`}>
              <span className="outline-artifact-kicker">Beat {scene.number}</span>
              {beatHeading(scene) ? <strong>{beatHeading(scene)}</strong> : null}
              {scene.beatIntent ? <p className="outline-beat-intent">{scene.beatIntent}</p> : null}
              {!isRedundantDescription(scene) ? <p>{scene.description}</p> : null}
              {entryExitLine(scene) ? (
                <p className="outline-entry-exit" data-testid={`outline-entry-exit-${scene.id}`}>
                  {entryExitLine(scene)}
                </p>
              ) : null}
              <div className="outline-artifact-counts">
                {beatMetaLine(scene) ? <span>{beatMetaLine(scene)}</span> : null}
              </div>
              {chipList(scene.characters, 6).length > 0 ? (
                <div className="outline-artifact-themes">
                  {chipList(scene.characters, 6).map((name) => (
                    <span key={`${scene.id}-cast-${name}`}>{name}</span>
                  ))}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}

      {/* Secondary: production gates (collapsed by default via details) */}
      <details className="outline-artifact-panel outline-gates-details" data-testid="outline-gate-b">
        <summary className="outline-gates-summary">
          <span className="outline-artifact-kicker">Production gates</span>
          <strong data-testid="outline-gate-b-status">{gateBLabel(gateB?.status)}</strong>
          <span className="outline-artifact-counts">
            {hasTree && levelLine ? <span data-testid="outline-tree-counts">{levelLine}</span> : null}
          </span>
        </summary>
        <div className="outline-tree-scene-head" style={{ marginTop: 10 }}>
          <div>
            <div className="outline-artifact-counts">
              <span>Gate A per scene · auto S0</span>
              {gateB?.worldVersion ? (
                <span data-testid="outline-world-version">world {gateB.worldVersion}</span>
              ) : (
                <span data-testid="outline-world-version">no world pin</span>
              )}
            </div>
          </div>
          <button
            type="button"
            className="outline-gate-btn outline-gate-b-btn"
            data-testid="outline-gate-b-approve"
            disabled={busyKey === 'b' || gateB?.status === 'approved' || gateB?.status === 'skipped_spatial'}
            onClick={() => void onApproveGateB()}
          >
            {gateB?.status === 'approved' || gateB?.status === 'skipped_spatial'
              ? 'Graph gate done'
              : 'Approve graph · Gate B'}
          </button>
        </div>
        {hasTree ? (
          <div className="outline-tree-scene-list" style={{ marginTop: 12 }}>
            {treeScenes.map((scene) => (
              <SceneBranch
                key={`gate-${scene.id}`}
                scene={scene}
                busy={busyKey === `a:${scene.id}` || busyKey === 'b'}
                onApproveGateA={(id) => void onApproveGateA(id)}
              />
            ))}
          </div>
        ) : null}
        {(dirtyBanners.length > 0 || placeDirtyN > 0 || cameraDirtyN > 0 || worldStale) ? (
          <div className="outline-spatial-dirty-panel" data-testid="outline-spatial-dirty" style={{ marginTop: 12 }}>
            <span className="outline-artifact-kicker">Spatial dirty</span>
            <div className="outline-artifact-counts" style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
              <button
                type="button"
                className="outline-gate-btn"
                data-testid="outline-spatial-resolve-camera"
                disabled={busyKey !== null || cameraDirtyN === 0}
                onClick={() => void onResolveSpatialDirty('camera')}
              >
                {busyKey === 'dirty:camera' ? 'Resolving…' : `Resolve camera (${cameraDirtyN})`}
              </button>
              <button
                type="button"
                className="outline-gate-btn"
                data-testid="outline-spatial-resolve-place"
                disabled={busyKey !== null || placeDirtyN === 0}
                onClick={() => void onResolveSpatialDirty('place')}
              >
                {busyKey === 'dirty:place' ? 'Resolving…' : `Resolve place (${placeDirtyN})`}
              </button>
              <button
                type="button"
                className="outline-gate-btn"
                data-testid="outline-spatial-resolve-world"
                disabled={busyKey !== null || !worldStale}
                onClick={() => void onResolveSpatialDirty('world')}
              >
                {busyKey === 'dirty:world' ? 'Rebuilding…' : 'Confirm world rebuild'}
              </button>
            </div>
          </div>
        ) : null}
      </details>
    </div>
  );
}
