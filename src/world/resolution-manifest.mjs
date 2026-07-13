/**
 * Resolution manifest builder (ND-002).
 * Exposes generated stable IDs without expanding canonical source into P lines.
 */

import { createHash } from 'node:crypto';

export function buildResolutionManifest({
  seed,
  registry,
  profile = { id: 'mapcog.web.lowram', version: '0.1.1' },
  worldHash,
  canonicalSource,
  rules = [],
  entities = [],
  aliases = {},
  tombstones = [],
}) {
  const canonicalSourceHash = createHash('sha256').update(String(canonicalSource ?? ''), 'utf8').digest('hex');
  return {
    format: 'mapcog-resolution-manifest',
    formatVersion: '0.1.1',
    wireRevision: '0.1.1',
    seed,
    registry: { id: registry.id, version: registry.version },
    profile,
    worldHash,
    canonicalSourceHash,
    rules,
    entities,
    aliases,
    tombstones: [...tombstones].sort(),
  };
}
