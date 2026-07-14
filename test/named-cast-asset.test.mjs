import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import { NAMED_CAST_SKELETON_PRESET } from '../public/named-cast-skeleton-preset.js';

const ASSET_URL = new URL('../public/assets/named-cast-mannequin.glb', import.meta.url);
const EXPECTED_SHA256 = 'eb1a60970c243519b0afc203a4b758bba0449c8806d6d40c93e08694c813e27f';

function parseGlb(buffer) {
  assert.equal(buffer.toString('utf8', 0, 4), 'glTF');
  assert.equal(buffer.readUInt32LE(4), 2);
  assert.equal(buffer.readUInt32LE(8), buffer.length);
  let offset = 12;
  let document = null;
  while (offset < buffer.length) {
    const length = buffer.readUInt32LE(offset);
    const type = buffer.readUInt32LE(offset + 4);
    offset += 8;
    if (type === 0x4e4f534a) {
      document = JSON.parse(buffer.toString('utf8', offset, offset + length).replace(/\0+$/u, ''));
    }
    offset += length;
  }
  assert.ok(document, 'GLB contains a JSON document chunk');
  return document;
}

test('named-cast GLB is pinned, self-contained, rigged, and inside its measured source envelope', async () => {
  const buffer = await readFile(ASSET_URL);
  const gltf = parseGlb(buffer);
  assert.equal(buffer.length, 101336);
  assert.equal(createHash('sha256').update(buffer).digest('hex'), EXPECTED_SHA256);
  assert.equal(NAMED_CAST_SKELETON_PRESET.assetSha256, EXPECTED_SHA256);
  assert.equal(gltf.asset.version, '2.0');
  assert.ok(gltf.buffers.every(({ uri }) => uri == null), 'binary payload must remain embedded');
  assert.ok((gltf.images ?? []).every(({ uri }) => uri == null), 'asset must not fetch external images');
  assert.deepEqual(gltf.extensionsRequired ?? [], []);
  assert.equal(gltf.meshes.length, 1);
  assert.equal(gltf.meshes[0].primitives.length, 1);

  const primitive = gltf.meshes[0].primitives[0];
  const position = gltf.accessors[primitive.attributes.POSITION];
  const indices = gltf.accessors[primitive.indices];
  assert.equal(position.count, 611);
  assert.equal(indices.count / 3, 1054);
  const roundedMin = position.min.map((value) => Math.round(value * 1e6) / 1e6);
  assert.deepEqual([roundedMin[0], roundedMin[2]], [-0.808855, -0.138038]);
  assert.ok(Math.abs(roundedMin[1]) < 1e-6, 'source mesh is grounded at Y=0');
  assert.deepEqual(position.max.map((value) => Math.round(value * 1e6) / 1e6), [0.808855, 1.65, 0.138038]);
  assert.equal(gltf.skins.length, 1);
  assert.equal(gltf.skins[0].joints.length, 24);
  assert.deepEqual(
    gltf.skins[0].joints.map((index) => gltf.nodes[index].name),
    NAMED_CAST_SKELETON_PRESET.jointOrder,
  );
  assert.ok(gltf.nodes.some(({ name }) => name === 'headfront'), 'headfront bone preserves the +Z facing cue');
  assert.deepEqual(gltf.animations.map(({ name }) => name), ['Running', 'Walking']);
  assert.deepEqual(gltf.materials ?? [], []);
  assert.deepEqual(gltf.textures ?? [], []);
  assert.deepEqual(gltf.images ?? [], []);
});

test('browser integration pins integrity, applies the skeleton preset, and serves only allowlisted local modules', async () => {
  const [renderer, preset, server] = await Promise.all([
    readFile(new URL('../public/renderer.js', import.meta.url), 'utf8'),
    readFile(new URL('../public/named-cast-skeleton-preset.js', import.meta.url), 'utf8'),
    readFile(new URL('../server.mjs', import.meta.url), 'utf8'),
  ]);
  assert.match(renderer, /actor\.person\.key_cast/u);
  assert.match(renderer, /sha256-6xpglwwkNRmwr8IDpLdYu6BEnIgG1tQMk\+CGlMgT4n8=/u);
  assert.match(renderer, /resolveNamedCastSkeletonPose\(poseValue\)/u);
  assert.match(renderer, /this\.namedCastAsset\.sourceHeight/u);
  assert.match(renderer, /poseAuthoredIndex/u);
  assert.match(renderer, /Named cast rig signature mismatch/u);
  assert.match(preset, /spatiallang-humanoid-skeleton-preset/u);
  assert.match(preset, /Walking/u);
  assert.match(preset, /Running/u);
  assert.match(renderer, /namedCastKey = primitive\.entityId \?\? String\(primitive\.id \?\? ''\)\.split\(':'\)\[0\]/u);
  assert.match(renderer, /substitutedNamedCast\.has\(namedCastKey\)/u);
  assert.match(renderer, /this\.namedCastAssetPromise = null/u);
  assert.match(server, /\/assets\/named-cast-mannequin\.glb/u);
  assert.match(server, /\/named-cast-skeleton-preset\.js/u);
  assert.match(server, /model\/gltf-binary/u);
  assert.match(server, /\/vendor\/examples\/jsm\/loaders\/GLTFLoader\.js/u);
  assert.match(server, /THREE_ADDON_FILES/u);
});
