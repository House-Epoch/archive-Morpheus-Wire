import { z } from 'zod';
import { Matrix4, Quaternion, Vector3 } from 'three';
import { SceneDraftSchema, Vector3Schema, QuaternionSchema, type AttachmentSocket, type SceneDraft, type SceneNode } from './contracts.js';

const id = z.string().uuid();
const finite = z.number().finite();

export const MotionConstraintSchema = z.discriminatedUnion('kind', [
  z.object({kind: z.literal('grounding'), instance_id: id, floor_y: finite.min(-100).max(100)}).strict(),
  z.object({kind: z.literal('attachment'), child_id: id, parent_id: id, parent_socket: z.string().min(1).max(64), child_socket: z.string().min(1).max(64)}).strict(),
  z.object({kind: z.literal('contact'), a_id: id, b_id: id, min_separation_m: finite.min(0).max(20)}).strict(),
  z.object({kind: z.literal('look_at'), instance_id: id, target_id: id}).strict(),
]);
export type MotionConstraint = z.infer<typeof MotionConstraintSchema>;

export const PoseIntentSchema = z.object({
  instance_id: id,
  intent: z.enum(['stand', 'sit', 'hold', 'look', 'walk']),
  target_id: id.nullable(),
  socket_key: z.string().max(64).nullable(),
}).strict();
export type PoseIntent = z.infer<typeof PoseIntentSchema>;

export const MeshyMotionTrackSchema = z.object({
  id,
  instance_id: id,
  source: z.literal('meshy_text_to_motion'),
  prompt: z.string().trim().min(1).max(400),
  keys: z.array(z.object({tick: z.number().int().nonnegative().safe(), position: Vector3Schema, quaternion: QuaternionSchema}).strict()).min(2).max(500),
}).strict();
export type MeshyMotionTrack = z.infer<typeof MeshyMotionTrackSchema>;

export const NavigationNodeSchema = z.object({
  id: z.string().min(1).max(80),
  kind: z.enum(['area', 'opening', 'route']),
  position: Vector3Schema,
  radius_m: finite.positive().max(50),
}).strict();
export const NavigationEdgeSchema = z.object({
  from: z.string().min(1).max(80),
  to: z.string().min(1).max(80),
  kind: z.enum(['walk', 'door', 'connective']),
  length_m: finite.nonnegative().max(10_000),
}).strict();
export const NavigationGraphSchema = z.object({
  schema_version: z.literal('1.0'),
  nodes: z.array(NavigationNodeSchema).max(500),
  edges: z.array(NavigationEdgeSchema).max(2000),
}).strict();
export type NavigationGraph = z.infer<typeof NavigationGraphSchema>;

function ensureSocket(node: SceneNode, key: string, role: AttachmentSocket['role'], offset: [number, number, number]): void {
  const sockets = node.attachment_sockets ? [...node.attachment_sockets] : [];
  if (!sockets.some(s => s.key === key)) sockets.push({key, role, offset, quaternion: [0, 0, 0, 1], radius_m: 0.08});
  node.attachment_sockets = sockets;
}

/** Bind a child (held prop) to a named socket on the parent. Not a height offset. */
export function attachToSocket(input: SceneDraft, childId: string, parentId: string, parentSocket: string, childSocket = 'grip'): SceneDraft {
  const scene = structuredClone(input);
  const parent = scene.nodes.find(n => n.id === parentId);
  const child = scene.nodes.find(n => n.id === childId);
  if (!parent || !child) throw new Error('constraint_instance_missing');
  ensureSocket(parent, parentSocket, parentSocket.includes('hand') || parentSocket.includes('grip') ? 'grasp' : 'mount', parentSocket === 'right_hand' ? [0.22, 1.05, 0.08] : [0, 0, 0]);
  ensureSocket(child, childSocket, 'grasp', [0, 0, 0]);
  return solveMotionConstraints(scene, [{kind: 'attachment', child_id: childId, parent_id: parentId, parent_socket: parentSocket, child_socket: childSocket}]);
}
function socketsOf(node: SceneNode) {
  return node.attachment_sockets ?? [];
}
function socket(node: SceneNode, key: string) {
  const found = socketsOf(node).find(s => s.key === key);
  if (!found) throw new Error('attachment_socket_missing');
  return found;
}
function applyWorld(node: SceneNode, local: number[]): [number, number, number] {
  const p = new Vector3().fromArray(node.transform.position);
  const q = new Quaternion().fromArray(node.transform.quaternion);
  return new Vector3().fromArray(local).applyQuaternion(q).add(p).toArray();
}

/** Local, deterministic constraint solve. No external pose service. */
export function solveMotionConstraints(input: SceneDraft, constraints: MotionConstraint[]): SceneDraft {
  const scene = SceneDraftSchema.parse(structuredClone(input));
  const byId = new Map(scene.nodes.map(n => [n.id, n]));
  for (const raw of constraints) {
    const c = MotionConstraintSchema.parse(raw);
    if (c.kind === 'grounding') {
      const node = byId.get(c.instance_id); if (!node) throw new Error('constraint_instance_missing');
      const half = node.geometry.kind === 'box' ? node.geometry.height / 2 : node.geometry.kind === 'sphere' ? node.geometry.radius : node.geometry.kind === 'cylinder' ? node.geometry.height / 2 : 0;
      node.transform.position[1] = c.floor_y + half;
    } else if (c.kind === 'attachment') {
      const parent = byId.get(c.parent_id), child = byId.get(c.child_id);
      if (!parent || !child) throw new Error('constraint_instance_missing');
      const parentSocket = socket(parent, c.parent_socket);
      const childSocket = socket(child, c.child_socket);
      const world = applyWorld(parent, parentSocket.offset);
      const childQ = new Quaternion().fromArray(parent.transform.quaternion).multiply(new Quaternion().fromArray(parentSocket.quaternion));
      const childOffset = new Vector3().fromArray(childSocket.offset).applyQuaternion(childQ);
      child.transform.position = new Vector3().fromArray(world).sub(childOffset).toArray();
      child.transform.quaternion = childQ.normalize().toArray();
      child.parent_id = parent.id;
    } else if (c.kind === 'contact') {
      const a = byId.get(c.a_id), b = byId.get(c.b_id);
      if (!a || !b) throw new Error('constraint_instance_missing');
      const pa = new Vector3().fromArray(a.transform.position), pb = new Vector3().fromArray(b.transform.position);
      const delta = pa.clone().sub(pb); const dist = delta.length();
      if (dist < c.min_separation_m && dist > 1e-6) {
        const push = delta.normalize().multiplyScalar((c.min_separation_m - dist) / 2);
        a.transform.position = pa.add(push).toArray();
        b.transform.position = pb.sub(push).toArray();
      }
    } else {
      const node = byId.get(c.instance_id), target = byId.get(c.target_id);
      if (!node || !target) throw new Error('constraint_instance_missing');
      node.transform.quaternion = solveLookAt(node, target);
    }
  }
  return SceneDraftSchema.parse(scene);
}

export function solveLookAt(from: SceneNode, to: SceneNode): [number, number, number, number] {
  const matrix = new Matrix4().lookAt(
    new Vector3().fromArray(from.transform.position),
    new Vector3().fromArray(to.transform.position),
    new Vector3(0, 1, 0),
  );
  return new Quaternion().setFromRotationMatrix(matrix).normalize().toArray();
}

export function resolvePoseIntents(input: SceneDraft, intents: PoseIntent[]): SceneDraft {
  const constraints: MotionConstraint[] = [];
  for (const intent of intents.map(i => PoseIntentSchema.parse(i))) {
    if (intent.intent === 'sit' && intent.target_id && intent.socket_key) {
      constraints.push({kind: 'attachment', child_id: intent.instance_id, parent_id: intent.target_id, parent_socket: intent.socket_key, child_socket: 'hips'});
    } else if (intent.intent === 'hold' && intent.target_id && intent.socket_key) {
      constraints.push({kind: 'attachment', child_id: intent.target_id, parent_id: intent.instance_id, parent_socket: intent.socket_key, child_socket: 'grip'});
    } else if (intent.intent === 'look' && intent.target_id) {
      constraints.push({kind: 'look_at', instance_id: intent.instance_id, target_id: intent.target_id});
    } else if (intent.intent === 'stand' || intent.intent === 'walk') {
      constraints.push({kind: 'grounding', instance_id: intent.instance_id, floor_y: 0});
    }
  }
  const scene = structuredClone(input);
  const byId = new Map(scene.nodes.map(n => [n.id, n]));
  for (const c of constraints) {
    if (c.kind === 'look_at') {
      const node = byId.get(c.instance_id), target = byId.get(c.target_id);
      if (!node || !target) throw new Error('constraint_instance_missing');
      node.transform.quaternion = solveLookAt(node, target);
    }
  }
  return solveMotionConstraints(scene, constraints.filter(c => c.kind !== 'look_at'));
}

export function observeMeshyMotion(scene: SceneDraft, track: MeshyMotionTrack, constraints: MotionConstraint[]): SceneDraft {
  const parsed = MeshyMotionTrackSchema.parse(track);
  const draft = structuredClone(scene);
  const node = draft.nodes.find(n => n.id === parsed.instance_id);
  if (!node) throw new Error('motion_instance_missing');
  const last = parsed.keys[parsed.keys.length - 1]!;
  node.transform.position = last.position;
  node.transform.quaternion = last.quaternion;
  return solveMotionConstraints(draft, constraints);
}

export function deriveNavigationGraph(scene: SceneDraft): NavigationGraph {
  const parsed = SceneDraftSchema.parse(scene);
  const nodes: z.infer<typeof NavigationNodeSchema>[] = [];
  const edges: z.infer<typeof NavigationEdgeSchema>[] = [];
  for (const node of parsed.nodes) {
    if (node.geometry.kind === 'room') {
      nodes.push({id: `area:${node.id}`, kind: 'area', position: [node.transform.position[0], node.transform.position[1], node.transform.position[2]], radius_m: Math.min(node.geometry.width, node.geometry.depth) / 2});
      for (const opening of node.geometry.openings) {
        const wallZ = opening.wall === 'north' ? -node.geometry.depth / 2 : opening.wall === 'south' ? node.geometry.depth / 2 : 0;
        const wallX = opening.wall === 'west' ? -node.geometry.width / 2 : opening.wall === 'east' ? node.geometry.width / 2 : opening.offset + opening.width / 2 - node.geometry.width / 2;
        const pos: [number, number, number] = [node.transform.position[0] + wallX, node.transform.position[1], node.transform.position[2] + wallZ];
        const openingId = `opening:${opening.id}`;
        nodes.push({id: openingId, kind: 'opening', position: pos, radius_m: opening.width / 2});
        edges.push({from: `area:${node.id}`, to: openingId, kind: 'door', length_m: Math.hypot(wallX, wallZ)});
        edges.push({from: openingId, to: `area:${node.id}`, kind: 'door', length_m: Math.hypot(wallX, wallZ)});
      }
    }
  }
  return NavigationGraphSchema.parse({schema_version: '1.0', nodes, edges});
}

export const ConnectiveSpaceSchema = z.object({
  from_location_id: id,
  to_location_id: id,
  kind: z.enum(['corridor', 'road', 'path']),
  length_m: finite.positive().max(5000),
  width_m: finite.positive().max(50),
  segments: z.number().int().min(1).max(40),
}).strict();
export type ConnectiveSpace = z.infer<typeof ConnectiveSpaceSchema>;

export function extendConnectiveSpace(base: SceneDraft, space: ConnectiveSpace): SceneDraft {
  const parsed = ConnectiveSpaceSchema.parse(space);
  const scene = structuredClone(base);
  const step = parsed.length_m / parsed.segments;
  for (let i = 0; i < parsed.segments; i++) {
    scene.nodes.push({
      id: mintNodeId(),
      name: `${parsed.kind} ${i + 1}`,
      entity_id: null,
      entity_revision_id: null,
      parent_id: null,
      geometry: {kind: 'box', width: parsed.width_m, height: 0.05, depth: step},
      transform: {position: [0, 0.025, i * step + step / 2], quaternion: [0, 0, 0, 1], scale: [1, 1, 1]},
      color: parsed.kind === 'road' ? '#3a3f46' : '#6b5a43',
      visible: true,
      semantic_role: 'structure',
    });
  }
  return SceneDraftSchema.parse(scene);
}

/** Swap a placeholder block for a validated model while preserving world placement. */
export function promotePlaceholder(scene: SceneDraft, placeholderId: string, model: Extract<SceneNode['geometry'], {kind: 'model'}>, name?: string): SceneDraft {
  const draft = structuredClone(scene);
  const node = draft.nodes.find(n => n.id === placeholderId);
  if (!node) throw new Error('placeholder_missing');
  if (node.geometry.kind === 'model') throw new Error('placeholder_already_promoted');
  node.geometry = model;
  node.semantic_role = node.entity_id ? 'cast_representation' : 'prop';
  if (name) node.name = name;
  return SceneDraftSchema.parse(draft);
}

function mintNodeId(): string {
  const cryptoObj = globalThis.crypto;
  if (cryptoObj && typeof cryptoObj.randomUUID === 'function') return cryptoObj.randomUUID();
  const bytes = cryptoObj?.getRandomValues?.(new Uint8Array(16));
  if (!bytes) throw new Error('uuid_entropy_unavailable');
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
