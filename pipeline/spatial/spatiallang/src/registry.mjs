import { readFile } from 'node:fs/promises';
import {
  LEGACY_OBJECT_CODE_ALIASES,
  LEGACY_POSE_CODE_ALIASES,
  LEGACY_RELATION_CODE_ALIASES,
  LEGACY_RULE_CODE_ALIASES,
} from './registry/legacy-aliases.mjs';

const REGISTRY_URL = new URL('../spec/spatiallang-core.registry.json', import.meta.url);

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
    for (const [legacy, canonical] of Object.entries(LEGACY_OBJECT_CODE_ALIASES)) {
      const entry = byCode.get(canonical);
      if (!entry) throw new Error('Legacy object alias points to missing code: ' + legacy + ' -> ' + canonical);
      byCode.set(legacy, entry);
    }
    const index = (items, aliases = {}) => {
      const result = new Map(items.map((item) => [item.code ?? item.prefix, Object.freeze(item)]));
      for (const [legacy, canonical] of Object.entries(aliases)) {
        const item = result.get(canonical);
        if (!item) throw new Error('Legacy alias points to missing code: ' + legacy + ' -> ' + canonical);
        result.set(legacy, item);
      }
      return result;
    };
    return Object.freeze({
      ...manifest,
      entries: Object.freeze(manifest.entries),
      byCode,
      byGlyph: byCode,
      byId,
      statementsByPrefix: index(manifest.statements),
      materialsByCode: index(manifest.materials),
      relationsByCode: index(manifest.relations, LEGACY_RELATION_CODE_ALIASES),
      posesByCode: index(manifest.poses, LEGACY_POSE_CODE_ALIASES),
      camerasByCode: index(manifest.cameras),
      rulesByCode: index(manifest.rules, LEGACY_RULE_CODE_ALIASES),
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
