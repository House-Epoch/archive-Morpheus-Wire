import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkinnedModel } from 'three/examples/jsm/utils/SkeletonUtils.js';

import {
  NAMED_CAST_CATALOG_POSE_CODES,
  NAMED_CAST_CONTACT_CALIBRATION,
  NAMED_CAST_DERIVED_POSE_CODES,
  NAMED_CAST_INDEXED_POSE_VARIANTS,
  NAMED_CAST_SKELETON_PRESET,
  namedCastSeatVerticalOffset,
  resolveNamedCastSkeletonPose,
  selectNamedCastSupportSurface,
} from '../public/named-cast-skeleton-preset.js';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { parseSpatialLang } from '../src/mtl/parser.mjs';
import { loadRegistry } from '../src/registry.mjs';

const registry = await loadRegistry();
const HEADER = 'W seed=27041 u=m tod=day scope=lot';

if (!globalThis.ProgressEvent) {
  globalThis.ProgressEvent = class ProgressEvent extends Event {
    constructor(type, init = {}) {
      super(type);
      Object.assign(this, init);
    }
  };
}

function parseGlb(buffer) {
  let offset = 12;
  let document = null;
  while (offset < buffer.length) {
    const length = buffer.readUInt32LE(offset);
    const type = buffer.toString('ascii', offset + 4, offset + 8);
    if (type === 'JSON') {
      document = JSON.parse(buffer.subarray(offset + 8, offset + 8 + length).toString('utf8').replace(/\0+$/u, ''));
    }
    offset += 8 + length;
  }
  assert.ok(document);
  return document;
}

function applyStaticPose(root, poseValue) {
  const resolved = resolveNamedCastSkeletonPose(poseValue);
  for (const [boneName, quaternion] of Object.entries(resolved.bones)) {
    root.getObjectByName(boneName)?.quaternion.fromArray(quaternion).normalize();
  }
  root.quaternion.fromArray(resolved.rootQuaternion).normalize();
  root.updateMatrixWorld(true);
  return resolved;
}

function surfaceCandidate(primitive) {
  const size = new THREE.Vector3(...primitive.size);
  const center = new THREE.Vector3(...primitive.position);
  const half = size.clone().multiplyScalar(0.5);
  return {
    primitive,
    size,
    bounds: new THREE.Box3(center.clone().sub(half), center.clone().add(half)),
  };
}

test('named-cast skeleton preset covers the exact pose catalog plus targeted derived poses', () => {
  assert.deepEqual(NAMED_CAST_CATALOG_POSE_CODES, registry.poses.map(({ code }) => code));
  assert.deepEqual(NAMED_CAST_DERIVED_POSE_CODES, ['lay', 'kne']);
  assert.deepEqual(
    Object.keys(NAMED_CAST_SKELETON_PRESET.poses).sort(),
    [...NAMED_CAST_CATALOG_POSE_CODES, ...NAMED_CAST_DERIVED_POSE_CODES].sort(),
  );
  assert.equal(NAMED_CAST_SKELETON_PRESET.authoredHeightM, 1.65);
  assert.deepEqual(NAMED_CAST_SKELETON_PRESET.axes, { up: '+Y', forward: '+Z', right: '+X' });
  assert.deepEqual(NAMED_CAST_INDEXED_POSE_VARIANTS, {
    gst: ['wave', 'point', 'open-arms'],
    war: ['guard', 'strike', 'wide-guard'],
  });
});

test('every preset quaternion is finite, normalized, and bound to the pinned GLB rig', async () => {
  const gltf = parseGlb(await readFile(new URL('../public/assets/named-cast-mannequin.glb', import.meta.url)));
  const jointNames = gltf.skins[0].joints.map((index) => gltf.nodes[index].name);
  const jointSet = new Set(jointNames);
  const signature = createHash('sha256').update(jointNames.join('\n')).digest('hex');
  assert.equal(signature, NAMED_CAST_SKELETON_PRESET.jointSignature);
  assert.deepEqual(jointNames, NAMED_CAST_SKELETON_PRESET.jointOrder);
  assert.ok(Object.values(NAMED_CAST_SKELETON_PRESET.joints).every((name) => jointSet.has(name)));

  for (const pose of Object.values(NAMED_CAST_SKELETON_PRESET.poses)) {
    for (const variant of pose.variants) {
      for (const [bone, quaternion] of Object.entries(variant.bones)) {
        assert.ok(jointSet.has(bone), `unknown ${bone}`);
        assert.equal(quaternion.length, 4);
        assert.ok(quaternion.every(Number.isFinite));
        assert.ok(Math.abs(Math.hypot(...quaternion) - 1) < 2e-6, `${bone} quaternion is normalized`);
      }
      assert.ok(Math.abs(Math.hypot(...variant.rootQuaternion) - 1) < 2e-6);
      if (variant.kind === 'clip-sample') {
        assert.ok(gltf.animations.some(({ name }) => name === variant.clip.name));
        assert.ok(variant.clip.sampleTimeS >= 0);
      }
    }
  }
});

test('catalog support selection finds physical seat, lay, and kneel surfaces', () => {
  const sitExpectations = {
    ch: ':seat',
    tl: ':bowl',
    sf: ':seat',
    ac: ':seat',
    bn: ':seat',
    bs: ':seat',
    bo: ':seat',
  };
  const layExpectations = { bd: ':mattress', sf: ':seat', bt: ':well' };
  const lines = [HEADER];
  let x = 0;
  for (const code of new Set([...Object.keys(sitExpectations), ...Object.keys(layExpectations)])) {
    lines.push(`P ${code} ${code}target @${x},0,0`);
    x += 3;
  }
  const scene = compileSpatialLang(lines.join('\n'), registry).scene;
  const choose = (poseCode, code) => selectNamedCastSupportSurface(
    poseCode,
    scene.primitives.filter(({ entityId }) => entityId === `${code}target`).map(surfaceCandidate),
  ).primitive.id;

  for (const [code, suffix] of Object.entries(sitExpectations)) assert.ok(choose('sit', code).endsWith(suffix), code);
  for (const [code, suffix] of Object.entries(layExpectations)) assert.ok(choose('lay', code).endsWith(suffix), code);
  assert.ok(choose('kne', 'bd').endsWith(':mattress'));
});

test('seat calibration preserves support contact without sinking below the support base', async () => {
  const buffer = await readFile(new URL('../public/assets/named-cast-mannequin.glb', import.meta.url));
  const payload = buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  const gltf = await new GLTFLoader().parseAsync(payload, '');
  const seated = cloneSkinnedModel(gltf.scene);
  applyStaticPose(seated, 'sit');
  const actorScale = 1.9 / NAMED_CAST_SKELETON_PRESET.authoredHeightM;
  seated.scale.setScalar(actorScale);
  seated.updateMatrixWorld(true);
  const posedBounds = new THREE.Box3().setFromObject(seated, true);
  const hipsY = seated.getObjectByName('Hips').getWorldPosition(new THREE.Vector3()).y;
  const supportTopY = 0.4455;
  const supportBaseY = 0;
  const offset = namedCastSeatVerticalOffset({
    actorScale,
    posedMinY: posedBounds.min.y,
    hipsY,
    supportTopY,
    supportBaseY,
  });
  assert.ok(posedBounds.min.y + offset >= supportBaseY - 1e-9);
  assert.ok(
    hipsY + offset
      >= supportTopY + NAMED_CAST_CONTACT_CALIBRATION.seat.hipsAboveSurfaceM * actorScale - 1e-9,
  );
});

test('retuned kneel contacts with the knees and lean is visually distinct', async () => {
  const buffer = await readFile(new URL('../public/assets/named-cast-mannequin.glb', import.meta.url));
  const payload = buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  const gltf = await new GLTFLoader().parseAsync(payload, '');
  const kneeling = cloneSkinnedModel(gltf.scene);
  const leaning = cloneSkinnedModel(gltf.scene);
  applyStaticPose(kneeling, 'kne');
  applyStaticPose(leaning, 'lean');

  const kneelingBounds = new THREE.Box3().setFromObject(kneeling, true);
  for (const kneeName of ['LeftLeg', 'RightLeg']) {
    const kneeY = kneeling.getObjectByName(kneeName).getWorldPosition(new THREE.Vector3()).y;
    assert.ok(kneeY - kneelingBounds.min.y < 0.05, `${kneeName} contacts the support plane`);
  }
  const hips = leaning.getObjectByName('Hips').getWorldPosition(new THREE.Vector3());
  const head = leaning.getObjectByName('Head').getWorldPosition(new THREE.Vector3());
  assert.ok(head.z - hips.z > 0.09, 'lean silhouette has a readable forward displacement');
  assert.equal(resolveNamedCastSkeletonPose('walk').clip.sampleTimeS, 0.733333);
  assert.equal(resolveNamedCastSkeletonPose('run').clip.sampleTimeS, 0.433333);
});

test('indexed gesture and combat poses resolve deterministically without repurposing unknown slots', () => {
  assert.equal(resolveNamedCastSkeletonPose(null).code, 'idle');
  assert.equal(resolveNamedCastSkeletonPose({ code: 'gst', index: 0 }).variant, 'wave');
  assert.equal(resolveNamedCastSkeletonPose({ code: 'gst', index: 1 }).variant, 'point');
  assert.equal(resolveNamedCastSkeletonPose({ code: 'gst', index: 2 }).variant, 'open-arms');
  const futureGesture = resolveNamedCastSkeletonPose({ code: 'gst', index: 27 });
  assert.equal(futureGesture.authoredIndex, 27);
  assert.equal(futureGesture.variantIndex, 0);
  assert.equal(futureGesture.variant, 'wave');
  assert.equal(resolveNamedCastSkeletonPose({ code: 'cbt', index: 1 }).variant, 'strike');
  assert.equal(resolveNamedCastSkeletonPose('knl').code, 'kne');
  assert.ok(Object.isFrozen(futureGesture));
  assert.ok(Object.isFrozen(futureGesture.bones));
});

test('skinned clones keep pose state isolated and bent silhouettes retain their natural height', async () => {
  const buffer = await readFile(new URL('../public/assets/named-cast-mannequin.glb', import.meta.url));
  const payload = buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  const gltf = await new GLTFLoader().parseAsync(payload, '');
  const sourceArm = gltf.scene.getObjectByName('RightArm').quaternion.toArray();
  const idle = cloneSkinnedModel(gltf.scene);
  const seated = cloneSkinnedModel(gltf.scene);
  const gesture = cloneSkinnedModel(gltf.scene);
  applyStaticPose(idle, 'idle');
  applyStaticPose(seated, 'sit');
  applyStaticPose(gesture, { code: 'gst', index: 1 });

  assert.deepEqual(gltf.scene.getObjectByName('RightArm').quaternion.toArray(), sourceArm);
  assert.notDeepEqual(idle.getObjectByName('RightArm').quaternion.toArray(), gesture.getObjectByName('RightArm').quaternion.toArray());
  assert.notEqual(
    idle.getObjectByProperty('isSkinnedMesh', true).skeleton,
    seated.getObjectByProperty('isSkinnedMesh', true).skeleton,
  );
  const idleHeight = new THREE.Box3().setFromObject(idle, true).getSize(new THREE.Vector3()).y;
  const seatedHeight = new THREE.Box3().setFromObject(seated, true).getSize(new THREE.Vector3()).y;
  assert.ok(seatedHeight < idleHeight * 0.9, 'seated pose remains shorter than standing before placement');
});

test('targeted sit, lay, and kne relations stamp final Scene IR and label poses', () => {
  const result = compileSpatialLang([
    HEADER,
    'P ch seat @-3,0,0',
    'P bd bed @3,0,0',
    'P cp mat @0,0,3',
    'C sitter @-3,0,0 sit=seat label="Sitter"',
    'C sleeper @3,0,0 lay=bed label="Sleeper"',
    'C kneeler @0,0,3 kne=mat label="Kneeler"',
  ].join('\n'), registry);

  assert.deepEqual(result.scene.poses, {
    sitter: { code: 'sit', index: null },
    sleeper: { code: 'lay', index: null },
    kneeler: { code: 'kne', index: null },
  });
  assert.equal(result.scene.labels.find(({ id }) => id === 'sitter').pose, 'sit');
  assert.equal(result.scene.labels.find(({ id }) => id === 'sleeper').pose, 'lay');
  assert.equal(result.scene.labels.find(({ id }) => id === 'kneeler').pose, 'kne');
});

test('targeted act relations win independent of token order and enter timeline pose data', () => {
  const result = compileSpatialLang([
    HEADER,
    'P ch seat @-2,0,0',
    'P cp mat @2,0,0',
    'C ada @-2,0,0 pose=idle',
    'C bo @2,0,0 pose=walk',
    'A @t=1 ada pose=idle sit=seat ; bo kne=mat pose=walk',
  ].join('\n'), registry);

  assert.deepEqual(result.scene.poses.ada, { code: 'sit', index: null });
  assert.deepEqual(result.scene.poses.bo, { code: 'kne', index: null });
  assert.deepEqual(result.scene.timeline.frames[0].actors.map(({ pose }) => pose), [
    { code: 'sit', index: null },
    { code: 'kne', index: null },
  ]);
});

test('explicit indexed catalog poses retain their full descriptor for the renderer', () => {
  const result = compileSpatialLang([
    HEADER,
    'C gesture @-1,0,0 pose=gst(2)',
    'C fighter @1,0,0 pose=war(9)',
  ].join('\n'), registry);
  assert.deepEqual(result.scene.poses.gesture, { code: 'gst', index: 2 });
  assert.deepEqual(result.scene.poses.fighter, { code: 'war', index: 9 });
});

test('one actor state rejects ambiguous combinations of targeted physical poses', () => {
  for (const line of [
    'C ada @0,0,0 sit=chair lay=bed',
    'L ada sit=chair kne=mat',
    'A @t=0 ada lay=bed sit=chair',
  ]) {
    assert.throws(
      () => parseSpatialLang([HEADER, line].join('\n')),
      /Use at most one of sit=, lay=, or kne=/u,
    );
  }
});

test('historical act-facing relations are marked as non-applied for support alignment', () => {
  const result = compileSpatialLang([
    HEADER,
    'P ch seat @0,0,0',
    'P pl marker @3,0,0',
    'C ada @seat sit=seat',
    'A @t=1 ada face=marker',
  ].join('\n'), registry);
  assert.equal(result.scene.relations.find(({ code }) => code === 'face').facingApplied, false);
});
