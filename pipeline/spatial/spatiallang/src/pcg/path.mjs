/**
 * Deterministic path() spline planner (Gate D / MCG-PCG-PATH-SPLINE).
 * Catmull-Rom sampling of control points; anchors rd vs geo shift the corridor origin.
 */

import { deriveSeed, seeded } from './prng.mjs';

export const PATH_DEFAULT_WIDTH_M = 3;
export const PATH_SAMPLE_STEPS = 12;

/**
 * Catmull-Rom interpolate between p1→p2 with neighbors p0, p3.
 */
export function catmullRom(p0, p1, p2, p3, t) {
  const t2 = t * t;
  const t3 = t2 * t;
  const out = [0, 0, 0];
  for (let i = 0; i < 3; i += 1) {
    out[i] =
      0.5 *
      (2 * p1[i] +
        (-p0[i] + p2[i]) * t +
        (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * t2 +
        (-p0[i] + 3 * p1[i] - 3 * p2[i] + p3[i]) * t3);
  }
  return out;
}

/**
 * Sample a polyline through controls with Catmull-Rom (or linear if < 2 points).
 * @param {number[][]} controls
 * @param {number} [stepsPerSegment]
 */
export function sampleSpline(controls, stepsPerSegment = PATH_SAMPLE_STEPS) {
  if (!controls?.length) return [];
  if (controls.length === 1) return [[...controls[0]]];
  if (controls.length === 2) {
    const out = [];
    for (let i = 0; i <= stepsPerSegment; i += 1) {
      const t = i / stepsPerSegment;
      out.push([
        controls[0][0] + (controls[1][0] - controls[0][0]) * t,
        controls[0][1] + (controls[1][1] - controls[0][1]) * t,
        controls[0][2] + (controls[1][2] - controls[0][2]) * t,
      ]);
    }
    return out;
  }
  const pts = [];
  const n = controls.length;
  for (let seg = 0; seg < n - 1; seg += 1) {
    const p0 = controls[Math.max(0, seg - 1)];
    const p1 = controls[seg];
    const p2 = controls[seg + 1];
    const p3 = controls[Math.min(n - 1, seg + 2)];
    const steps = seg === n - 2 ? stepsPerSegment : stepsPerSegment; // inclusive end only on last
    for (let i = 0; i < steps; i += 1) {
      const t = i / steps;
      pts.push(catmullRom(p0, p1, p2, p3, t));
    }
  }
  pts.push([...controls[n - 1]]);
  return pts;
}

/**
 * Polyline length in XZ (ignoring y).
 */
export function polylineLength(points) {
  let len = 0;
  for (let i = 1; i < points.length; i += 1) {
    len += Math.hypot(points[i][0] - points[i - 1][0], points[i][2] - points[i - 1][2]);
  }
  return len;
}

/**
 * Plan a path corridor.
 * @param {object} options
 * @param {string} [options.ruleId]
 * @param {'rd'|'geo'} [options.anchor]
 * @param {number} [options.width]
 * @param {number} [options.seed]
 * @param {string|null} [options.token] optional rd~name token for curved path
 * @param {number[][]} [options.controls] explicit control points (world)
 * @param {number[]} [options.basePosition]
 */
export function planPath({
  ruleId = 'path1',
  anchor = 'rd',
  width = PATH_DEFAULT_WIDTH_M,
  seed = 1,
  token = null,
  controls = null,
  basePosition = null,
  stepsPerSegment = PATH_SAMPLE_STEPS,
} = {}) {
  if (anchor !== 'rd' && anchor !== 'geo') {
    const err = new Error('path anchor must be rd or geo');
    err.code = 'MCG310';
    throw err;
  }
  const origin =
    basePosition ||
    (anchor === 'geo' ? [12, 0, -8] : [0, 0, 0]);

  let controlPts = controls;
  if (!controlPts || !controlPts.length) {
    const rng = seeded(deriveSeed(seed, 'path', ruleId, token || '', anchor));
    if (token && String(token).includes('~')) {
      controlPts = [];
      const steps = 5;
      for (let i = 0; i <= steps; i += 1) {
        const t = i / steps;
        controlPts.push([
          origin[0] + t * 24 + (rng() - 0.5) * 0.5,
          0,
          origin[2] + Math.sin(t * Math.PI) * 6 + (rng() - 0.5) * 0.3,
        ]);
      }
    } else {
      // Straight corridor along +Z (rd lattice) or slight geo skew.
      const skew = anchor === 'geo' ? 4 : 0;
      controlPts = [
        [origin[0], 0, origin[2] - 12],
        [origin[0] + skew * 0.25, 0, origin[2]],
        [origin[0] + skew, 0, origin[2] + 12],
      ];
    }
  }

  const pathPoints = sampleSpline(controlPts, stepsPerSegment);
  const length = Math.max(6, polylineLength(pathPoints));
  const mid = pathPoints[Math.floor(pathPoints.length / 2)] || origin;

  return {
    ruleId,
    anchor,
    width,
    token,
    controls: controlPts,
    pathPoints,
    length,
    entity: {
      code: 'rd',
      id: ruleId,
      position: [mid[0], 0, mid[2]],
      size: [width, 0.08, length],
      label: 'Path ' + ruleId + ' (' + anchor + ')',
      aliases: [ruleId],
      role: 'path',
      pathPoints,
      anchor,
      spline: pathPoints,
    },
  };
}
