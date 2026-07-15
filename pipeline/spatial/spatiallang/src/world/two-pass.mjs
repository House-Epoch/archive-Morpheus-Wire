/**
 * Two-pass authoring helpers (Gate C / ND-002).
 * Pass 1: world/rules/cast → resolution manifest with generated IDs.
 * Pass 2: acts/cameras/queries reference exact IDs from the manifest.
 */

/**
 * Extract stable generated IDs from a resolution manifest for authoring hints.
 */
export function listGeneratedIds(manifest) {
  if (!manifest?.entities) return [];
  return manifest.entities
    .filter((e) => e.origin === 'generated' && !e.tombstoned)
    .map((e) => e.id)
    .sort((a, b) => a.localeCompare(b));
}

/**
 * Build a pass-2 source document from pass-1 canonical source + additional lines.
 * Ensures a single W header and appends act/camera/query statements.
 */
export function mergePassTwoSource(passOneCanonical, additionalLines = []) {
  const base = String(passOneCanonical || '')
    .replace(/\r\n/g, '\n')
    .trimEnd();
  const extra = (Array.isArray(additionalLines) ? additionalLines : String(additionalLines).split('\n'))
    .map((l) => String(l).trimEnd())
    .filter((l) => l && !/^W\b/.test(l));
  if (!base) return extra.join('\n');
  if (!extra.length) return base;
  return base + '\n' + extra.join('\n');
}

/**
 * Validate that every exact reference in pass-2 lines resolves against a known ID set.
 * Selectors ending with * are allowed (resolved at compile).
 */
export function validatePassTwoReferences(additionalLines, knownIds) {
  const known = new Set(knownIds);
  const missing = [];
  const text = Array.isArray(additionalLines) ? additionalLines.join('\n') : String(additionalLines);
  // Crude token scan for @refs and relation targets — exact dotted IDs
  const refRe = /(?:@|=)([a-z][a-z0-9_.]*|\*)/g;
  // Also camera(target) and function-like forms
  const callRe = /\b(?:wide|close|low|high|orbit|face|on|sit|lay|kne|gra|knl|grb|dist|vis|clr)\(([^)]+)\)/g;
  let m;
  while ((m = refRe.exec(text))) {
    const id = m[1];
    if (!id || id === '*' || id.endsWith('*')) continue;
    if (/^[0-9.-]+$/.test(id)) continue; // numeric coords after @
    if (id.includes(',')) continue;
    if (!known.has(id) && !/^(idle|sit|run|walk|lean|gst|war|cbt)$/.test(id)) {
      // may be pose codes after pose=
      if (!text.slice(Math.max(0, m.index - 5), m.index).includes('pose')) missing.push(id);
    }
  }
  while ((m = callRe.exec(text))) {
    const inner = m[1].split(',')[0].trim();
    if (!inner || inner.endsWith('*')) continue;
    if (/^(int|ext|orb)$/.test(inner)) continue;
    if (!known.has(inner)) missing.push(inner);
  }
  const unique = [...new Set(missing)].sort();
  return { ok: unique.length === 0, missing: unique };
}

/**
 * Full two-pass compile helper.
 * @param {Function} compileSpatialLang
 * @param {object} registry
 * @param {string} passOneSource
 * @param {string[]|string} passTwoLines
 */
export function compileTwoPass(compileSpatialLang, registry, passOneSource, passTwoLines = [], options = {}) {
  const pass1 = compileSpatialLang(passOneSource, registry, options);
  const known = [
    ...listGeneratedIds(pass1.resolutionManifest),
    ...pass1.resolutionManifest.entities.filter((e) => e.origin !== 'generated').map((e) => e.id),
    ...Object.keys(pass1.resolutionManifest.aliases || {}),
  ];
  // Also include alias targets as known names
  for (const [alias, target] of Object.entries(pass1.resolutionManifest.aliases || {})) {
    known.push(alias, target);
  }
  const check = validatePassTwoReferences(passTwoLines, known);
  const merged = mergePassTwoSource(pass1.canonicalSource, passTwoLines);
  const pass2 = compileSpatialLang(merged, registry, options);
  // Semantic footprint of pass-1 entities should remain addressable in pass 2.
  const pass1Ids = new Set(pass1.resolutionManifest.entities.map((e) => e.id));
  const pass2Ids = new Set(pass2.resolutionManifest.entities.map((e) => e.id));
  const retained = [...pass1Ids].every((id) => pass2Ids.has(id));
  return {
    pass1,
    pass2,
    mergedSource: merged,
    referenceCheck: check,
    entitiesRetained: retained,
    // Hashes differ when pass-two adds acts/cameras; stability means pass-1 IDs survive.
    worldHashStable: retained,
  };
}
