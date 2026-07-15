/**
 * Portable SpatialLang bundle writer (Gate F).
 * JSON archive with canonical source, Scene IR, manifests, optional storyboard, hashes.
 */
import { createHash } from 'node:crypto';
import { buildStoryboard } from '../render/softpng.mjs';

function sha256Text(text) {
  return createHash('sha256').update(String(text), 'utf8').digest('hex');
}

function sha256Json(value) {
  return sha256Text(JSON.stringify(value));
}

/**
 * @param {object} compiled result of compileSpatialLang
 * @param {{includeStoryboard?:boolean,storyboardWidth?:number,storyboardHeight?:number,maxShots?:number,includePngBase64?:boolean}} options
 */
export function buildPortableBundle(compiled, options = {}) {
  const includeStoryboard = options.includeStoryboard !== false;
  const includePng = options.includePngBase64 !== false;

  const canonicalSource = compiled.canonicalSource ?? '';
  const scene = compiled.scene;
  const resolutionManifest = compiled.resolutionManifest ?? null;
  const resourcePlan = compiled.resourcePlan
    ? {
        profileId: compiled.resourcePlan.profileId,
        ok: compiled.resourcePlan.ok,
        estimates: compiled.resourcePlan.estimates,
        violations: compiled.resourcePlan.violations,
      }
    : null;
  const diagnostics = compiled.diagnostics ?? [];
  const validation = compiled.validation ?? {};

  let storyboard = null;
  if (includeStoryboard && scene) {
    storyboard = buildStoryboard(scene, {
      width: options.storyboardWidth ?? 320,
      height: options.storyboardHeight ?? 180,
      maxShots: options.maxShots ?? 8,
    });
    if (!includePng && storyboard.frames) {
      storyboard = {
        ...storyboard,
        frames: storyboard.frames.map(({ pngBase64, ...rest }) => rest),
      };
    }
  }

  const files = {
    'source.mcg': canonicalSource,
    'scene.json': scene,
    'resolution-manifest.json': resolutionManifest,
    'resource-plan.json': resourcePlan,
    'diagnostics.json': diagnostics,
    'validation.json': validation,
  };
  if (storyboard) files['storyboard.json'] = storyboard;

  const fileHashes = {};
  for (const [name, content] of Object.entries(files)) {
    fileHashes[name] =
      typeof content === 'string' ? sha256Text(content) : sha256Json(content);
  }
  if (storyboard?.hashes) {
    fileHashes['storyboard.frames'] = storyboard.hashes;
  }

  const manifest = {
    format: 'spatiallang-bundle',
    formatVersion: '0.1.1',
    wireRevision: '0.1.1',
    createdAt: new Date().toISOString(),
    worldHash: compiled.worldHash ?? scene?.stats?.worldHash ?? null,
    seed: scene?.seed ?? null,
    timeOfDay: scene?.timeOfDay ?? null,
    profile: validation.profile ?? null,
    registry: validation.registry ?? null,
    files: Object.keys(files).sort(),
    hashes: fileHashes,
    stats: {
      entities: scene?.stats?.entities ?? 0,
      labels: scene?.stats?.labels ?? 0,
      cameras: scene?.cameras?.length ?? 0,
      storyboardFrames: storyboard?.frameCount ?? 0,
      sourceBytes: Buffer.byteLength(canonicalSource, 'utf8'),
    },
  };

  const bundleHash = sha256Json({
    worldHash: manifest.worldHash,
    hashes: fileHashes,
    files: manifest.files,
  });

  return {
    format: 'spatiallang-bundle',
    formatVersion: '0.1.1',
    bundleHash,
    manifest,
    files,
  };
}

/**
 * Serialize bundle to a single JSON Buffer (portable archive unit).
 */
export function serializeBundle(bundle) {
  return Buffer.from(JSON.stringify(bundle), 'utf8');
}
