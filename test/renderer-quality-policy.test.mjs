import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import * as THREE from 'three';

const rendererSource = await readFile(new URL('../public/renderer.js', import.meta.url), 'utf8');
const profile = JSON.parse(
  await readFile(new URL('../spec/spatiallang-web-lowram.profile.json', import.meta.url), 'utf8'),
);

function extractFunction(name) {
  const start = rendererSource.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `${name} implementation is present`);
  const bodyStart = rendererSource.indexOf('{', start);
  let depth = 0;
  for (let index = bodyStart; index < rendererSource.length; index += 1) {
    if (rendererSource[index] === '{') depth += 1;
    if (rendererSource[index] === '}') depth -= 1;
    if (depth === 0) return rendererSource.slice(start, index + 1);
  }
  throw new Error(`Could not extract ${name}`);
}

test('renderer instances exact meter dimensions from shared unit geometry', () => {
  const geometryKey = rendererSource.match(/function geometryKey\(primitive\) \{[\s\S]*?\n\}/u)?.[0] ?? '';
  assert.ok(geometryKey, 'geometryKey implementation is present');
  assert.doesNotMatch(geometryKey, /primitive\.(?:size|radius|height)/u);
  assert.match(rendererSource, /new THREE\.BoxGeometry\(1, 1, 1, 1, 1, 1\)/u);
  assert.match(rendererSource, /new THREE\.SphereGeometry\(0\.5, widthSegments, heightSegments\)/u);
  assert.match(rendererSource, /new THREE\.ConeGeometry\(0\.5, 1,/u);
  assert.match(rendererSource, /new THREE\.CylinderGeometry\(0\.5, 0\.5, 1,/u);
  assert.match(rendererSource, /new THREE\.Vector3\(\.\.\.primitiveDimensions\(primitive\)\)/u);
  assert.match(rendererSource, /mesh\.computeBoundingBox\(\)/u);
  assert.match(rendererSource, /mesh\.computeBoundingSphere\(\)/u);
});

test('world bounds dynamically drive the ground, grid, atmosphere, and camera range', () => {
  assert.match(rendererSource, /configureWorldScale\(measuredBounds, cameras = \[\]\)/u);
  assert.match(rendererSource, /this\.updateMetricGround\(horizontalSpan \* 1\.2, center\)/u);
  assert.match(rendererSource, /this\.sceneFarM = Math\.max\(MIN_CAMERA_FAR_M, diagonalM \* 4,/u);
  assert.match(rendererSource, /farthestShotM \* 1\.25/u);
  assert.match(rendererSource, /this\.farthestShotM \* 1\.35/u);
  assert.match(rendererSource, /currentCameraRangeM \* 1\.25/u);
  assert.match(rendererSource, /this\.spherical\.radius = Math\.max\(8, fitDistance \* 1\.18\)/u);
  assert.doesNotMatch(rendererSource, /fitDistance \* 1\.18, 8, 140/u);
  assert.match(rendererSource, /this\.updateCameraClipping\(\)/u);
  assert.match(rendererSource, /dataset\.groundSpanM/u);
  assert.match(rendererSource, /dataset\.cameraFarM/u);
});

test('adaptive clipping retains first-person detail and improves mile-scale orbit depth precision', () => {
  const adaptiveNear = new Function(
    'FIRST_PERSON_NEAR_M',
    `${extractFunction('adaptiveCameraNear')}; return adaptiveCameraNear;`,
  )(0.05);
  assert.equal(adaptiveNear(3, 2, 'first-person'), 0.05);
  const mileRadiusM = Math.hypot(1609.344, 1609.344) / 2;
  const orbitNearM = adaptiveNear(3300, mileRadiusM, 'orbit');
  assert.ok(orbitNearM > 1000, `expected kilometer-scale near plane, got ${orbitNearM}`);
  assert.match(rendererSource, /this\.camera\.near = requiredNear/u);
  assert.match(rendererSource, /dataset\.cameraNearM/u);
});

test('projected shadow fit contains every square-mile world corner', () => {
  const projectedBoundsForCamera = new Function(
    'THREE',
    `${extractFunction('projectedShadowBounds')}; return projectedShadowBounds;`,
  )(THREE);
  const sideM = 1609.344;
  const size = [sideM, 100, sideM];
  const center = [0, 50, 0];
  const diagonalM = Math.hypot(...size);
  const radiusM = diagonalM / 2;
  const horizontalSpan = sideM;
  const lightRange = Math.max(45, horizontalSpan * 0.9, radiusM * 1.5);
  const light = new THREE.DirectionalLight();
  light.position.set(
    center[0] + lightRange * 0.35,
    center[1] + lightRange * 0.72,
    center[2] + lightRange * 0.25,
  );
  light.target.position.set(...center);
  light.updateMatrixWorld(true);
  light.target.updateMatrixWorld(true);
  light.shadow.updateMatrices(light);
  const worldBounds = {
    min: [-sideM / 2, 0, -sideM / 2],
    max: [sideM / 2, 100, sideM / 2],
  };
  const fitted = projectedBoundsForCamera(worldBounds, light.shadow.camera, diagonalM * 0.05);
  for (const x of [worldBounds.min[0], worldBounds.max[0]]) {
    for (const y of [worldBounds.min[1], worldBounds.max[1]]) {
      for (const z of [worldBounds.min[2], worldBounds.max[2]]) {
        const point = new THREE.Vector3(x, y, z).applyMatrix4(light.shadow.camera.matrixWorldInverse);
        const depth = -point.z;
        assert.ok(point.x >= fitted.left && point.x <= fitted.right);
        assert.ok(point.y >= fitted.bottom && point.y <= fitted.top);
        assert.ok(depth >= fitted.near && depth <= fitted.far);
      }
    }
  }
  assert.match(rendererSource, /SHADOW_DEPTH_BIAS_M \/ shadowDepthM/u);
  assert.match(rendererSource, /this\.keyLight\?\.shadow\?\.dispose\?\.\(\)/u);
});

test('quality policy uses adaptive profile-bounded pixels and one filtered shadow light', () => {
  assert.equal(profile.budgets.devicePixelRatio, 1.5);
  assert.equal(profile.render.maxDevicePixelRatio, 1.5);
  assert.equal(profile.budgets.shadowCastingLights, 1);
  assert.equal(profile.render.shadowsDefault, 'single-directional');
  assert.match(rendererSource, /powerPreference: 'high-performance'/u);
  assert.match(rendererSource, /adaptivePixelRatio\(width, height\)/u);
  assert.match(rendererSource, /PROFILE_MAX_RENDER_PIXELS \/ cssPixels/u);
  assert.match(rendererSource, /this\.renderer\.shadowMap\.type = THREE\.PCFShadowMap/u);
  assert.doesNotMatch(rendererSource, /PCFSoftShadowMap/u);
  assert.match(rendererSource, /this\.keyLight\.castShadow = true/u);
  assert.match(rendererSource, /mesh\.castShadow = \(first\.opacity \?\? 1\) >= 0\.99 && !first\.wireframe/u);
  assert.match(rendererSource, /this\.ground\.receiveShadow = true/u);
  assert.match(rendererSource, /this\.degradationLevel >= 1 && p\.lod === 'far'/u);

  const adaptiveRatio = new Function(
    'PROFILE_MAX_RENDER_PIXELS',
    'PROFILE_MAX_DEVICE_PIXEL_RATIO',
    'constrainedGraphicsDevice',
    `${extractFunction('adaptivePixelRatio')}; return adaptivePixelRatio;`,
  )(1920 * 1080, 1.5, () => false);
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'devicePixelRatio');
  Object.defineProperty(globalThis, 'devicePixelRatio', { configurable: true, value: 2 });
  try {
    const width = 5120;
    const height = 2880;
    const ratio = adaptiveRatio(width, height);
    assert.ok(width * height * ratio ** 2 <= 1920 * 1080 + 1);
    assert.equal(adaptiveRatio(1280, 720), 1.5);
  } finally {
    if (descriptor) Object.defineProperty(globalThis, 'devicePixelRatio', descriptor);
    else delete globalThis.devicePixelRatio;
  }
});
