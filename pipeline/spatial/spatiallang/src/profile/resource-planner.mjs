/**
 * Low-RAM execution profile resource planner (Gate G / Phase 9).
 * Estimates costs from compile artifacts and fails BEFORE Scene IR is trusted
 * for browser allocation when a hard budget is exceeded.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const PROFILE_PATH = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '../../spec/spatiallang-web-lowram.profile.json',
);

let cachedProfile;

export function loadExecutionProfile(path = PROFILE_PATH) {
  if (path === PROFILE_PATH && cachedProfile) return cachedProfile;
  const profile = JSON.parse(readFileSync(path, 'utf8'));
  if (path === PROFILE_PATH) cachedProfile = profile;
  return profile;
}

/** Representative triangle counts for low-RAM primitive previews. */
export function estimatePrimitiveTriangles(primitive) {
  if (!primitive) return 12;
  if (primitive.shape === 'sphere') {
    const w = primitive.segments ?? 16;
    const h = primitive.segments == null ? 12 : Math.max(8, Math.round(w * 0.75));
    return 2 * w * (h - 1);
  }
  if (primitive.shape === 'cylinder') return (primitive.segments ?? 12) * 4; // side + two caps
  if (primitive.shape === 'cone') return (primitive.segments ?? 12) * 2; // side + base cap
  // box default
  return 12;
}

/** Match public/renderer.js materialKey so budgeted draw calls match browser groups. */
export function materialClassForPrimitive(primitive) {
  return String(primitive?.semanticId || '').includes('vehicle') ? 'vehicle' : 'standard';
}

/**
 * Unit prototype geometry is shared across differently-sized instances. Size,
 * radius, and height are applied by the browser instance matrix, so they must
 * not split geometry/draw-call groups here.
 */
export function geometryClassForPrimitive(primitive = {}) {
  const shape = primitive.shape || 'box';
  if (shape === 'sphere') {
    const widthSegments = primitive.segments ?? 16;
    const heightSegments = primitive.segments == null ? 12 : Math.max(8, Math.round(widthSegments * 0.75));
    return `sphere:${widthSegments}:${heightSegments}`;
  }
  if (shape === 'cylinder' || shape === 'cone') {
    return `${shape}:${primitive.segments ?? 12}`;
  }
  return 'box';
}

export function geometryMaterialKey(primitive) {
  return [
    geometryClassForPrimitive(primitive),
    primitive.color,
    primitive.opacity,
    primitive.wireframe,
    materialClassForPrimitive(primitive),
  ].join('|');
}

/** Opaque representative geometry participates in the one-light shadow pass. */
export function primitiveCastsShadow(primitive = {}) {
  return (primitive.opacity ?? 1) >= 0.99 && !primitive.wireframe;
}

/**
 * Build a resource plan from compile artifacts.
 * @returns {{ ok: boolean, profileId: string, estimates: object, violations: Array, budgets: object }}
 */
export function planResources({
  sourceBytes = 0,
  astNodes = 0,
  entities = 0,
  labels = 0,
  people = 0,
  primitives = [],
  frames = [],
  cameras = [],
  relations = [],
  profile = loadExecutionProfile(),
} = {}) {
  const budgets = profile.budgets || {};
  const uniqueKeys = new Set(primitives.map(geometryMaterialKey));
  // The browser always renders three uninstanced beauty-pass helpers in
  // addition to primitive groups: ground, minor grid, and major grid.
  const fixedBeautyDrawCalls = 3;
  const beautyDrawCalls = uniqueKeys.size + fixedBeautyDrawCalls;
  const shadowsEnabled =
    profile.render?.shadowsDefault === 'single-directional' &&
    (budgets.shadowCastingLights ?? 0) > 0;
  const shadowKeys = shadowsEnabled
    ? new Set(primitives.filter(primitiveCastsShadow).map(geometryMaterialKey))
    : new Set();
  const shadowDrawCalls = shadowKeys.size;
  const drawCalls = beautyDrawCalls + shadowDrawCalls;
  const residentTriangles = primitives.reduce((sum, p) => sum + estimatePrimitiveTriangles(p), 0);

  // Accounting aligned with current compiler estimates + profile multipliers.
  const metaMul = profile.memoryAccounting?.metadataObjectMultiplier ?? 2;
  // Keep the interactive default deliberately below the profile texture cap.
  // A quality-mode viewport can opt into its bounded high-resolution map, but
  // the planning estimate must match the default allocation.
  const shadowMapDimension = Math.min(
    profile.render?.shadowMapDefaultDimension ?? 512,
    budgets.textureDimension ?? 2048,
  );
  // Three r185 PCF shadows allocate a default RGBA8 render-target
  // texture plus an UnsignedInt depth texture. Budget both 4-byte attachments.
  const shadowMapColorBytes = shadowsEnabled ? shadowMapDimension * shadowMapDimension * 4 : 0;
  const shadowMapDepthBytes = shadowsEnabled ? shadowMapDimension * shadowMapDimension * 4 : 0;
  const shadowMapBytes = shadowMapColorBytes + shadowMapDepthBytes;
  const estimatedGpuBytes = uniqueKeys.size * 32768 + primitives.length * 96 + shadowMapBytes;
  const estimatedCpuBytes =
    (primitives.length * 256 + labels * 160 + entities * 384 + relations.length * 96) * metaMul;
  const combinedManagedBytes = estimatedCpuBytes + estimatedGpuBytes;
  // Transfer: JSON IR proxy (~ half of combined + source)
  const initialTransferBytes = Math.ceil(sourceBytes + estimatedCpuBytes * 0.15 + labels * 64);
  const bundleBytes = Math.ceil(initialTransferBytes + estimatedGpuBytes * 0.25);
  const labelCanvasBytes = Math.min(
    budgets.labelCanvasBytes ?? 10_485_760,
    Math.ceil((budgets.canvasWidth ?? 1920) * (budgets.canvasHeight ?? 1080) * 4 * 0.15),
  );
  // Timeline channels: actors across frames + camera tracks
  const actorIds = new Set();
  for (const frame of frames) {
    for (const actor of frame.actors || []) actorIds.add(actor.id);
  }
  const timelineChannels = actorIds.size + Math.min(cameras.length, 32) + relations.length;
  const previewOutputs = Math.max(1, cameras.length || 0);
  const riggedActors = people;

  const estimates = {
    sourceBytes,
    astNodes,
    expandedNodes: entities,
    entities,
    labels,
    people,
    primitives: primitives.length,
    uniqueGeometryKeys: uniqueKeys.size,
    fixedBeautyDrawCalls,
    beautyDrawCallsPerFrame: beautyDrawCalls,
    shadowDrawCallsPerFrame: shadowDrawCalls,
    drawCallsPerFrame: drawCalls,
    residentTriangles,
    visibleTrianglesPerFrame: Math.min(residentTriangles, Math.ceil(residentTriangles * 0.65)),
    managedCpuBytes: estimatedCpuBytes,
    managedGpuBytes: estimatedGpuBytes,
    shadowMapColorBytes,
    shadowMapDepthBytes,
    shadowMapBytes,
    combinedManagedBytes,
    initialTransferBytes,
    bundleBytes,
    labelCanvasBytes,
    timelineChannels,
    previewOutputs,
    riggedActors,
    nestingDepth: 1, // SpatialLang is line-oriented; reserved for nested future forms
  };

  const checks = [
    ['sourceBytes', estimates.sourceBytes, budgets.sourceBytes],
    ['astNodes', estimates.astNodes, budgets.astNodes],
    ['expandedNodes', estimates.expandedNodes, budgets.expandedNodes],
    ['labels', estimates.labels, budgets.labels],
    ['drawCallsPerFrame', estimates.drawCallsPerFrame, budgets.drawCallsPerFrame],
    ['residentTriangles', estimates.residentTriangles, budgets.residentTriangles],
    ['visibleTrianglesPerFrame', estimates.visibleTrianglesPerFrame, budgets.visibleTrianglesPerFrame],
    ['managedCpuBytes', estimates.managedCpuBytes, budgets.managedCpuBytes],
    ['managedGpuBytes', estimates.managedGpuBytes, budgets.managedGpuBytes],
    ['combinedManagedBytes', estimates.combinedManagedBytes, budgets.combinedManagedBytes],
    ['initialTransferBytes', estimates.initialTransferBytes, budgets.initialTransferBytes],
    ['bundleBytes', estimates.bundleBytes, budgets.bundleBytes],
    ['labelCanvasBytes', estimates.labelCanvasBytes, budgets.labelCanvasBytes],
    ['timelineChannels', estimates.timelineChannels, budgets.timelineChannels],
    ['previewOutputs', estimates.previewOutputs, budgets.previewOutputs],
    ['riggedActors', estimates.riggedActors, budgets.riggedActors],
    ['nestingDepth', estimates.nestingDepth, budgets.nestingDepth],
  ];

  const violations = [];
  for (const [name, used, limit] of checks) {
    if (limit == null) continue;
    if (used > limit) {
      violations.push({
        budget: name,
        used,
        limit,
        overBy: used - limit,
        code: name === 'sourceBytes' ? 'MCG401' : 'MCG402',
      });
    }
  }

  return {
    ok: violations.length === 0,
    profileId: profile.id + '@' + profile.version,
    profileStatus: profile.status,
    budgets,
    estimates,
    violations,
    degradationOrder: profile.degradationOrder ?? [],
    protectedSemanticClasses: profile.protectedSemanticClasses ?? [],
  };
}

/**
 * Throw SpatialLangSemanticError-compatible payload if plan is over budget.
 * @param {ReturnType<typeof planResources>} plan
 * @param {(message:string, code?:string, site?:string)=>never} fail
 */
export function assertResourcePlan(plan, fail) {
  if (plan.ok) return plan;
  const first = plan.violations[0];
  const detail = plan.violations
    .map((v) => `${v.budget}=${v.used}>${v.limit}`)
    .join('; ');
  fail(
    `Resource budget exceeded (${detail})`,
    first?.code || 'MCG402',
    'PROFILE',
  );
}
