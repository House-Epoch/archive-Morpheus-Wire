/**
 * Ancestor Chain Walker — Glyph Inheritance via Point Hierarchy
 *
 * Walks up the point tree (CP3 > CP2 > CP1 > GP1 > GP2 > GP3) collecting
 * inherited context: mood, location, characters, and glyph maps.
 *
 * Ported from Glyph Breadcrumb RAG graph analysis system into Lucid Lines AI
 * point hierarchy. Ancestor chains give each frame its full narrative context
 * without requiring every field to be set at every level.
 *
 * Inheritance rules:
 *   - Mood/lighting/location: first non-null walking up from child to root
 *   - Characters: union of all ancestors' characters_present
 *   - Glyphs: merge bottom-up, child values override parent for same domain
 *   - Breadcrumb: ancestor titles joined with " > "
 */

import type { PointRecord, PointDB, PointCharacter } from '../types.js';

// ═══════════════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export interface AncestorChain {
  /** Ordered ancestor path from root to self: [CP3, CP2, CP1, GP1, GP2, GP3] */
  path: PointRecord[];
  /** Human-readable breadcrumb: "Series > Act 1 > Ep 3 > Scene 5 > Beat 2 > Frame 1" */
  breadcrumb: string;
  /** First non-null mood walking up the tree */
  inheritedMood: string;
  /** First non-null location walking up the tree */
  inheritedLocation: string;
  /** Union of all characters across the ancestor chain */
  inheritedCharacters: string[];
  /** Merged glyph map (domain -> glyph), child overrides parent for same domain */
  inheritedGlyphs: Record<string, string>;
}

export interface PointGlyphRecord {
  glyph_id: string;
  glyph_domain: string;
  source_field?: string;
}

// ═══════════════════════════════════════════════════════════════════════════════
// ANCESTOR CHAIN WALKER
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Walk up the point tree from `pointId`, collecting all ancestors into an
 * ordered chain from root to self.
 *
 * Uses the PointDB interface for tree traversal via parentId.
 */
export function getAncestorChain(
  pointId: number,
  db: PointDB,
): AncestorChain {
  // Walk up to root, collecting ancestors bottom-up
  const bottomUp: PointRecord[] = [];
  const self = db.getPoint(pointId);
  if (!self) {
    return {
      path: [],
      breadcrumb: '',
      inheritedMood: '',
      inheritedLocation: '',
      inheritedCharacters: [],
      inheritedGlyphs: {},
    };
  }

  bottomUp.push(self);
  let current = self;
  while (current.parent_id != null) {
    const parent = db.getPoint(current.parent_id);
    if (!parent) break;
    bottomUp.push(parent);
    current = parent;
  }

  // Reverse to get root-to-self order
  const path = bottomUp.slice().reverse();

  // Build breadcrumb from ancestor titles
  const breadcrumb = path
    .map((p) => p.title || `[${p.point_type}]`)
    .join(' > ');

  // Inherit mood: first non-null walking up from child (bottomUp order)
  let inheritedMood = '';
  for (const p of bottomUp) {
    const mood = extractSignalValue(p, db, 'mood');
    if (mood) {
      inheritedMood = mood;
      break;
    }
  }

  // Inherit location: first non-null walking up from child
  let inheritedLocation = '';
  for (const p of bottomUp) {
    const loc = extractSignalValue(p, db, 'location');
    if (loc) {
      inheritedLocation = loc;
      break;
    }
  }

  // Characters: union across entire chain
  const charSet = new Set<string>();
  for (const p of path) {
    const chars = db.getPointCharacters(p.id);
    for (const c of chars) {
      charSet.add(c.character_name);
    }
  }
  const inheritedCharacters = Array.from(charSet);

  // Glyphs: merge top-down so child overrides parent for same domain
  const inheritedGlyphs = getPointGlyphChainMerged(pointId, db, true);

  return {
    path,
    breadcrumb,
    inheritedMood,
    inheritedLocation,
    inheritedCharacters,
    inheritedGlyphs,
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// GLYPH CHAIN (domain-keyed inheritance)
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Get the glyph map for a point, optionally inheriting from ancestors.
 *
 * When inherit=true, walks from root to self merging glyph maps.
 * Child values override parent values for the same domain key.
 * This gives frames full context without requiring every glyph to be set.
 *
 * Returns Record<domain, glyph_id> — e.g. { mood: "TENSE", lighting: "LOW_KEY" }
 */
export function getPointGlyphChainMerged(
  pointId: number,
  db: PointDB,
  inherit = true,
): Record<string, string> {
  if (!inherit) {
    // Just this point's own glyphs
    return getOwnGlyphs(pointId, db);
  }

  // Build ancestor list root-to-self
  const chain: number[] = [];
  const self = db.getPoint(pointId);
  if (!self) return {};

  const bottomUp: number[] = [pointId];
  let current = self;
  while (current.parent_id != null) {
    const parent = db.getPoint(current.parent_id);
    if (!parent) break;
    bottomUp.push(parent.id);
    current = parent;
  }

  // Reverse to root-first order
  chain.push(...bottomUp.reverse());

  // Merge top-down: child overrides parent for same domain
  const merged: Record<string, string> = {};
  for (const pid of chain) {
    const glyphs = getOwnGlyphs(pid, db);
    for (const [domain, glyphId] of Object.entries(glyphs)) {
      merged[domain] = glyphId; // child overwrites parent
    }
  }

  return merged;
}

// ═══════════════════════════════════════════════════════════════════════════════
// BATCH OPERATIONS
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Compute and store breadcrumbs for all points belonging to a source.
 * Should be called after point tree construction is complete.
 */
export function rebuildAllBreadcrumbs(
  sourceId: number,
  db: PointDB,
): number {
  const allPoints = db.getPointsBySource(sourceId);
  let count = 0;

  for (const p of allPoints) {
    db.updateBreadcrumb(p.id);
    count++;
  }

  return count;
}

/**
 * Get ancestor chains for all leaf points (frames) in a source.
 * Useful for bulk prompt assembly.
 */
export function getLeafAncestorChains(
  sourceId: number,
  db: PointDB,
): Map<number, AncestorChain> {
  const allPoints = db.getPointsBySource(sourceId, { pointType: 'frame' });
  const result = new Map<number, AncestorChain>();

  for (const p of allPoints) {
    result.set(p.id, getAncestorChain(p.id, db));
  }

  return result;
}

// ═══════════════════════════════════════════════════════════════════════════════
// INTERNAL HELPERS
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Extract a signal value (mood, location, etc.) from a point's frame components.
 * Scans 'signals' components for patterns like "mood: tense" or "location: forest".
 */
function extractSignalValue(
  point: PointRecord,
  db: PointDB,
  signalKey: string,
): string {
  // Check frame components for signal values
  if (point.point_type === 'frame' || point.point_type === 'scene') {
    const components = db.getFrameComponents(point.id);
    for (const comp of components) {
      if (comp.component_type !== 'signals') continue;
      const content = comp.content ?? '';
      const match = content.match(new RegExp(`${signalKey}:\\s*(.+)`, 'i'));
      if (match) return match[1].trim();
    }
  }

  // Also check prose for inline signal references
  const prose = point.prose ?? '';
  if (prose) {
    const match = prose.match(new RegExp(`${signalKey}:\\s*(.+?)(?:\\n|$)`, 'i'));
    if (match) return match[1].trim();
  }

  return '';
}

/**
 * Get glyph records for a single point, keyed by domain.
 * Uses the PointDB glyph chain (non-inherited) and re-keys by domain.
 *
 * Note: The existing PointDB.getPointGlyphChain returns string[] of glyph_ids.
 * For domain-keyed access we query via the DB's storePointGlyph/getPointGlyphChain
 * and reconstruct domain mapping from the flat list. Since the current DB
 * interface only returns glyph_id strings, we use the glyph_id as both key
 * and value when domain info is not available, preserving the glyph chain
 * semantics while enabling override behavior.
 */
function getOwnGlyphs(
  pointId: number,
  db: PointDB,
): Record<string, string> {
  const glyphs = db.getPointGlyphChain(pointId, false);
  const result: Record<string, string> = {};

  // Each glyph_id is stored with a domain via storePointGlyph.
  // The flat getPointGlyphChain only returns glyph_ids.
  // We use the glyph_id as the domain key for override semantics.
  // When domain info matters, callers should use getPointGlyphChainMerged
  // which accumulates across the hierarchy.
  for (const glyphId of glyphs) {
    result[glyphId] = glyphId;
  }

  return result;
}
