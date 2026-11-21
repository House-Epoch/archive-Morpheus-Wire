// Spatial presentation/provenance adapter. The nested wireReport retains the shared
// registry contract; this display projection is not a new spatial wire namespace.
export const REQUIRED_SPATIAL_CHECKS = Object.freeze([
  'static.bounds_and_hierarchy', 'static.collisions_and_intersections', 'static.sightlines', 'static.motion_reachability',
  'sampled_state.keyframe_proxy_visibility', 'sampled_state.motion_continuity', 'sampled_state.zero_dead_frames',
  'rendered.subject_visibility', 'rendered.dead_frames', 'rendered.pixel_jump_audit',
]);

export function currentSpatialProbe(spatial, storyRevision, handle, candidate) {
  const provenance = spatial.captureProvenance;
  if (!candidate || candidate.revision !== spatial.revision || candidate.storyRevision !== storyRevision ||
      candidate.contentDigest !== handle.contentDigest || provenance?.contentDigest !== handle.contentDigest ||
      provenance?.sceneRevision !== spatial.revision || provenance?.storyRevision !== storyRevision ||
      candidate.captureId !== provenance?.captureId || provenance?.receipt?.terminalStatus !== 'complete' ||
      provenance?.receipt?.planDigest !== provenance?.planDigest) return null;
  const frames = candidate.frames;
  const fps = Number(candidate.fps);
  const duration = Number(spatial.duration_seconds);
  const interval = candidate.coveredInterval;
  if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(fps) || fps <= 0 ||
      !interval || interval.startT !== 0 || !Number.isFinite(interval.endT) || Math.abs(interval.endT - duration) > 0.002 ||
      !Array.isArray(frames) || frames.length < 2 || !frames[0] || !frames.at(-1) || frames[0].t < 0 || frames[0].t > 0.002 ||
      frames.at(-1).t + 1 / fps < duration - 0.002 || frames.at(-1).t >= duration + 0.002) return null;
  if (!frames.every((frame, index) => frame && Number.isFinite(frame.t) && (index === 0 ||
      Math.abs(frame.t - frames[index - 1].t - 1 / fps) <= 0.002))) return null;
  return candidate;
}

export function createSpatialRuntimePort(store) {
  const context = (invocation) => invocation.ownerContext ?? invocation.context ?? null;
  return {
    async getState(invocation) {
      const project = await store.loadProject(invocation.projectId, { userId: context(invocation)?.ownerAuthId });
      if (!project) throw Object.assign(new Error('spatial_project_not_found'), { status: 404 });
      return project.spatial;
    },
    async getMedia(invocation) {
      const project = await store.loadProject(invocation.projectId, { userId: context(invocation)?.ownerAuthId });
      const metadata = Object.values(project?.spatial?.assets ?? {}).find((asset) => asset?.assetId === invocation.assetId);
      if (!metadata) return null;
      const ownerContext = context(invocation);
      if (!ownerContext) throw Object.assign(new Error('spatial_owner_context_required'), { status: 503 });
      const media = await store.readAsset(invocation.projectId, invocation.assetId, ownerContext.ownerAuthId);
      if (!media) return null;
      if (metadata.sha256 && media.sha256 && metadata.sha256 !== media.sha256) {
        throw Object.assign(new Error('spatial_asset_digest_mismatch'), { status: 503 });
      }
      return { buffer: media.bytes, mimeType: media.mimeType ?? media.contentType };
    },
    buildPrevis: (invocation) => store.buildSpatialPrevis(invocation.projectId, { ...invocation.payload, requestId: invocation.requestId }, context(invocation)?.ownerAuthId),
    patchScene: (invocation) => store.patchSpatialScene(invocation.projectId, { ...invocation.payload, requestId: invocation.requestId ?? invocation.payload?.requestId }, context(invocation)?.ownerAuthId),
    checkScene: (invocation) => store.checkSpatialScene(invocation.projectId, { requestId: invocation.requestId }, context(invocation)?.ownerAuthId),
    async renderCapture(invocation) {
      const ownerContext = context(invocation);
      if (!ownerContext) throw Object.assign(new Error('spatial_owner_context_required'), { status: 503 });
      const output = await store.renderSpatialCaptures(invocation.projectId, { ownerContext }, ownerContext.ownerAuthId);
      return { ...output, blockingStills: [output.blockingStill], previsMp4s: [output.previsVideo] };
    },
  };
}

// Display only: derive the existing graph panel's fields from compiled engine
// state instead of adding an invented alcove, doorway or table to authored scenes.
export function projectSpatialSceneGraph(handle, state, engine) {
  const initial = engine.sample(handle, 0);
  const final = engine.sample(handle, handle.duration);
  const active = state.scopes[state.activeScopeId];
  const entries = Object.entries(state.scopes);
  return {
    projectionCoordinateSpace: 'scope_local',
    world: { id: state.bundleId, name: handle.sceneId,
      bounds: { width: active.w, depth: active.d, height: active.heightZ ?? 3 } },
    places: entries.map(([id, scope]) => ({ id, name: scope.title || id, within: scope.parent,
      bounds: { x: 0, y: 0, z: 0, w: scope.w, d: scope.d } })),
    openings: entries.flatMap(([scopeId, scope]) => (scope.frames || []).flatMap((frame) =>
      (frame.portals || []).map((portal, index) => ({ ...portal, id: portal.id || `${scopeId}:${frame.id}:${index}`, from: scopeId })))),
    dressing: entries.flatMap(([scopeId, scope]) => (scope.stickers || []).map((item) => ({
      id: item.id, name: item.name || item.id, place: scopeId, x: item.x, y: item.elevationZ ?? 0, z: item.y,
    }))),
    standIns: Object.entries(initial.actors).map(([id, actor]) => ({ id,
      name: handle.scene.cast.find((member) => member.id === id)?.name || id,
      x: actor.x, y: actor.z, z: actor.y })),
    motion: Object.entries(initial.actors).map(([id, actor]) => ({ actorId: id, summaryOnly: true,
      from: [actor.x, actor.z, actor.y], to: final.actors[id] ? [final.actors[id].x, final.actors[id].z, final.actors[id].y] : null,
      durationSeconds: handle.duration })),
    cameras: initial.cameraPose ? [{ id: 'active_camera', label: initial.cameraPose.source,
      position: [initial.cameraPose.x, initial.cameraPose.z, initial.cameraPose.y], pose: initial.cameraPose }] : [],
  };
}

export function projectSpatialCheck(wireReport, summary, { revision, provenance = null, authored = false } = {}) {
  const wire = wireReport ? JSON.parse(JSON.stringify(wireReport)) : null;
  const checks = wire?.checks ?? [];
  const requiredPassed = REQUIRED_SPATIAL_CHECKS.every((id) => checks.some((check) => check.checkId === id && check.result === 'passed'));
  const registered = provenance?.registrationStatus === 'registered';
  const passed = Boolean(authored && registered && summary?.ok && requiredPassed && summary?.diagnostics?.coverage?.renderedFullRate);
  const stageStatus = (stage) => {
    const rows = checks.filter((check) => check.stage === stage);
    return !rows.length || rows.some((check) => ['not_run', 'unsupported', 'inconclusive'].includes(check.result))
      ? 'not_run' : rows.some((check) => check.result === 'failed') ? 'fail' : 'pass';
  };
  return {
    viewKind: 'spatial_check_view', wireReport: wire,
    reportId: wire?.reportId ?? null, revision: wire?.sceneRevision ?? revision,
    policyVersion: wire?.policyVersion ?? null, completedStages: wire?.completedStages ?? [], checks,
    diagnostics: summary?.diagnostics ?? null, provenance, passed,
    qualification: { passed, authored, registered, requiredChecks: [...REQUIRED_SPATIAL_CHECKS],
      reason: !authored ? 'authored_spatial_blocking_required' : !registered ? 'registered_capture_evidence_required' :
        !requiredPassed ? 'spatial_check_coverage_incomplete' : !summary?.diagnostics?.coverage?.renderedFullRate ? 'spatial_frame_rate_incomplete' : !summary?.ok ? 'spatial_check_failed' : null },
    static: { ...(summary?.static ?? {}), status: stageStatus('static'), passed: stageStatus('static') === 'pass' },
    sampled_state: { ...(summary?.sampled_state ?? {}), status: stageStatus('sampled_state'), passed: stageStatus('sampled_state') === 'pass',
      keyframesChecked: summary?.sampled_state?.keyframes?.length ?? 0 },
    rendered: { ...(summary?.rendered ?? {}), status: stageStatus('rendered'), passed: stageStatus('rendered') === 'pass',
      minSubjectInFramePct: 60, zeroDeadFrames: checks.some((check) => check.checkId === 'rendered.dead_frames' && check.result === 'passed') && summary?.rendered?.deadFrames === 0 },
  };
}
