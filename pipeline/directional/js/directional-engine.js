/**
 * Deterministic directional engine.
 *
 * One shared top-down scene model anchors three things that used to be guessed
 * independently by separate agents:
 *
 *   1. the camera's cardinal facing (north/south/east/west/above/low),
 *   2. each cast/prop's on-screen placement (screen position, facing, depth,
 *      off-screen, a top-down block token), and
 *   3. the location's per-cardinal "what the camera sees" view text + landmarks.
 *
 * Pure geometry — no three.js / DOM. The renderer (directional-renderer.js)
 * consumes the same scene model; the Node provider (provider.js) is the I/O
 * boundary; the Python adapter (engine.py) is the pipeline-facing client.
 *
 * World convention (top-down XZ plane, Y up):
 *   north = (0,-1)   south = (0,+1)   east = (+1,0)   west = (-1,0)
 * A camera with forward F has screen-right R = (-F.z, F.x), so a subject on the
 * viewer's right sits at +R. (Face north → right = east; face east → right =
 * south; etc.)
 */

'use strict';

// ---------------------------------------------------------------------------
// Output vocabularies — MUST mirror pipeline/graph/phase2_node_rep.py.
// ---------------------------------------------------------------------------
const CAM_DIRECTION_VOCAB = ['north', 'south', 'east', 'west', 'above', 'low'];
const SCREEN_POS_VOCAB = [
  'frame_left_third', 'frame_left_quarter', 'frame_center',
  'frame_right_quarter', 'frame_right_third',
  'background', 'midground', 'foreground', 'off_screen',
];
const FACING_VOCAB = [
  'forward', 'backward',
  'profile_left', 'profile_right',
  'three_quarter_left', 'three_quarter_right',
  'down', 'up',
];
const EYE_DIR_VOCAB = [
  'forward', 'at_camera', 'closed',
  'glancing_left', 'glancing_right', 'glancing_up', 'glancing_down',
  'at_target',
];
const DEPTH_TOKENS = ['foreground', 'midground', 'background'];

const CARDINAL_VEC = {
  north: { x: 0, z: -1 },
  south: { x: 0, z: 1 },
  east: { x: 1, z: 0 },
  west: { x: -1, z: 0 },
};

// Horizontal half-FOV. tan(half) sets the edge of frame in normalized units;
// 30° half (60° total) is a natural "normal" cinema lens.
const HALF_FOV_RAD = (30 * Math.PI) / 180;
const TAN_HALF_FOV = Math.tan(HALF_FOV_RAD);
// Vertical half-FOV tangent for a 16:9 frame — used for apparent size and
// vertical screen placement (spatial grounding metrics).
const TAN_HALF_VFOV = TAN_HALF_FOV * (9 / 16);
const HUMAN_HEIGHT_M = 1.7;
const EYE_HEIGHT_M = 1.6;

// ---------------------------------------------------------------------------
// Vector helpers (XZ plane).
// ---------------------------------------------------------------------------
const sub = (a, b) => ({ x: a.x - b.x, z: a.z - b.z });
const add = (a, b) => ({ x: a.x + b.x, z: a.z + b.z });
const scale = (a, s) => ({ x: a.x * s, z: a.z * s });
const dot = (a, b) => a.x * b.x + a.z * b.z;
const len = (a) => Math.hypot(a.x, a.z);
function norm(a) {
  const l = len(a);
  return l < 1e-9 ? { x: 0, z: 0 } : { x: a.x / l, z: a.z / l };
}
// screen-right for a given forward vector
const rightOf = (f) => ({ x: -f.z, z: f.x });

function nearestCardinal(vec) {
  const v = norm(vec);
  let best = 'north';
  let bestDot = -Infinity;
  for (const [name, cv] of Object.entries(CARDINAL_VEC)) {
    const d = dot(v, cv);
    if (d > bestDot) { bestDot = d; best = name; }
  }
  return best;
}

// ---------------------------------------------------------------------------
// Anchor registry — maps anchor names to world positions.
//
// Anchor grammar:
//   "<baseId>"            center of a structure / opening / entity
//   "<baseId>:<n|s|e|w>"  one cardinal step off that base (toward that wall)
//   raw {x, z}            literal coordinate (passed straight through)
// baseId may name a structure, a wall opening, or another entity.
// ---------------------------------------------------------------------------
function gridExtent(env) {
  const g = (env && env.grid) || {};
  const width = Number(g.width) || 10;
  const depth = Number(g.depth) || 10;
  return { width, depth, halfW: width / 2, halfD: depth / 2 };
}

function wallOpenings(env) {
  // Return [{id, side, type, desc, pos}] for every opening on every wall.
  const { halfW, halfD } = gridExtent(env);
  const out = [];
  for (const wall of (env.walls || [])) {
    const side = String(wall.side || '').toLowerCase();
    const openings = wall.openings || [];
    openings.forEach((op, i) => {
      const offset = Number(op.offset) || 0; // -1..1 along the wall
      let pos;
      if (side === 'north') pos = { x: offset * halfW, z: -halfD };
      else if (side === 'south') pos = { x: offset * halfW, z: halfD };
      else if (side === 'east') pos = { x: halfW, z: offset * halfD };
      else if (side === 'west') pos = { x: -halfW, z: offset * halfD };
      else pos = { x: 0, z: 0 };
      const id = op.id || `${side}_${op.type || 'opening'}_${i}`;
      out.push({ id, side, type: op.type || 'opening', desc: op.desc || '', pos });
    });
  }
  return out;
}

function buildAnchorRegistry(env, entities) {
  const reg = new Map();
  const margin = 0.9; // world units to step off a base for ":n/s/e/w"

  // Structures.
  for (const s of (env.structures || [])) {
    if (!s.id) continue;
    const pos = s.pos || { x: 0, z: 0 };
    reg.set(s.id, { x: Number(pos.x) || 0, z: Number(pos.z) || 0 });
  }
  // Marks (Phase B stable layer) — named points usable as anchor bases, exactly
  // like structures, so a claimed prop's `home` mark resolves to a fixed (x,z).
  for (const m of (env.marks || [])) {
    if (!m || !m.id || !m.pos) continue;
    reg.set(m.id, { x: Number(m.pos.x) || 0, z: Number(m.pos.z) || 0 });
  }
  // Wall openings.
  for (const op of wallOpenings(env)) {
    reg.set(op.id, op.pos);
  }
  // Stairs: base/top/midpoint anchors so cameras and cast stage onto runs.
  for (const st of ((env && env.stairs) || [])) {
    if (!st || !st.id || !st.p1 || !st.p2) continue;
    reg.set(st.id, { x: (st.p1.x + st.p2.x) / 2, z: (st.p1.z + st.p2.z) / 2 });
    reg.set(st.id + '_base', { x: st.p1.x, z: st.p1.z });
    reg.set(st.id + '_top', { x: st.p2.x, z: st.p2.z });
  }
  // Entities (so anchors can be cast/prop-relative, e.g. focus targets).
  for (const e of (entities || [])) {
    if (e && e.id && e.pos) {
      reg.set(e.id, { x: Number(e.pos.x) || 0, z: Number(e.pos.z) || 0 });
    }
  }
  return { reg, margin };
}

function resolveAnchor(name, registry, fallback) {
  if (name && typeof name === 'object' && 'x' in name && 'z' in name) {
    return { x: Number(name.x) || 0, z: Number(name.z) || 0 };
  }
  const raw = String(name || '').trim();
  if (!raw) return fallback || { x: 0, z: 0 };

  const [base, side] = raw.split(':');
  let pos = registry.reg.get(base);
  if (!pos) {
    // Unknown base — maybe a bare cardinal used as a position seed.
    if (CARDINAL_VEC[base]) pos = scale(CARDINAL_VEC[base], registry.margin);
    else return fallback || { x: 0, z: 0 };
  }
  if (side) {
    const card = { n: 'north', s: 'south', e: 'east', w: 'west' }[side[0]];
    if (card) pos = add(pos, scale(CARDINAL_VEC[card], registry.margin));
  }
  return { x: pos.x, z: pos.z };
}

// ---------------------------------------------------------------------------
// Camera resolution.
//   { mode:"global", pos:<anchor|xz>, facing:"north"|... }
//   { mode:"focus",  on:<entityId>, angle:"front"|"back"|"left"|"right",
//                     dist:<units>, ots:<entityId?> }
// Returns { pos, forward, right, facingCardinal, vertical:"level"|"above"|"low" }
// ---------------------------------------------------------------------------
// Deterministic shot framing (PCG). The focus subject + shot size give a VERTICAL
// WINDOW the frame must contain; from it we derive the camera HEIGHT (window
// centre, level look), the AIM height, and the DEPTH that makes the subject fill
// the frame to the shot's ratio. Candidate azimuths around the subject (authored
// facing first, then symmetric offsets) are filtered so the camera never sits
// THROUGH a wall (the room shell is hard; barriers / furniture do not constrain),
// then ONE is picked by a per-frame seed for shot variety. Pure + deterministic.
function shotFrame(subj, baseY, shot, fwdAzVec, env, seed) {
  const FIG = 1.75;                                   // standing figure height (m)
  const top = baseY + FIG;
  let yBot;
  let yTop;
  let fill;
  switch (String(shot || 'medium').toLowerCase()) {
    case 'closeup': case 'close': case 'cu': case 'close_up': case 'insert':
      yBot = baseY + 1.30; yTop = baseY + 1.92; fill = 0.86; break;   // shoulders -> over head
    case 'wide': case 'full': case 'long': case 'establishing': case 'wide_shot': case 'master':
      yBot = baseY - 0.28; yTop = top + 0.38;  fill = 0.82; break;   // full body + over/under cushion
    default:                                                          // medium / mid
      yBot = baseY + 0.82; yTop = top + 0.14;  fill = 0.85; break;   // waist -> slight headroom
  }
  const winH = Math.max(0.45, yTop - yBot);
  const eyeY = (yBot + yTop) / 2;                     // centred, level look
  // window half-height = D * tan(vfov/2) * fill  ->  solve for depth D.
  const D = Math.max(1.4, (winH / 2) / (TAN_HALF_VFOV * fill));
  const ext = gridExtent(env);
  const mX = Math.max(0.3, ext.halfW - 0.4);
  const mZ = Math.max(0.3, ext.halfD - 0.4);
  const baseAz = (fwdAzVec && len(fwdAzVec) > 1e-6) ? Math.atan2(fwdAzVec.x, fwdAzVec.z) : 0;
  const offs = [0, 22, -22, 45, -45, 72, -72, 108, -108, 150, -150, 180];
  const cands = [];
  for (const o of offs) {
    const a = baseAz + (o * Math.PI) / 180;
    const dir = { x: Math.sin(a), z: Math.cos(a) };   // camera FORWARD (looks toward subject)
    const pos = { x: subj.x - dir.x * D, z: subj.z - dir.z * D };
    if (Math.abs(pos.x) <= mX && Math.abs(pos.z) <= mZ) cands.push({ pos });   // inside the room shell only
  }
  if (!cands.length) {                                // every angle hits a wall: clamp the authored axis in
    const dir = { x: Math.sin(baseAz), z: Math.cos(baseAz) };
    cands.push({ pos: { x: Math.max(-mX, Math.min(mX, subj.x - dir.x * D)),
                        z: Math.max(-mZ, Math.min(mZ, subj.z - dir.z * D)) } });
  }
  // deterministic per-frame pick (seed-driven hash -> [0,1)), stable across re-solves.
  const h = Math.abs(Math.sin((Number(seed) || 0) * 0.7311 + subj.x * 12.9898 + subj.z * 78.233) * 43758.5453);
  const pick = cands[Math.floor((h - Math.floor(h)) * cands.length) % cands.length];
  return { pos: pick.pos, eyeY, aimAt: { x: subj.x, z: subj.z }, aimY2: eyeY, depth: D };
}

// Which cast a camera must FRAME. These renders are BLOCKING references, so the
// default is the WHOLE cast ensemble in the scene — everyone should be visible,
// not just the camera's primary target. Only intentionally-tight shots (closeup
// / insert, or a focus OTS / solo) narrow to the primary subject(s).
function _framingSubjects(camera, ents, entityPos) {
  const cam = camera || {};
  const shot = String(cam.shot || 'medium').toLowerCase();
  const allCast = (ents || [])
    .filter((e) => e.kind === 'cast' && entityPos.get(e.id))
    .map((e) => ({ id: e.id, pos: entityPos.get(e.id) }));
  const tight = /close|cu|insert/.test(shot)
    || (cam.mode === 'focus' && (cam.solo || cam.ots));
  if (tight) {
    const ids = [];
    if (cam.mode === 'rig' && Array.isArray(cam.targets)) {
      for (const t of cam.targets) if (typeof t === 'string') ids.push(t);
    } else if (cam.mode === 'focus') {
      if (cam.on) ids.push(String(cam.on));
      if (cam.ots) ids.push(String(cam.ots));
    }
    const subj = ids.map((id) => (entityPos.get(id) ? { id, pos: entityPos.get(id) } : null)).filter(Boolean);
    if (subj.length) return subj;
  }
  return allCast;
}

// UNIVERSAL DETERMINISTIC FRAMING. Applies to EVERY camera mode (rig/global/focus,
// authored or auto). Frames the GROUP of declared cast: shot size -> vertical
// window -> camera height + aim; depth = the larger of the vertical fit and the
// group's lateral spread, so all subjects fit (no more single-subject domination
// or empty global cameras). The authored look DIRECTION is preserved (the angle
// the writer chose); only distance + level + aim are made deterministic. Mutates
// `cam` in place. No-op when there are no cast to frame.
function universalFraming(cam, camera, ents, entityPos, entityChestY, env) {
  const subj = _framingSubjects(camera, ents, entityPos);
  if (!subj.length) return;
  let minX = Infinity; let maxX = -Infinity; let minZ = Infinity; let maxZ = -Infinity;
  let baseY = 0; let topY = -Infinity;
  for (const s of subj) {
    minX = Math.min(minX, s.pos.x); maxX = Math.max(maxX, s.pos.x);
    minZ = Math.min(minZ, s.pos.z); maxZ = Math.max(maxZ, s.pos.z);
    const chest = entityChestY && entityChestY.get(s.id);
    const b = (typeof chest === 'number') ? chest - 1.2 : 0;
    baseY = Math.min(baseY, b); topY = Math.max(topY, b + 1.75);
  }
  const cx = (minX + maxX) / 2; const cz = (minZ + maxZ) / 2;
  const shot = String((camera && camera.shot) || 'medium').toLowerCase();
  let yBot; let yTop; let fill;
  if (/close|cu|insert/.test(shot)) { yBot = baseY + 1.30; yTop = topY + 0.18; fill = 0.86; }
  else if (/wide|full|long|establish|master/.test(shot)) { yBot = baseY - 0.28; yTop = topY + 0.40; fill = 0.82; }
  else { yBot = baseY + 0.82; yTop = topY + 0.14; fill = 0.85; }  // medium
  const winH = Math.max(0.5, yTop - yBot);
  const eyeY = (yBot + yTop) / 2;
  const Dv = (winH / 2) / (TAN_HALF_VFOV * fill);
  const groupW = Math.hypot(maxX - minX, maxZ - minZ) + 0.9;       // + body width
  const Dh = (groupW / 2) / (TAN_HALF_FOV * fill);
  const D = Math.max(1.5, Dv, Dh);
  let fwd = (cam.forward && len(cam.forward) > 1e-6) ? norm(cam.forward) : null;
  if (!fwd) {
    const cv = CARDINAL_VEC[String((camera || {}).facing || '').toLowerCase()];
    fwd = cv ? norm(cv) : { x: 0, z: 1 };
  }
  const ext = gridExtent(env);
  const mX = Math.max(0.3, ext.halfW - 0.35); const mZ = Math.max(0.3, ext.halfD - 0.35);
  // ANGLE VARIABILITY: fan candidate azimuths AROUND the authored look direction
  // (so the writer's general angle is honored, but consecutive frames don't all
  // share one camera), keep only those whose camera stays inside the room shell
  // (walls hard), then pick ONE by a per-frame seed (camera intent + centroid).
  const baseAz = Math.atan2(fwd.x, fwd.z);
  const offs = [0, 30, -30, 55, -55, 80, -80];
  const cands = [];
  for (const o of offs) {
    const a = baseAz + (o * Math.PI) / 180;
    const dir = { x: Math.sin(a), z: Math.cos(a) };
    const p = { x: cx - dir.x * D, z: cz - dir.z * D };
    if (Math.abs(p.x) <= mX && Math.abs(p.z) <= mZ) cands.push(p);
  }
  if (!cands.length) {
    cands.push({ x: Math.max(-mX, Math.min(mX, cx - fwd.x * D)),
                 z: Math.max(-mZ, Math.min(mZ, cz - fwd.z * D)) });
  }
  const seedStr = JSON.stringify([(camera || {}).position, (camera || {}).facing,
    (camera || {}).targets, (camera || {}).on, Math.round(cx * 13), Math.round(cz * 17)]);
  let seed = 2166136261;
  for (let k = 0; k < seedStr.length; k++) { seed = (seed ^ seedStr.charCodeAt(k)) >>> 0; seed = (seed * 16777619) >>> 0; }
  const pos = cands[seed % cands.length];
  const aim = { x: cx, z: cz };
  let forward = norm(sub(aim, pos));
  if (len(forward) < 1e-6) forward = fwd;
  cam.pos = pos;
  cam.forward = forward;
  cam.right = rightOf(forward);
  cam.facingCardinal = nearestCardinal(forward);
  cam.aimAt = aim;
  cam.aimY2 = eyeY;
  cam.eyeY = eyeY;
}

// PLACEMENT SANITY: cast authored at the same / overlapping (x,z) (or off the
// stage) render as a single blob. Relax overlapping cast apart to a minimum
// separation and clamp each inside the stage floor, so a blocking render shows
// every body distinctly. Deterministic. Mutates entityPos (+ the anchor registry
// so the spread positions also resolve as targets/anchors).
function _spreadCast(ents, entityPos, registry, env) {
  const pos = (ents || [])
    .filter((e) => e.kind === 'cast' && entityPos.get(e.id))
    .map((c) => { const p = entityPos.get(c.id); return { id: c.id, x: p.x, z: p.z }; });
  if (!pos.length) return;
  const ext = gridExtent(env);
  const mX = Math.max(0.3, ext.halfW - 0.5);
  const mZ = Math.max(0.3, ext.halfD - 0.5);
  const MIN = 0.72;   // minimum centre-to-centre separation between cast (m)
  for (let it = 0; it < 12; it++) {
    let moved = false;
    for (let i = 0; i < pos.length; i++) {
      for (let j = i + 1; j < pos.length; j++) {
        const a = pos[i]; const b = pos[j];
        let dx = a.x - b.x; let dz = a.z - b.z; let d = Math.hypot(dx, dz);
        if (d < MIN) {
          if (d < 1e-3) { const ang = i * 2.39996; dx = Math.cos(ang); dz = Math.sin(ang); d = 1; }
          const push = ((MIN - d) / 2) / d;
          a.x += dx * push; a.z += dz * push; b.x -= dx * push; b.z -= dz * push;
          moved = true;
        }
      }
    }
    for (const p of pos) { p.x = Math.max(-mX, Math.min(mX, p.x)); p.z = Math.max(-mZ, Math.min(mZ, p.z)); }
    if (!moved) break;
  }
  for (const p of pos) {
    const np = { x: p.x, z: p.z };
    entityPos.set(p.id, np);
    if (registry && registry.reg) registry.reg.set(p.id, np);
  }
}

function resolveCamera(camera, registry, entityPos, entityChestY, entityFacing, env) {
  const cam = camera || {};
  const vertical = cam.facing === 'above' ? 'above'
    : cam.facing === 'low' ? 'low' : 'level';

  // ── RIG mode: position anchor + target list + AUTO-AIM ────────────────────
  // The unified camera model: the author picks WHERE the camera stands
  // (`position`: an anchor expression, an entity-relative token, or literal
  // {x,z}) and WHAT it watches (`targets`: 1..n entity/mark ids or points);
  // the engine aims at the 3D chest-centroid of the targets — single-target
  // lock, multi-target group framing, and placed rigs are ONE mechanism.
  //
  //   position grammar (beyond the registry anchors):
  //     "<entity>:behind[:gap]"  — behind the entity relative to targets[0]
  //                                (the generalized OTS axis), gap meters
  //     "<entity>:left|right|front[:gap]" — on that side of the entity↔target axis
  //     "<base>" / "<base>:n|s|e|w" / {x,z} — the existing anchor grammar
  if (cam.mode === 'rig' && Array.isArray(cam.targets) && cam.targets.length) {
    // (1) resolve targets to XZ points + chest heights.
    let elevAnchor = null;
    const tPts = [];
    const tYs = [];
    for (const t of cam.targets) {
      if (t && typeof t === 'object' && 'x' in t && 'z' in t) {
        tPts.push({ x: Number(t.x) || 0, z: Number(t.z) || 0 });
        tYs.push(Number(t.y) || 1.2);
      } else {
        const id = String(t);
        const p = entityPos.get(id) || (registry && registry.reg.get(id)) || null;
        if (p) {
          tPts.push({ x: p.x, z: p.z });
          const chest = entityChestY && entityChestY.get(id);
          tYs.push(typeof chest === 'number' ? chest : 1.0);
        }
      }
    }
    if (tPts.length) {
      let aim = scale(tPts.reduce((a, p) => add(a, p), { x: 0, z: 0 }), 1 / tPts.length);
      let aimY = tYs.reduce((a, b) => a + b, 0) / tYs.length;

      // (2) resolve the rig position.
      let pos = null;
      let autoPositioned = false;
      let framedEyeY = null;  // deterministic shot-framing camera height (set on auto-position)
      const raw = cam.position;
      if (raw && typeof raw === 'object' && 'x' in raw && 'z' in raw) {
        pos = { x: Number(raw.x) || 0, z: Number(raw.z) || 0 };
      } else if (String(raw || '').trim()) {
        const expr = String(raw).trim();
        const m = expr.match(/^(.+?):(behind|front|left|right)(?::([\d.]+))?$/);
        if (m && entityPos.get(m[1])) {
          const ent = entityPos.get(m[1]);
          // a rig anchored to an entity STANDS ON that entity's level unless
          // the author said otherwise (a lane-side rig next to the pot is in
          // the lane, not floating at balcony height).
          if (cam.elevation_m == null && entityChestY && entityChestY.has(m[1])) {
            elevAnchor = entityChestY.get(m[1]) - 1.2;
          }
          const gap = Number(m[3]) || Number(cam.pos_dist) || 0.9;
          // axis: entity -> first target (or the aim centroid). A SELF-relative
          // rig ("cast_mei:front" targeting mei alone) has no shot axis — fall
          // back to the entity's own FACING (front = where they face), then a
          // deterministic south default so the rig never degenerates.
          const axisTo = (tPts[0] && (tPts[0].x !== ent.x || tPts[0].z !== ent.z))
            ? tPts[0] : ((aim.x !== ent.x || aim.z !== ent.z) ? aim : null);
          let dir = axisTo ? norm(sub(ent, axisTo)) : { x: 0, z: 0 };
          if (len(dir) < 1e-6) {
            const fv = entityFacing && entityFacing.get(m[1]);
            // facing = where they look; "behind" them = opposite of facing
            dir = (fv && len(fv) > 1e-6) ? scale(norm(fv), -1) : { x: 0, z: 1 };
          }
          if (m[2] === 'front') dir = scale(dir, -1);
          else if (m[2] === 'left') dir = rightOf(scale(dir, -1));
          else if (m[2] === 'right') dir = scale(rightOf(scale(dir, -1)), -1);
          pos = add(ent, scale(dir, gap));
        } else {
          // Only resolve KNOWN anchors (registry bases / cardinals). Writers
          // sometimes invent names ("cam_rig", "center") — resolveAnchor's
          // center fallback would silently park the rig at {0,0} on top of
          // the action; treat unknown names as unauthored -> AUTO-POSITION.
          const base = expr.split(':')[0];
          if (CARDINAL_VEC[base] && !(registry && registry.reg.has(base))) {
            // A bare cardinal rig position means "at that SIDE of the stage",
            // not one anchor-step from center: stand just inside that wall.
            const extC = gridExtent(env);
            const cv = CARDINAL_VEC[base];
            pos = { x: cv.x * Math.max(0.3, extC.halfW - 0.6),
                    z: cv.z * Math.max(0.3, extC.halfD - 0.6) };
          } else if (registry && registry.reg.has(base)) {
            pos = resolveAnchor(expr, registry, null);
            if (cam.elevation_m == null && entityChestY && entityChestY.has(expr)) {
              elevAnchor = entityChestY.get(expr) - 1.2;
            }
          } else {
            pos = null; // -> auto-position fits the targets
          }
        }
      }

      const camYof = () => (Number(cam.elevation_m) || (elevAnchor || 0))
        + (Number(cam.height_m) || EYE_HEIGHT_M);

      // True 3D fit of every target from a position: normalized FOV occupancy
      // (<=1 means inside frame) on each axis, against the AIM ray.
      const fitFrom = (p2, aim2, aimY2v) => {
        const camY = camYof();
        const f3 = { x: aim2.x - p2.x, y: aimY2v - camY, z: aim2.z - p2.z };
        const fl = Math.hypot(f3.x, f3.y, f3.z) || 1e-9;
        f3.x /= fl; f3.y /= fl; f3.z /= fl;
        // horizontal screen-right + true screen-up (orthonormal to forward)
        const r3 = norm({ x: -f3.z, z: f3.x });
        const u3 = { x: -f3.y * r3.z, y: f3.x * r3.z - f3.z * r3.x, z: f3.y * r3.x };
        let maxLatN = 0;
        let maxVertN = 0;
        for (let i = 0; i < tPts.length; i++) {
          const d = { x: tPts[i].x - p2.x, y: tYs[i] - camY, z: tPts[i].z - p2.z };
          const fwdD = Math.max(0.2, d.x * f3.x + d.y * f3.y + d.z * f3.z);
          const lat = d.x * r3.x + d.z * r3.z;
          const vert = d.x * u3.x + d.y * u3.y + d.z * u3.z;
          maxLatN = Math.max(maxLatN, Math.abs(lat / fwdD) / TAN_HALF_FOV);
          maxVertN = Math.max(maxVertN, Math.abs(vert / fwdD) / TAN_HALF_VFOV);
        }
        return { lateral_norm: Math.round(maxLatN * 100) / 100,
                 vertical_norm: Math.round(maxVertN * 100) / 100 };
      };

      // (2b) AUTO-POSITION: no position authored (or unresolvable) — the rig
      // places ITSELF at the nearest distance that fits every target, along
      // the authored cardinal `facing` axis (camera looks toward that wall)
      // or due south of the aim. Deterministic; a rig can never be broken by
      // omission.
      if (!pos) {
        // DETERMINISTIC SHOT FRAMING: anchor on the PRIMARY subject (targets[0]).
        // Shot size -> vertical window -> camera HEIGHT + the DEPTH that frames it;
        // candidate azimuths (authored facing first) are wall-filtered and one is
        // picked per-frame for variety. Replaces the old chest-POINT occupancy fit
        // (which let bodies fall out of frame and never set a sensible level).
        const subj = tPts[0] || aim;
        const subjBaseY = Math.max(0, (tYs[0] != null ? tYs[0] : aimY) - 1.1);
        const facingVec = CARDINAL_VEC[String(cam.facing || '').toLowerCase()] || null;
        const seed = Math.round(subj.x * 1000) + Math.round(subj.z * 131);
        const fr = shotFrame(subj, subjBaseY, cam.shot, facingVec, env, seed);
        pos = fr.pos;
        aim = fr.aimAt;
        aimY = fr.aimY2;
        framedEyeY = fr.eyeY;
        autoPositioned = true;
      }

      // (3) fit report + PRIMARY-TARGET FALLBACK: a SELECTED position the
      // engine must not move may still be unable to hold a spread group —
      // degrade deterministically to a clean shot of targets[0] (the primary)
      // and RECORD the fallback, instead of rendering a broken centroid aim.
      // AIM COLLISION: a rig standing ON the aim point (e.g. positioned at a
      // target it also watches) re-aims at the FARTHEST target; a solo rig on
      // its only target steps back 1.5m so the shot exists.
      if (len(sub(aim, pos)) <= 0.2) {
        let far = -1;
        let fd = 0.2;
        for (let i = 0; i < tPts.length; i++) {
          const d2 = len(sub(tPts[i], pos));
          if (d2 > fd) { fd = d2; far = i; }
        }
        if (far >= 0) {
          aim = { x: tPts[far].x, z: tPts[far].z };
          aimY = tYs[far];
        } else {
          pos = add(aim, { x: 0, z: 1.5 });
        }
      }

      let fit = fitFrom(pos, aim, aimY);
      let fitFallback = '';
      if (tPts.length > 1 && !autoPositioned
          && Math.max(fit.lateral_norm, fit.vertical_norm) > 1.15) {
        // degrade to the primary target — unless the rig stands ON it
        // (then the secondary is the only aimable subject).
        const primaryDist = len(sub({ x: tPts[0].x, z: tPts[0].z }, pos));
        const k = (primaryDist > 0.4) ? 0 : 1;
        aim = { x: tPts[k].x, z: tPts[k].z };
        aimY = tYs[k];
        fitFallback = 'primary_target';
        fit = fitFrom(pos, aim, aimY);
      }

      if (len(sub(aim, pos)) > 0.15) {
        const forward = norm(sub(aim, pos));
        return {
          pos, forward, right: rightOf(forward),
          facingCardinal: nearestCardinal(forward), vertical,
          eyeY: (framedEyeY != null) ? framedEyeY : camYof(),
          aimAt: aim,
          aimY2: aimY,
          targetsFit: fit,
          fitFallback: fitFallback || undefined,
          autoPositioned: autoPositioned || undefined,
          elevAnchor: (elevAnchor != null && Math.abs(elevAnchor) > 1e-6) ? elevAnchor : undefined,
          lockTarget: (cam.targets.length === 1 && typeof cam.targets[0] === 'string')
            ? cam.targets[0] : '',
        };
      }
    }
    // Unresolvable rig — fall through to the legacy paths below.
  }

  if (cam.mode === 'focus' && cam.on) {
    const target = entityPos.get(cam.on) || { x: 0, z: 0 };
    const facing = String(cam.facing || '').toLowerCase();
    let pos;
    if (cam.ots && entityPos.get(cam.ots)) {
      // Over-the-shoulder: the camera sits BEHIND the shoulder subject (on the
      // far side from the focal subject), looking back at the focal subject —
      // so the shoulder subject reads as a foreground occlusion.
      const shoulder = entityPos.get(cam.ots);
      const behind = norm(sub(shoulder, target)); // target → shoulder, extended
      const gap = Number(cam.dist) || 1.2;
      pos = add(shoulder, scale(behind, gap));
    } else {
      // Orbit direction `v` (unit vector from the AIM POINT toward the camera):
      //
      // 1. Authored BACKGROUND contract: a cardinal `facing` on a focus camera
      //    means "the camera looks toward this wall" — exactly as in global
      //    mode — so the orbit position is derived FROM it: the camera sits on
      //    the opposite side of the subject and the `facing` wall reads as the
      //    background behind them. This is what keys the per-frame cardinal
      //    location cell, so varied authored facings yield varied backgrounds.
      //    Takes precedence over `angle` (agents fill angle with a boilerplate
      //    "front" while deliberately varying `facing`).
      // 2. Legacy `angle` orbit otherwise: the camera sits on the opposite side
      //    of the subject from the named view and looks back at it (front =>
      //    south of subject => faces north, etc.). Intercardinals place the
      //    camera on a 45° diagonal; `forward` (and thus facingCardinal via
      //    nearestCardinal) then snaps to the nearest WORLD cardinal for the
      //    location-view lookup, so 8 camera angles reuse the 4 cardinal
      //    location views without rotating the world cardinals.
      const k = 0.70710678; // 1/sqrt(2)
      const ANGLE_VEC = {
        front: { x: 0, z: 1 }, back: { x: 0, z: -1 },
        left: { x: -1, z: 0 }, right: { x: 1, z: 0 },
        'front-right': { x: k, z: k }, 'front-left': { x: -k, z: k },
        'back-right': { x: k, z: -k }, 'back-left': { x: -k, z: -k },
      };
      // Free orbit (degrees) wins over cardinal facing and named angle: 0° is
      // the subject's "front" view (camera due south of the subject), measured
      // counter-clockwise looking down (90° = camera east of subject).
      let v;
      const orbitDeg = Number(cam.orbit_deg);
      if (Number.isFinite(orbitDeg) && cam.orbit_deg != null) {
        const rad = (orbitDeg * Math.PI) / 180;
        v = { x: Math.sin(rad), z: Math.cos(rad) };
      } else {
        v = CARDINAL_VEC[facing]
          ? scale(CARDINAL_VEC[facing], -1)
          : (ANGLE_VEC[String(cam.angle || 'front').toLowerCase()] || ANGLE_VEC.front);
      }
      // Authored dist, floored by the caller's framing-tier minimum (min_dist):
      // a "medium" or "wide" intent must not solve a macro-distance camera that
      // renders the subject at >100% of frame height.
      const minDist = Number(cam.min_dist) || 0;
      let dist = Math.max(Number(cam.dist) || 3, minDist);
      // Two-shot: aim at the 3D centroid of {focal + present co-principals}
      // and widen dist so BOTH the lateral spread (horizontal FOV) and the
      // VERTICAL spread (vertical FOV — a balcony/lane cross-level pair) fit.
      // Identical to the single-subject path when `also` is absent/empty.
      // Fixed 3-iter solve (forward depends on pos depends on dist) — pure,
      // deterministic.
      const alsoIds = Array.isArray(cam.also) ? cam.also : [];
      const also = alsoIds.map((id) => entityPos.get(id)).filter(Boolean);
      let look = target;
      if (also.length) {
        const pts = [target, ...also];
        look = scale(pts.reduce((acc, p) => add(acc, p), { x: 0, z: 0 }), 1 / pts.length);
        // Chest heights (elevation + ~1.2) for the vertical fit + aim height.
        const chestOf = (id) => {
          const e = (entityChestY && entityChestY.get(id));
          return (typeof e === 'number') ? e : 1.2;
        };
        const ys = [chestOf(cam.on), ...alsoIds.filter((id) => entityPos.get(id)).map(chestOf)];
        const aimY = ys.reduce((a, b) => a + b, 0) / ys.length;
        const maxVert = Math.max(...ys.map((y) => Math.abs(y - aimY)));
        cam.aimY2 = aimY; // exact vertical aim for the renderer lookAt
        for (let it = 0; it < 3; it++) {
          pos = add(look, scale(v, dist));
          const fwd = norm(sub(look, pos));
          const rt = rightOf(fwd);
          let maxLat = 0;
          for (const p of pts) maxLat = Math.max(maxLat, Math.abs(dot(sub(p, look), rt)));
          const needLat = (maxLat / TAN_HALF_FOV);
          const needVert = (maxVert / TAN_HALF_VFOV);
          dist = Math.max(Number(cam.dist) || 3, minDist, needLat * 1.15, needVert * 1.15);
        }
      }
      pos = add(look, scale(v, dist));
      cam.aimAt = look;  // remembered for the clamp re-aim (B5/C1)
    }
    const aimAt = cam.aimAt || target;
    const forward = norm(sub(aimAt, pos));
    return {
      pos, forward, right: rightOf(forward),
      facingCardinal: nearestCardinal(forward), vertical,
      // Aim point (centroid for a two-shot, else the focal target). The in-room
      // clamp (C1) slides the camera back along the LOOK ray toward THIS point so
      // distinct angles stay distinct instead of collapsing into a corner.
      aimAt,
      // Vertical aim (3D-centroid chest height) when the two-shot fit ran —
      // must ride the RETURNED object (cam here is the input camera).
      aimY2: cam.aimY2,
    };
  }

  // Global mode.
  const pos = resolveAnchor(cam.pos, registry, { x: 0, z: registry ? 0 : 0 });
  // TARGET LOCK: an explicit `look_at` (entity id, mark id, anchor expression,
  // or literal {x,z}) aims the global camera at that exact point — the true
  // forward vector, not a cardinal snap. facingCardinal still snaps to the
  // nearest cardinal for the location-cell lookup.
  if (cam.look_at != null && String(cam.look_at) !== '') {
    let target = null;
    if (typeof cam.look_at === 'object' && 'x' in cam.look_at && 'z' in cam.look_at) {
      target = { x: Number(cam.look_at.x) || 0, z: Number(cam.look_at.z) || 0 };
    } else {
      const name = String(cam.look_at);
      if (entityPos && entityPos.get(name)) target = entityPos.get(name);
      else if (registry && registry.reg.get(name)) target = registry.reg.get(name);
      else target = resolveAnchor(name, registry, null);
    }
    if (target && len(sub(target, pos)) > 1e-6) {
      const forward = norm(sub(target, pos));
      return {
        pos, forward, right: rightOf(forward),
        facingCardinal: nearestCardinal(forward), vertical,
        aimAt: { x: target.x, z: target.z },
        lockTarget: (typeof cam.look_at === 'string') ? cam.look_at : '',
      };
    }
  }
  const facing = String(cam.facing || 'north').toLowerCase();
  const card = CARDINAL_VEC[facing] ? facing
    : (facing === 'above' || facing === 'low') ? (cam.lookCardinal || 'north')
      : 'north';
  const forward = CARDINAL_VEC[card];
  return {
    pos, forward, right: rightOf(forward),
    facingCardinal: card, vertical,
  };
}

// ---------------------------------------------------------------------------
// Vertical base resolution from an entity's `surface`.
//   "floor" / empty / unknown -> 0 (default; same as today)
//   a STRUCTURE id present in env.structures -> that structure's TOP (its
//      `height` field; default ~0.5) so a sitting cast lands ON the table/chair.
//   a WALL ("north"/"south"/"east"/"west" or "<side>_wall") -> a lifted value
//      (~half the wall height, default ~1.2) for a wall-cling (the Spider-Man
//      case): base on the wall plane, lifted, body flat to the wall.
// Additive + fail-safe: never throws; unknown surface -> 0.
// ---------------------------------------------------------------------------
const DEFAULT_STRUCTURE_HEIGHT = 0.5;
const DEFAULT_WALL_CLING_Y = 1.2;
const WALL_SIDES = new Set(['north', 'south', 'east', 'west']);

function resolveSurfaceBaseY(env, surface) {
  const raw = String(surface == null ? '' : surface).trim().toLowerCase();
  if (!raw || raw === 'floor') return 0;

  // Wall-cling: a bare cardinal or "<side>_wall".
  const side = raw.endsWith('_wall') ? raw.slice(0, -'_wall'.length) : raw;
  if (WALL_SIDES.has(side)) {
    for (const wall of ((env && env.walls) || [])) {
      if (String(wall.side || '').toLowerCase() === side) {
        const h = Number(wall.height);
        if (Number.isFinite(h) && h > 0) return h / 2;
        break;
      }
    }
    return DEFAULT_WALL_CLING_Y;
  }

  // Structure top: match against the raw (case-preserving) surface id.
  const rawId = String(surface == null ? '' : surface).trim();
  for (const s of ((env && env.structures) || [])) {
    if (s && s.id === rawId) {
      const h = Number(s.height);
      return Number.isFinite(h) && h > 0 ? h : DEFAULT_STRUCTURE_HEIGHT;
    }
  }

  // Unknown surface — fail safe to floor.
  return 0;
}

// ---------------------------------------------------------------------------
// Per-entity solve.
// ---------------------------------------------------------------------------
function screenBucket(xNorm) {
  if (xNorm < -0.6) return 'frame_left_third';
  if (xNorm < -0.2) return 'frame_left_quarter';
  if (xNorm <= 0.2) return 'frame_center';
  if (xNorm <= 0.6) return 'frame_right_quarter';
  return 'frame_right_third';
}

function depthBucket(fwdDist, sceneScale) {
  const ratio = fwdDist / Math.max(sceneScale, 1e-6);
  if (ratio < 0.33) return 'foreground';
  if (ratio < 0.7) return 'midground';
  return 'background';
}

/**
 * Facing relative to camera. headingRad: 0 = facing toward camera, ±π = away,
 * +π/2 = facing the viewer's right, -π/2 = facing the viewer's left.
 */
function facingBucket(headingRad) {
  const a = headingRad;
  const abs = Math.abs(a);
  const deg = (abs * 180) / Math.PI;
  if (deg <= 22.5) return 'forward';        // toward camera
  if (deg >= 157.5) return 'backward';      // away
  const side = a >= 0 ? 'right' : 'left';
  if (deg <= 67.5) return `three_quarter_${side}`;
  return `profile_${side}`;                 // 67.5..157.5 reads as profile
}

function solveEntity(entity, cam, sceneScale, registry, env) {
  const pos = entity.pos
    ? { x: Number(entity.pos.x) || 0, z: Number(entity.pos.z) || 0 }
    : resolveAnchor(entity.anchor, registry, { x: 0, z: 0 });

  const d = sub(pos, cam.pos);
  const fwdDist = dot(d, cam.forward);
  const rt = dot(d, cam.right);

  let screen_position;
  let off_screen = false;
  let xNorm = 0;
  if (fwdDist <= 1e-6) {
    off_screen = true; // behind the camera
    screen_position = 'off_screen';
  } else {
    xNorm = (rt / fwdDist) / TAN_HALF_FOV;
    if (Math.abs(xNorm) > 1.0) {
      off_screen = true;
      screen_position = 'off_screen';
    } else {
      screen_position = screenBucket(xNorm);
    }
  }

  const depth = off_screen ? 'off_screen' : depthBucket(fwdDist, sceneScale);

  // Entity facing → a world vector, then relative to the camera.
  let facingVec = null;
  const f = entity.facing;
  if (f && CARDINAL_VEC[String(f).toLowerCase()]) {
    facingVec = CARDINAL_VEC[String(f).toLowerCase()];
  } else if (f === 'camera') {
    facingVec = norm(sub(cam.pos, pos));
  } else if (f && registry.reg.has(String(f))) {
    facingVec = norm(sub(registry.reg.get(String(f)), pos)); // face a target
  } else if (entity.facingVec) {
    facingVec = norm(entity.facingVec);
  }
  // Screen-space facing tokens from the authoring agents ('forward',
  // 'profile_left', ...) carry no world direction — but `looking_at` does.
  // Deterministic fallback: you FACE what you LOOK AT; 'forward' means
  // toward the camera. Without this every authored frame solved facingVec
  // null and the renders carried zero cast-orientation information.
  if (!facingVec || len(facingVec) <= 1e-6) {
    const look = entity.looking_at;
    const fl = String(f || '').toLowerCase();
    if (look === 'camera' || fl === 'forward' || fl === 'at_camera') {
      facingVec = norm(sub(cam.pos, pos));
    } else if (look && registry.reg.has(String(look))) {
      facingVec = norm(sub(registry.reg.get(String(look)), pos));
    }
  }

  let head_facing = 'forward';
  let body_facing = 'forward';
  let heading = 0;
  if (facingVec && len(facingVec) > 1e-6) {
    const faceFwd = dot(facingVec, cam.forward);
    const faceRt = dot(facingVec, cam.right);
    // heading 0 = toward camera (facingVec opposite to camera forward).
    heading = Math.atan2(faceRt, -faceFwd);
    body_facing = facingBucket(heading);
    head_facing = body_facing;
  }

  // Eye direction: looking_at a target / camera / nothing.
  let eye_direction = 'forward';
  const look = entity.looking_at;
  if (look === 'camera') eye_direction = 'at_camera';
  else if (look && (registry.reg.has(String(look)) || look === 'scene')) {
    eye_direction = look === 'scene' ? 'forward' : 'at_target';
  } else if (facingVec) {
    eye_direction = head_facing === 'forward' ? 'at_camera' : 'forward';
  }

  // Top-down block token: discrete grid cell on the world plane (column×row),
  // independent of camera — useful for the StagingBlockMap overhead view.
  const { halfW, halfD } = (registry.extent || { halfW: 5, halfD: 5 });
  const col = Math.max(0, Math.min(3, Math.floor(((pos.x + halfW) / (2 * halfW)) * 4)));
  const row = Math.max(0, Math.min(3, Math.floor(((pos.z + halfD) / (2 * halfD)) * 4)));
  const position_block_token = `col${col}_row${row}`;

  const solved = {
    id: entity.id,
    kind: entity.kind || 'cast',
    world_pos: { x: round(pos.x), z: round(pos.z) },
    screen_position,
    position_block_token,
    depth,
    head_facing,
    body_facing,
    eye_direction,
    off_screen,
    screen_x_norm: round(xNorm),
    forward_distance: round(fwdDist),
  };
  // World-space facing vector for the RENDERER: head_facing/body_facing are
  // camera-relative buckets, useless for drawing which way the figure points
  // in the room. Without this the 3D capture's cast capsules are rotationally
  // symmetric — zero facing information reaches the image model. Additive.
  if (facingVec && len(facingVec) > 1e-6) {
    solved.world_facing = { x: round(facingVec.x), z: round(facingVec.z) };
  }
  // Pass-through identity stamps (registry color hex + display name) so the
  // renderer can color/label each shape by the named subject it represents.
  // Additive + backward-compatible: absent when the caller did not stamp them.
  if (entity.color != null) solved.color = entity.color;
  if (entity.label != null) solved.label = entity.label;
  // Pass-through rough form: a prop's logical shape + size so the renderer draws
  // its real solid (a Go board = a low flat box) rather than a person capsule.
  if (entity.shape != null) solved.shape = entity.shape;
  if (entity.size != null) solved.size = entity.size;
  // Pass-through posture + vertical base: an entity now carries a `posture`
  // (standing|sitting|...; render bucket FULL/HALF/HORIZONTAL is the renderer's
  // job) and a `surface` (floor | structure id | wall) that lifts its base off
  // the floor so a sitting cast lands ON the table top and a wall-cling sits on
  // the wall plane. Backward-compatible: no posture/surface -> standing on the
  // floor (base_y 0), exactly as today. Fail-safe: never throws on missing.
  solved.posture = entity.posture || 'standing';
  solved.surface = entity.surface || 'floor';
  // Pass-through authored pose detail (mannequin joint overrides): an optional
  // object like { left_arm, right_arm, torso_lean_deg, head_yaw_deg, holding }
  // consumed by the renderer's articulated block figure. Absent -> the posture
  // preset alone shapes the figure. Never validated here — renderer fail-safes.
  if (entity.pose != null && typeof entity.pose === 'object') solved.pose = entity.pose;
  // Story elevation (floors/balconies, meters) folds into the SAME base_y the
  // renderer already honors — solve metrics, prompt text, and the previs all
  // share one vertical truth.
  const entElev = Number(entity.elevation) || 0;
  const entBaseY = resolveSurfaceBaseY(env, solved.surface) + entElev;
  solved.base_y = round(entBaseY);
  solved.elevation_m = round(entBaseY);

  // Spatial grounding metrics: true 3D distance to camera, apparent height as
  // a fraction of frame height, and where the subject lands vertically in
  // frame. cam.eyeY is stamped by solveFrame (camera elevation + eye height).
  {
    const camEyeY = (cam && typeof cam.eyeY === 'number') ? cam.eyeY : EYE_HEIGHT_M;
    const centerY = entBaseY + HUMAN_HEIGHT_M / 2;
    const dyV = centerY - camEyeY;
    const dist3d = Math.sqrt(fwdDist * fwdDist + rt * rt + dyV * dyV);
    solved.distance_m = round(dist3d);
    if (fwdDist > 1e-6) {
      solved.apparent_height_frac = round(
        Math.min(1.5, HUMAN_HEIGHT_M / Math.max(1e-6, 2 * dist3d * TAN_HALF_VFOV))
      );
      // High/low placement references the subject's EYE height (posture-aware),
      // not body center — a same-level standing figure reads eye-to-eye with a
      // level camera ("level"), not "low" because its torso midpoint sits below
      // the lens. Elevation differences (balcony/street) still dominate.
      const POSTURE_EYE_Y = { sitting: 1.0, crouching: 1.0, kneeling: 1.0, lying: 0.3, falling: 0.3 };
      const postureKey = String(solved.posture || '').toLowerCase();
      const eyeRefY = entBaseY + (POSTURE_EYE_Y[postureKey] || EYE_HEIGHT_M);
      const yNorm = ((eyeRefY - camEyeY) / fwdDist) / TAN_HALF_VFOV;
      solved.vertical_screen = yNorm > 0.25 ? 'high' : (yNorm < -0.25 ? 'low' : 'level');
    } else {
      solved.apparent_height_frac = 1.5;
      solved.vertical_screen = 'level';
    }
  }
  return solved;
}

const round = (n) => Math.round(n * 1000) / 1000;

// ---------------------------------------------------------------------------
// Frame solve (public).
// ---------------------------------------------------------------------------
function solveFrame(env, entities, camera) {
  const ents = entities || [];
  const registry = buildAnchorRegistry(env, ents);
  registry.extent = gridExtent(env);

  // Resolve every entity's world position first (needed for focus camera +
  // target-facing).
  const entityPos = new Map();
  for (const e of ents) {
    const p = e.pos
      ? { x: Number(e.pos.x) || 0, z: Number(e.pos.z) || 0 }
      : resolveAnchor(e.anchor, registry, { x: 0, z: 0 });
    entityPos.set(e.id, p);
    registry.reg.set(e.id, p); // make entities resolvable as anchors/targets
  }
  _spreadCast(ents, entityPos, registry, env); // keep overlapping cast distinct + on-stage

  // Chest heights (surface base + story elevation + 1.2) for cross-level
  // camera aiming/fitting — resolved BEFORE the camera so a balcony/lane
  // two-shot can fit its vertical spread.
  const entityChestY = new Map();
  for (const e of ents) {
    const elev = Number(e.elevation) || 0;
    entityChestY.set(e.id, resolveSurfaceBaseY(env, e.surface) + elev + 1.2);
  }
  // Facing vectors for self-relative rig positions ("cast_mei:front" with no
  // other axis): cardinal facings and entity-target facings resolve cheaply.
  const entityFacing = new Map();
  for (const e of ents) {
    const f = e.facing;
    if (f && CARDINAL_VEC[String(f).toLowerCase()]) {
      entityFacing.set(e.id, CARDINAL_VEC[String(f).toLowerCase()]);
    } else if (f && entityPos.get(String(f)) && entityPos.get(e.id)) {
      entityFacing.set(e.id, norm(sub(entityPos.get(String(f)), entityPos.get(e.id))));
    }
  }
  const cam = resolveCamera(camera, registry, entityPos, entityChestY, entityFacing, env);
  // Keep the camera INSIDE the room. A focus camera placed `dist` from a subject
  // standing near a wall can land BEYOND the wall — the solid wall mesh then sits
  // between the camera and the scene and occludes everything (the POV renders
  // empty save the depth-test-off labels). Clamp the camera to just inside the
  // grid bounds and re-aim it at its focus target so the shot still frames the
  // subject from within the room.
  // A CROSS-LEVEL rig (camera elevation well off this stage's floor — e.g.
  // standing in the lane 7m below) is legitimately OUTSIDE the wall shell;
  // clamping it into the room parks it under the deck. Skip the in-room clamp.
  const _camElevClamp = Math.abs(Number((camera || {}).elevation_m) || 0);
  const _isRig = (camera && camera.mode === 'rig');
  if (_camElevClamp <= 1.5 && !_isRig) {
    const _ext = gridExtent(env);
    const _mx = Math.max(0.1, _ext.halfW - 0.3);
    const _mz = Math.max(0.1, _ext.halfD - 0.3);
    const _t = (camera && camera.mode === 'focus' && camera.on)
      ? (cam.aimAt || entityPos.get(camera.on)) : null;
    const _inBox = (p) => p.x >= -_mx && p.x <= _mx && p.z >= -_mz && p.z <= _mz;
    if (_t && !_inBox(cam.pos)) {
      // Slide the camera along its LOOK ray toward the aim point until it
      // re-enters the box — instead of axis-clamping into a corner, which maps
      // distinct angles to the SAME point and collapses the cast solve. The look
      // DIRECTION is preserved, so each focus angle stays distinct.
      const dir = norm(sub(cam.pos, _t)); // unit: aim -> camera (look-from)
      let tmax = len(sub(cam.pos, _t));
      if (dir.x > 1e-9) tmax = Math.min(tmax, (_mx - _t.x) / dir.x);
      else if (dir.x < -1e-9) tmax = Math.min(tmax, (-_mx - _t.x) / dir.x);
      if (dir.z > 1e-9) tmax = Math.min(tmax, (_mz - _t.z) / dir.z);
      else if (dir.z < -1e-9) tmax = Math.min(tmax, (-_mz - _t.z) / dir.z);
      tmax = Math.max(0.05, tmax);
      cam.pos = add(_t, scale(dir, tmax));
      cam.forward = norm(sub(_t, cam.pos));
      cam.right = rightOf(cam.forward);
      cam.facingCardinal = nearestCardinal(cam.forward);
    } else if (!_t) {
      const _cx = Math.max(-_mx, Math.min(_mx, cam.pos.x));
      const _cz = Math.max(-_mz, Math.min(_mz, cam.pos.z));
      if (_cx !== cam.pos.x || _cz !== cam.pos.z) cam.pos = { x: _cx, z: _cz };
    }
  }
  // UNIVERSAL FRAMING: make EVERY camera (rig/global/focus, authored or auto)
  // frame its declared cast group at a shot-appropriate distance + level. Skipped
  // for cross-level rigs (legitimately outside the room shell — clamping/reframing
  // them into the room parks the lens under the deck).
  if (_camElevClamp <= 1.5) universalFraming(cam, camera, ents, entityPos, entityChestY, env);
  const { width, depth } = gridExtent(env);
  const sceneScale = Math.max(width, depth);

  // Camera vertical truth: authored camera elevation (floor the camera stands
  // on, meters) + eye height. `height_m` overrides the default human eye
  // height for explicit high/low rigs (a 3.5m crane, a 0.4m floor cam).
  const camElev = (Number((camera || {}).elevation_m) || 0)
    || (typeof cam.elevAnchor === 'number' ? cam.elevAnchor : 0);
  const heightM = Number((camera || {}).height_m);
  // Preserve a deterministic shot-framing height already set by resolveCamera
  // (auto-positioned rigs); otherwise default to elevation + (height_m or eye).
  if (!(typeof cam.eyeY === 'number' && Number.isFinite(cam.eyeY))) {
    cam.eyeY = camElev + (Number.isFinite(heightM) && (camera || {}).height_m != null
      ? heightM : EYE_HEIGHT_M);
  }

  const solved = ents.map((e) => solveEntity(e, cam, sceneScale, registry, env));

  // Pairwise spatial grounding between cast members: true 3D separation and
  // its vertical component, so the prompt can state "A is N meters from B and
  // M meters ABOVE them" instead of two same-level frame-thirds buckets.
  const spatialPairs = [];
  const castSolved = solved.filter((e) => (e.kind || 'cast') === 'cast');
  for (let i = 0; i < castSolved.length; i++) {
    for (let j = i + 1; j < castSolved.length; j++) {
      const a = castSolved[i]; const b = castSolved[j];
      const dx = a.world_pos.x - b.world_pos.x;
      const dz = a.world_pos.z - b.world_pos.z;
      const dyP = (a.base_y || 0) - (b.base_y || 0);
      spatialPairs.push({
        a: a.id, b: b.id,
        distance_m: round(Math.sqrt(dx * dx + dz * dz + dyP * dyP)),
        lateral_m: round(Math.sqrt(dx * dx + dz * dz)),
        vertical_m: round(Math.abs(dyP)),
        higher: dyP > 0.5 ? a.id : (dyP < -0.5 ? b.id : ''),
      });
    }
  }

  // Exact aim point for the renderer's lookAt: target-locked global cameras
  // and focus orbits both carry one. aim_y picks the locked entity's chest
  // height (base_y + 1.2) so a camera above/below its subject tilts to it.
  let aim = null;
  let aimY = null;
  if (cam.aimAt) {
    aim = { x: round(cam.aimAt.x), z: round(cam.aimAt.z) };
    if (typeof cam.aimY2 === 'number') {
      // two-shot 3D centroid (vertical midpoint of the principals)
      aimY = round(cam.aimY2);
    } else {
      const lockId = cam.lockTarget || (camera && camera.mode === 'focus' ? camera.on : '');
      if (lockId) {
        const lockEnt = solved.find((e) => e.id === lockId);
        if (lockEnt && typeof lockEnt.base_y === 'number') aimY = round(lockEnt.base_y + 1.2);
      }
    }
  }

  const camOut = {
    pos: { x: round(cam.pos.x), z: round(cam.pos.z) },
    forward: { x: round(cam.forward.x), z: round(cam.forward.z) },
    cardinal: cam.facingCardinal,
    vertical: cam.vertical,
    elevation_m: round(camElev),
    eye_y: round(cam.eyeY),
  };
  if (aim) camOut.aim = aim;
  if (aimY != null) camOut.aim_y = aimY;
  if (camera && camera.mode === 'rig') camOut.rig = true;
  if (cam.targetsFit) camOut.targets_fit = cam.targetsFit;
  if (cam.fitFallback) camOut.fit_fallback = cam.fitFallback;
  if (cam.autoPositioned) camOut.auto_positioned = true;
  // OTS flag: the renderer keeps the foreground shoulder TIGHT instead of
  // applying the readability pullback (a real OTS wants the near figure close).
  if (camera && camera.mode === 'focus' && camera.ots) camOut.ots = true;

  return {
    camera_facing: cam.vertical === 'level' ? cam.facingCardinal : cam.vertical,
    camera: camOut,
    entities: solved,
    spatial_pairs: spatialPairs,
    visible_features: visibleFeatures(env, cam),
  };
}

// ---------------------------------------------------------------------------
// "What the camera sees": structures/openings within the forward half-space
// and roughly inside the horizontal FOV.
// ---------------------------------------------------------------------------
function visibleFeatures(env, cam) {
  const feats = [];
  const consider = [];
  for (const s of (env.structures || [])) {
    if (s.id && s.pos) consider.push({ id: s.id, desc: s.desc || s.id, pos: s.pos });
  }
  for (const op of wallOpenings(env)) {
    consider.push({ id: op.id, desc: op.desc || `${op.type} on ${op.side} wall`, pos: op.pos });
  }
  // The wall the camera faces is always "behind/at" the far side — include it.
  for (const wall of (env.walls || [])) {
    const side = String(wall.side || '').toLowerCase();
    if (side === cam.facingCardinal && wall.desc) {
      feats.push({ id: `${side}_wall`, desc: wall.desc, where: 'ahead' });
    }
  }
  for (const c of consider) {
    const d = sub(c.pos, cam.pos);
    const fwd = dot(d, cam.forward);
    if (fwd <= 0) continue; // behind camera
    const rt = dot(d, cam.right);
    const xNorm = (rt / fwd) / TAN_HALF_FOV;
    if (Math.abs(xNorm) > 1.4) continue; // generous edge for context
    feats.push({
      id: c.id,
      desc: c.desc,
      where: xNorm < -0.33 ? 'left' : xNorm > 0.33 ? 'right' : 'center',
    });
  }
  return feats;
}

// ---------------------------------------------------------------------------
// Location view derivation (public).
// Per cardinal wall: the wall description + any opening/structure toward it.
// ---------------------------------------------------------------------------
function deriveLocationViews(env) {
  const { halfW, halfD } = gridExtent(env);
  const wallBySide = {};
  for (const wall of (env.walls || [])) {
    wallBySide[String(wall.side || '').toLowerCase()] = wall;
  }
  const openings = wallOpenings(env);

  function viewFor(side) {
    const parts = [];
    const wall = wallBySide[side];
    if (wall && wall.desc) parts.push(wall.desc);
    for (const op of openings) {
      if (op.side === side && op.desc) parts.push(op.desc);
    }
    // Structures sitting toward this wall (in the half-space toward it).
    for (const s of (env.structures || [])) {
      if (!s.pos || !s.desc) continue;
      const toward = {
        north: s.pos.z < -halfD * 0.15,
        south: s.pos.z > halfD * 0.15,
        east: s.pos.x > halfW * 0.15,
        west: s.pos.x < -halfW * 0.15,
      }[side];
      if (toward) parts.push(s.desc);
    }
    return parts.join('; ');
  }

  const views = {
    northfacing: viewFor('north'),
    southfacing: viewFor('south'),
    eastfacing: viewFor('east'),
    westfacing: viewFor('west'),
  };

  // Exterior view: prefer an explicit env.exterior, else describe through the
  // largest opening (window/arch).
  let exterior_view = env.exterior || '';
  if (!exterior_view) {
    const windowish = openings.find((o) => o.type === 'window' || o.type === 'arch');
    if (windowish && windowish.desc) exterior_view = `through ${windowish.desc}`;
  }

  // Landmarks: prominent named structures with their cardinal placement.
  const landmarks = (env.structures || [])
    .filter((s) => s.id && (s.landmark || s.desc))
    .map((s) => {
      const p = s.pos || { x: 0, z: 0 };
      const side = Math.abs(p.x) > Math.abs(p.z)
        ? (p.x >= 0 ? 'east' : 'west')
        : (p.z >= 0 ? 'south' : 'north');
      return { id: s.id, description: s.desc || s.id, side };
    });

  return { ...views, exterior_view, landmarks };
}

module.exports = {
  CAM_DIRECTION_VOCAB,
  SCREEN_POS_VOCAB,
  FACING_VOCAB,
  EYE_DIR_VOCAB,
  DEPTH_TOKENS,
  HALF_FOV_RAD,
  solveFrame,
  deriveLocationViews,
  // internals exposed for the renderer + tests
  _internal: {
    buildAnchorRegistry, resolveAnchor, resolveCamera, solveEntity,
    visibleFeatures, gridExtent, wallOpenings, nearestCardinal,
    screenBucket, facingBucket, depthBucket, resolveSurfaceBaseY,
  },
};
