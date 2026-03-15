/**
 * Glyphic Breadcrumb RAG — Symbolic Prompt Builder
 *
 * The text prompt is PURE SYMBOLS — no natural language.
 * The PNG image carries the breadcrumb text nodes that define each symbol.
 * The model reads the image as a legend to decode the symbolic prompt.
 *
 * Image = dictionary of glyph definitions
 * Prompt = symbolic expression using those glyphs
 */

import { GlyphGraph } from './schema.js';
import type { GlyphEdge } from '../types.js';

// ── Symbolic operators ─────────────────────────────────────────────────

export const OP_FLOW = '\u2192';       // → direction / produces / leads to
export const OP_CONTAINS = '\u2283';   // ⊃ contains / holds
export const OP_MEMBER = '\u2208';     // ∈ belongs to / member of
export const OP_LINK = '\u2194';       // ↔ bidirectional relation
export const OP_QUERY = '?';          // inquire / expand on
export const OP_FOCUS = '\u25C9';      // ◉ focus / zoom into
export const OP_SCOPE = '::';         // scope resolution
export const OP_AND = '\u2227';        // ∧ and / conjunction
export const OP_PRODUCE = '\u21D2';    // ⇒ yields / generates
export const OP_ALL = '\u2200';        // ∀ for all / every
export const OP_EXISTS = '\u2203';     // ∃ there exists
export const OP_SET_OPEN = '{';
export const OP_SET_CLOSE = '}';
export const OP_GROUP_OPEN = '(';
export const OP_GROUP_CLOSE = ')';

// ── Helper ─────────────────────────────────────────────────────────────

function findEdge(graph: GlyphGraph, src: string, tgt: string): GlyphEdge | null {
  for (const e of graph.edges) {
    if (
      (e.sourceGlyph === src && e.targetGlyph === tgt) ||
      (e.sourceGlyph === tgt && e.targetGlyph === src)
    ) {
      return e;
    }
  }
  return null;
}

// ── Prompt builders ────────────────────────────────────────────────────

/**
 * Build a pure symbolic prompt. No natural language.
 *
 * The image PNG provides the breadcrumb definitions.
 * This prompt is just glyph IDs + operators.
 */
export function buildSymbolicPrompt(
  graph: GlyphGraph,
  focusGlyphs: string[],
  intent: string = 'describe',
): string {
  const lines: string[] = [];

  const intentMap: Record<string, string> = {
    describe: '\u25C9',     // ◉ focus/describe
    expand: '\u25C9?',      // ◉? focus + query
    relate: '\u2194',       // ↔ show relationships
    generate: '\u21D2',     // ⇒ produce output
    trace: '\u2192\u2026\u2192', // →…→ follow path
  };
  const intentSym = intentMap[intent] ?? '\u25C9';

  // Scope line: what graph, what intent
  lines.push(`${intentSym} ${graph.name}::`);

  // Focus expression
  const focusExpr = focusGlyphs.join(' \u2227 ');
  lines.push(`\u25C9 ${OP_SET_OPEN}${focusExpr}${OP_SET_CLOSE}`);

  // Relationship expressions for focused nodes
  for (const gid of focusGlyphs) {
    const node = graph.queryNode(gid);
    if (!node) continue;

    const neighbors = graph.getNeighbors(gid);
    for (const n of neighbors) {
      const edge = findEdge(graph, gid, n.glyphId);
      if (edge) {
        if (edge.sourceGlyph === gid) {
          lines.push(`  ${gid} \u2192 ${n.glyphId}`);
        } else {
          lines.push(`  ${n.glyphId} \u2192 ${gid}`);
        }
      }
    }
  }

  return lines.join('\n');
}

/**
 * Symbolic query for a single glyph point.
 * Pure symbols — image provides the definitions.
 */
export function buildNodeQuery(graph: GlyphGraph, glyphId: string): string {
  const node = graph.queryNode(glyphId);
  if (!node) return `\u2204 ${glyphId}`;

  const neighbors = graph.getNeighbors(glyphId);
  const lines: string[] = [`\u25C9? ${glyphId}`];

  if (neighbors.length > 0) {
    const refs = neighbors.map((n: { glyphId: string }) => n.glyphId).join(' \u2227 ');
    lines.push(`  ${glyphId} \u2194 ${OP_SET_OPEN}${refs}${OP_SET_CLOSE}`);
  }

  // Trace all outgoing paths
  for (const edge of graph.edges) {
    if (edge.sourceGlyph === glyphId) {
      lines.push(`  ${glyphId} \u2192(${edge.relation}) ${edge.targetGlyph}`);
    }
  }

  return lines.join('\n');
}

/**
 * Symbolic trace through a sequence of glyph points.
 * e.g. path=["⬡A1", "⬡B1", "⬡C1"] -> "⬡A1 → ⬡B1 → ⬡C1"
 */
export function buildTracePrompt(graph: GlyphGraph, path: string[]): string {
  if (path.length === 0) return '\u2205';
  const chain = path.join(' \u2192 ');
  return `\u2192\u2026\u2192 ${chain}`;
}

/**
 * Symbolic scope expansion — show everything under a root node.
 */
export function buildScopePrompt(graph: GlyphGraph, rootGlyph: string): string {
  const node = graph.queryNode(rootGlyph);
  if (!node) return `\u2204 ${rootGlyph}`;

  const lines: string[] = [`\u2200 ${rootGlyph}::`];

  for (const edge of graph.edges) {
    if (edge.sourceGlyph === rootGlyph) {
      lines.push(`  \u2283 ${edge.targetGlyph}`);
    } else if (edge.targetGlyph === rootGlyph) {
      lines.push(`  \u2208 ${edge.sourceGlyph}`);
    }
  }

  return lines.join('\n');
}
