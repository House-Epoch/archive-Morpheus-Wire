/**
 * Registry freeze checks (MCG-GATE-06): uniqueness, shape, edit-distance surface,
 * and category coverage — offline CI gate before wire revision bump.
 */

/** Levenshtein distance for short ASCII mnemonics. */
export function editDistance(a, b) {
  const s = String(a);
  const t = String(b);
  const m = s.length;
  const n = t.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 0; i <= m; i += 1) dp[i][0] = i;
  for (let j = 0; j <= n; j += 1) dp[0][j] = j;
  for (let i = 1; i <= m; i += 1) {
    for (let j = 1; j <= n; j += 1) {
      const cost = s[i - 1] === t[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
    }
  }
  return dp[m][n];
}

/**
 * Freeze review report for object codes (and optional other namespaces).
 */
export function reviewRegistryFreeze(registry) {
  const entries = registry.entries || [];
  const codes = entries.map((e) => e.code);
  const ids = entries.map((e) => e.id);
  const issues = [];

  // Uniqueness
  const codeSet = new Set(codes);
  if (codeSet.size !== codes.length) {
    issues.push({ severity: 'error', code: 'DUPLICATE_CODE', message: 'Object codes are not unique' });
  }
  const idSet = new Set(ids);
  if (idSet.size !== ids.length) {
    issues.push({ severity: 'error', code: 'DUPLICATE_ID', message: 'Object semantic IDs are not unique' });
  }

  // Shape: lowercase ascii mnemonics 1–4 (registry uses up to 3 mostly; allow 4)
  const badShape = entries.filter((e) => !/^[a-z][a-z0-9]{0,3}$/.test(e.code));
  for (const e of badShape) {
    issues.push({ severity: 'error', code: 'BAD_SHAPE', message: 'Invalid code shape: ' + e.code });
  }

  // Case-collision: upper vs lower of same letters
  const lowerMap = new Map();
  for (const c of codes) {
    const low = c.toLowerCase();
    if (lowerMap.has(low) && lowerMap.get(low) !== c) {
      issues.push({
        severity: 'error',
        code: 'CASE_COLLISION',
        message: 'Case collision ' + lowerMap.get(low) + ' vs ' + c,
      });
    }
    lowerMap.set(low, c);
  }

  // Pairwise edit distance among object codes
  const nearPairs = []; // distance 1
  const zeroPairs = [];
  for (let i = 0; i < codes.length; i += 1) {
    for (let j = i + 1; j < codes.length; j += 1) {
      const d = editDistance(codes[i], codes[j]);
      if (d === 0) zeroPairs.push([codes[i], codes[j]]);
      else if (d === 1) nearPairs.push([codes[i], codes[j]]);
    }
  }
  for (const [a, b] of zeroPairs) {
    issues.push({ severity: 'error', code: 'ZERO_DISTANCE', message: a + ' ~ ' + b });
  }

  // Cross-namespace: materials should not steal object codes without being intentional
  const materialCodes = new Set((registry.materials || []).map((m) => m.code));
  const objectCodes = new Set(codes);
  const materialObjectOverlap = [...materialCodes].filter((c) => objectCodes.has(c));
  // Overlap is allowed in SpatialLang (wd = wood material and window object historically?) — flag as warn if both
  const warnings = [];
  if (materialObjectOverlap.length) {
    warnings.push({
      severity: 'warn',
      code: 'MATERIAL_OBJECT_OVERLAP',
      message: 'Codes used as both material and object: ' + materialObjectOverlap.sort().join(','),
    });
  }

  // Category / tier inventory
  const byTier = {};
  const byCategory = {};
  const byKind = {};
  for (const e of entries) {
    byTier[e.tier || 'unknown'] = (byTier[e.tier || 'unknown'] || 0) + 1;
    byCategory[e.category || 'unknown'] = (byCategory[e.category || 'unknown'] || 0) + 1;
    byKind[e.kind || 'unknown'] = (byKind[e.kind || 'unknown'] || 0) + 1;
  }

  // ND-008 expected tier counts when present
  const expectedTiers = { primitive: 7, A: 37, B: 73 };
  for (const [tier, n] of Object.entries(expectedTiers)) {
    if ((byTier[tier] || 0) !== n) {
      issues.push({
        severity: 'error',
        code: 'TIER_COUNT',
        message: 'Tier ' + tier + ' expected ' + n + ' got ' + (byTier[tier] || 0),
      });
    }
  }

  const errorCount = issues.filter((i) => i.severity === 'error').length;
  return {
    format: 'spatiallang-registry-freeze',
    formatVersion: '0.1.1',
    registryId: registry.id + '@' + registry.version,
    objectCount: codes.length,
    uniqueCodes: codeSet.size,
    uniqueIds: idSet.size,
    nearEditDistance1: nearPairs.sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1])),
    nearEditDistance1Count: nearPairs.length,
    tiers: byTier,
    categories: byCategory,
    kinds: byKind,
    materialObjectOverlap: materialObjectOverlap.sort(),
    issues,
    warnings,
    ok: errorCount === 0,
    frozen: errorCount === 0,
    note: 'Distance-1 pairs are expected for dense mnemonics; freeze requires zero collisions and ND-008 tier counts.',
  };
}

export function assertRegistryFrozen(report) {
  if (!report?.ok) {
    const msgs = (report?.issues || []).map((i) => i.code + ':' + i.message).join('; ');
    throw new Error('Registry freeze failed: ' + msgs);
  }
  return true;
}
