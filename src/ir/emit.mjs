/**
 * Versioned Scene IR + Timeline IR emission (Gate F).
 * Keeps wire revision 0.1.1 frozen-frame semantics; motion reserved.
 */

import {
  sceneMeasurementMetadata,
  validateSceneMeasurements,
} from '../spatial/measurement.mjs';

export const SCENE_IR_FORMAT = 'spatiallang-scene-ir';
export const SCENE_IR_VERSION = 'spatiallang.scene-ir.0.1.1';
export const TIMELINE_IR_FORMAT = 'spatiallang-timeline-ir';
export const TIMELINE_IR_VERSION = 'spatiallang.timeline-ir.0.1.1';
export const COORDINATE_SYSTEM = 'right-handed-y-up-negative-z-forward';

/**
 * Build a standalone Timeline IR document (also nested under Scene IR).
 */
export function buildTimelineIr({ frames = [], duration = 0, cameras = [] } = {}) {
  return {
    format: TIMELINE_IR_FORMAT,
    formatVersion: '0.1.1',
    version: TIMELINE_IR_VERSION,
    mode: 'frozen-frames',
    duration: Number(duration) || 0,
    frames: frames.map((frame) => ({
      time: frame.time,
      actors: frame.actors ?? [],
      waypoints: frame.waypoints ?? [],
    })),
    cameraTracks: (cameras || []).map((shot, index) => ({
      index,
      time: shot.time ?? 0,
      operation: shot.operation ?? shot.camera ?? 'wide',
      target: shot.target ?? null,
    })),
    motion: {
      status: 'reserved',
      wireRevision: '0.1.1',
      note: 'Waypoint interpolation is reserved; frames are frozen tableaus.',
    },
  };
}

/**
 * Build versioned Scene IR for the low-RAM reference renderer / bundle.
 */
export function buildSceneIr({
  seed,
  timeOfDay,
  primitives = [],
  labels = [],
  relations = [],
  structuralApplied = [],
  cameras = [],
  frames = [],
  duration = 0,
  queries = [],
  poses = {},
  anchorPositions = {},
  stats = {},
  resourcePlan = null,
  worldHash = null,
} = {}) {
  const timeline = buildTimelineIr({ frames, duration, cameras });
  return {
    format: SCENE_IR_FORMAT,
    formatVersion: '0.1.1',
    version: SCENE_IR_VERSION,
    coordinateSystem: COORDINATE_SYSTEM,
    ...sceneMeasurementMetadata(),
    seed,
    timeOfDay,
    worldHash: worldHash ?? stats.worldHash ?? null,
    primitives,
    labels,
    relations,
    structuralApplied,
    cameras,
    timeline,
    queries,
    poses,
    anchorPositions,
    stats: {
      ...stats,
      sceneIrVersion: SCENE_IR_VERSION,
      timelineIrVersion: TIMELINE_IR_VERSION,
    },
    resourcePlan,
    spatialIndex: null, // filled by compiler when available
  };
}

/**
 * Lightweight schema check for compile/tests (not full JSON Schema).
 */
export function validateSceneIrShape(scene) {
  const issues = [];
  if (scene?.format !== SCENE_IR_FORMAT) issues.push('format');
  if (scene?.formatVersion !== '0.1.1') issues.push('formatVersion');
  if (scene?.version !== SCENE_IR_VERSION) issues.push('version');
  if (scene?.coordinateSystem !== COORDINATE_SYSTEM) issues.push('coordinateSystem');
  if (!Array.isArray(scene?.primitives)) issues.push('primitives');
  if (!Array.isArray(scene?.labels)) issues.push('labels');
  if (!scene?.timeline || scene.timeline.format !== TIMELINE_IR_FORMAT) issues.push('timeline');
  if (scene?.timeline?.motion?.status !== 'reserved') issues.push('motion-reserved');
  issues.push(...validateSceneMeasurements(scene).issues);
  return { ok: issues.length === 0, issues };
}
