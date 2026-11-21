import { randomUUID } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { emptyScene, type SceneNode } from './contracts.js';
import { deriveNavigationGraph, extendConnectiveSpace, observeMeshyMotion, promotePlaceholder, resolvePoseIntents, solveMotionConstraints, attachToSocket } from './motion-solve.js';
import { continuousBoundary } from './motion.js';

const node = (overrides: Partial<SceneNode> = {}): SceneNode => ({
  id: randomUUID(), name: 'Unit', entity_id: null, entity_revision_id: null, parent_id: null,
  geometry: {kind: 'box', width: 1, height: 2, depth: 1},
  transform: {position: [0, 4, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]},
  color: '#aabbcc', visible: true, semantic_role: 'prop',
  ...overrides,
});

describe('local motion contracts', () => {
  it('grounds, attaches, separates contact, and looks without an external pose API', () => {
    const seat = node({
      name: 'Seat',
      geometry: {kind: 'box', width: 1, height: 1, depth: 1},
      transform: {position: [2, 0.5, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]},
      attachment_sockets: [{key: 'seat', role: 'seat', offset: [0, 0.5, 0], quaternion: [0, 0, 0, 1], radius_m: 0.2}],
    });
    const hips = node({
      name: 'Cast',
      attachment_sockets: [{key: 'hips', role: 'seat', offset: [0, 0, 0], quaternion: [0, 0, 0, 1], radius_m: 0.1}],
    });
    const looker = node({name: 'Looker', transform: {position: [0, 1, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]}});
    const target = node({name: 'Target', transform: {position: [4, 1, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]}});
    const a = node({name: 'A', transform: {position: [0, 1, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]}});
    const b = node({name: 'B', transform: {position: [0.1, 1, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]}});
    const scene = {...emptyScene(), nodes: [seat, hips, looker, target, a, b]};
    const grounded = solveMotionConstraints(scene, [{kind: 'grounding', instance_id: hips.id, floor_y: 0}]);
    expect(grounded.nodes.find(n => n.id === hips.id)!.transform.position[1]).toBe(1);
    const seated = resolvePoseIntents({...emptyScene(), nodes: [seat, hips]}, [{instance_id: hips.id, intent: 'sit', target_id: seat.id, socket_key: 'seat'}]);
    expect(seated.nodes.find(n => n.id === hips.id)!.parent_id).toBe(seat.id);
    const lantern = node({name: 'Lantern', geometry: {kind: 'sphere', radius: 0.08}, transform: {position: [9, 9, 9], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]}});
    const held = attachToSocket({...emptyScene(), nodes: [hips, lantern]}, lantern.id, hips.id, 'right_hand', 'grip');
    expect(held.nodes.find(n => n.id === lantern.id)!.parent_id).toBe(hips.id);
    expect(held.nodes.find(n => n.id === hips.id)!.attachment_sockets?.some(s => s.key === 'right_hand')).toBe(true);
    expect(held.nodes.find(n => n.id === lantern.id)!.transform.position[1]).not.toBe(hips.transform.position[1]);
    const looking = solveMotionConstraints(scene, [{kind: 'look_at', instance_id: looker.id, target_id: target.id}]);
    expect(looking.nodes.find(n => n.id === looker.id)!.transform.quaternion[1]).not.toBe(0);
    const separated = solveMotionConstraints(scene, [{kind: 'contact', a_id: a.id, b_id: b.id, min_separation_m: 1}]);
    const pa = separated.nodes.find(n => n.id === a.id)!.transform.position;
    const pb = separated.nodes.find(n => n.id === b.id)!.transform.position;
    expect(Math.hypot(pa[0] - pb[0], pa[1] - pb[1], pa[2] - pb[2])).toBeGreaterThanOrEqual(0.99);
  });
  it('derives a navigation graph from rooms, extends connective space, and promotes placeholders in place', () => {
    const room = node({
      geometry: {kind: 'room', width: 8, depth: 6, height: 3, wall_thickness: 0.2, floor: true, ceiling: false, openings: [{id: randomUUID(), wall: 'south', offset: 3.5, bottom: 0, width: 1, height: 2}]},
      transform: {position: [0, 0, 0], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]},
      semantic_role: 'structure',
    });
    const graph = deriveNavigationGraph({...emptyScene(), nodes: [room]});
    expect(graph.nodes.some(n => n.kind === 'opening')).toBe(true);
    const road = extendConnectiveSpace(emptyScene(), {from_location_id: randomUUID(), to_location_id: randomUUID(), kind: 'road', length_m: 12, width_m: 4, segments: 3});
    expect(road.nodes).toHaveLength(3);
    const placeholder = node({name: 'Car block'});
    const promoted = promotePlaceholder({...emptyScene(), nodes: [placeholder]}, placeholder.id, {
      kind: 'model', representation_id: randomUUID(), representation_revision_id: randomUUID(), artifact_id: randomUUID(), artifact_revision_id: randomUUID(),
    }, 'Real car');
    expect(promoted.nodes[0]!.geometry.kind).toBe('model');
    expect(promoted.nodes[0]!.transform.position).toEqual(placeholder.transform.position);
    expect(promoted.nodes[0]!.name).toBe('Real car');
  });
  it('observes Meshy tracks locally and represents continuous storyboard joins', () => {
    const body = node();
    const observed = observeMeshyMotion({...emptyScene(), nodes: [body]}, {
      id: randomUUID(), instance_id: body.id, source: 'meshy_text_to_motion', prompt: 'Walk forward',
      keys: [{tick: 0, position: [0, 1, 0], quaternion: [0, 0, 0, 1]}, {tick: 24000, position: [2, 4, 0], quaternion: [0, 0, 0, 1]}],
    }, [{kind: 'grounding', instance_id: body.id, floor_y: 0}]);
    expect(observed.nodes[0]!.transform.position[1]).toBe(1);
    expect(continuousBoundary({transition: 'continuous'})).toBe(true);
    expect(continuousBoundary({transition: 'cut'})).toBe(false);
  });
});
