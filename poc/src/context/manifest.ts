import type { WorldBible, ManifestEntry, TokenTier } from '../types/index.js';
import { estimateTokens } from '../ingestion/parser.js';

/**
 * Build a manifest of all entities with pre-computed token estimates at 3 tiers.
 *
 * Full: complete profile JSON
 * Summary: key fields only (name, role, type, one-line description)
 * Minimal: name + type + one-liner
 */
export function buildManifest(bible: WorldBible): ManifestEntry[] {
  const entries: ManifestEntry[] = [];

  // World Params (single entry)
  if (bible.worldParams) {
    const full = JSON.stringify(bible.worldParams);
    const summary = JSON.stringify({
      genre: bible.worldParams.toneAndGenre.genre,
      tone: bible.worldParams.toneAndGenre.tone,
      conflict: bible.worldParams.conflictLandscape.centralConflict,
      species: bible.worldParams.physiology?.species.map((s) => s.name) ?? ['Human'],
    });
    const minimal = `World: ${bible.worldParams.toneAndGenre.genre.join('/')} | ${bible.worldParams.toneAndGenre.tone}`;
    entries.push({
      entityId: 'world_params',
      entityType: 'world-params',
      name: 'World Parameters',
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  // Characters
  for (const c of bible.characters) {
    const full = JSON.stringify(c);
    const summary = JSON.stringify({
      name: c.identity.name,
      role: c.identity.role,
      species: c.identity.species,
      personality: c.psychology.personality,
      motivations: c.psychology.motivations,
    });
    const minimal = `${c.identity.name} (${c.identity.role}, ${c.identity.species ?? 'Human'})`;
    entries.push({
      entityId: c.id,
      entityType: 'character',
      name: c.identity.name,
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  // Locations
  for (const l of bible.locations) {
    const full = JSON.stringify(l);
    const summary = JSON.stringify({
      name: l.identity.name,
      type: l.identity.type,
      significance: l.significance,
    });
    const minimal = `${l.identity.name} (${l.identity.type})`;
    entries.push({
      entityId: l.id,
      entityType: 'location',
      name: l.identity.name,
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  // Factions
  for (const f of bible.factions) {
    const full = JSON.stringify(f);
    const summary = JSON.stringify({
      name: f.identity.name,
      type: f.identity.type,
      goal: f.goals.public,
    });
    const minimal = `${f.identity.name} (${f.identity.type})`;
    entries.push({
      entityId: f.id,
      entityType: 'faction',
      name: f.identity.name,
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  // Props
  for (const p of bible.props) {
    const full = JSON.stringify(p);
    const summary = JSON.stringify({
      name: p.identity.name,
      type: p.identity.type,
      significance: p.significance,
    });
    const minimal = `${p.identity.name} (${p.identity.type})`;
    entries.push({
      entityId: p.id,
      entityType: 'prop',
      name: p.identity.name,
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  // Narratives
  for (const n of bible.narratives) {
    const full = JSON.stringify(n);
    const summary = JSON.stringify({
      name: n.name,
      type: n.type,
      description: n.description,
      plotPointCount: n.plotPoints.length,
    });
    const minimal = `${n.name} (${n.type})`;
    entries.push({
      entityId: n.id,
      entityType: 'narrative',
      name: n.name,
      tokenEstimates: {
        full: estimateTokens(full),
        summary: estimateTokens(summary),
        minimal: estimateTokens(minimal),
      },
    });
  }

  return entries;
}

/** Print manifest summary. */
export function manifestSummary(entries: ManifestEntry[]): string {
  const byType = new Map<string, ManifestEntry[]>();
  for (const e of entries) {
    const arr = byType.get(e.entityType) ?? [];
    arr.push(e);
    byType.set(e.entityType, arr);
  }

  const lines: string[] = [`Manifest: ${entries.length} entities`];
  for (const [type, items] of byType) {
    const fullTotal = items.reduce((s, e) => s + e.tokenEstimates.full, 0);
    const summaryTotal = items.reduce((s, e) => s + e.tokenEstimates.summary, 0);
    const minimalTotal = items.reduce((s, e) => s + e.tokenEstimates.minimal, 0);
    lines.push(`  ${type}: ${items.length} entities | Full: ~${fullTotal} | Summary: ~${summaryTotal} | Minimal: ~${minimalTotal} tokens`);
  }

  const grandFull = entries.reduce((s, e) => s + e.tokenEstimates.full, 0);
  const grandSummary = entries.reduce((s, e) => s + e.tokenEstimates.summary, 0);
  const grandMinimal = entries.reduce((s, e) => s + e.tokenEstimates.minimal, 0);
  lines.push(`  TOTAL: Full: ~${grandFull} | Summary: ~${grandSummary} | Minimal: ~${grandMinimal} tokens`);

  return lines.join('\n');
}
