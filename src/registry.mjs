import { readFile } from 'node:fs/promises';

const REGISTRY_URL = new URL('../spec/mapcog-core.registry.json', import.meta.url);

let registryPromise;

export async function loadRegistry() {
  registryPromise ??= readFile(REGISTRY_URL, 'utf8').then((text) => {
    const manifest = JSON.parse(text);
    const byCode = new Map();
    const byId = new Map();
    for (const entry of manifest.entries) {
      if (byCode.has(entry.code)) {
        throw new Error('Duplicate registry code: ' + entry.code);
      }
      if (byId.has(entry.id)) {
        throw new Error('Duplicate registry semantic ID: ' + entry.id);
      }
      byCode.set(entry.code, Object.freeze(entry));
      byId.set(entry.id, Object.freeze(entry));
    }
    const index = (items) => new Map(items.map((item) => [item.code ?? item.prefix, Object.freeze(item)]));
    return Object.freeze({
      ...manifest,
      entries: Object.freeze(manifest.entries),
      byCode,
      byGlyph: byCode,
      byId,
      statementsByPrefix: index(manifest.statements),
      materialsByCode: index(manifest.materials),
      relationsByCode: index(manifest.relations),
      posesByCode: index(manifest.poses),
      camerasByCode: index(manifest.cameras),
      rulesByCode: index(manifest.rules),
    });
  });
  return registryPromise;
}

export function registryPromptCatalog(registry) {
  const objects = registry.entries
    .map((entry) => entry.code + '=' + entry.id + (entry.affordances.length ? '[' + entry.affordances.join(',') + ']' : ''))
    .join(';');
  const materials = registry.materials.map((item) => item.code + '=' + item.id).join(';');
  const relations = registry.relations.map((item) => item.code + '=' + item.id).join(';');
  const poses = registry.poses.map((item) => item.code + '=' + item.id).join(';');
  const cameras = registry.cameras.map((item) => item.code + '=' + item.id).join(';');
  const rules = registry.rules.map((item) => item.code + '=' + item.id).join(';');
  return ['objects:' + objects, 'materials:' + materials, 'relations:' + relations, 'poses:' + poses, 'cameras:' + cameras, 'rules:' + rules].join('\n');
}
