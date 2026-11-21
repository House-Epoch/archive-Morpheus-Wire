/**
 * Morpheus LLM Writer Service
 *
 * 4 generation strategies that build context via ancestor chains and world
 * context, then call Grok to produce structured outline or prose output.
 *
 * Hierarchy:
 *   Coarse: CP3 (series/feature) → CP2 (season/act) → CP1 (episode/sequence)
 *   Grain:  GP1 (scene) → GP2 (beat) → GP3 (frame)
 */

import { eq, and, asc, ne } from 'drizzle-orm';
import { db } from '../db/index.js';
import { points, worldContext } from '../db/schema.js';
import { chatJSON } from '../api/grok.js';

// ─── Public result types ──────────────────────────────────────────────────────

export interface OutlineItem {
  summary: string;
  order: number;
}

export interface GP2EditResult {
  prose: string;
  summary: string;
}

export interface MorpheusContext {
  point: AncestorRow | null;
  ancestors: AncestorRow[];
  worldXml: string;
}

// ─── Internal row type ────────────────────────────────────────────────────────

interface AncestorRow {
  id: string;
  title: string | null;
  summary: string | null;
  prose: string | null;
  pointClass: 'coarse' | 'grain';
  coarseLevel: number | null;
  grainLevel: number | null;
  parentId: string | null;
  sourceId: string;
  ordinal: number | null;
}

// ─── Internal helpers ─────────────────────────────────────────────────────────

async function getPoint(pointId: string): Promise<AncestorRow | null> {
  const [pt] = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
      prose: points.prose,
      pointClass: points.pointClass,
      coarseLevel: points.coarseLevel,
      grainLevel: points.grainLevel,
      parentId: points.parentId,
      sourceId: points.sourceId,
      ordinal: points.ordinal,
    })
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);
  return pt ?? null;
}

/** Walk parentId links upward. Returns root-first: [CP3, CP2, ..., self] */
async function buildAncestorChain(pointId: string): Promise<AncestorRow[]> {
  const chain: AncestorRow[] = [];
  let currentId: string | null = pointId;

  while (currentId) {
    const pt = await getPoint(currentId);
    if (!pt) break;
    chain.unshift(pt);
    currentId = pt.parentId;
  }

  return chain;
}

async function getWorldContextXml(sourceId: string): Promise<string> {
  const [ctx] = await db
    .select()
    .from(worldContext)
    .where(eq(worldContext.sourceId, sourceId))
    .limit(1);

  if (!ctx) return '<world_context/>';

  const lines: string[] = ['<world_context>'];
  const fields: [string, string | null | undefined][] = [
    ['era', ctx.era],
    ['culture', ctx.culture],
    ['clothing_norms', ctx.clothingNorms],
    ['architecture_style', ctx.architectureStyle],
    ['color_palette', ctx.colorPalette],
    ['lighting_style', ctx.lightingStyle],
    ['mood', ctx.mood],
    ['technology_level', ctx.technologyLevel],
    ['technology_items', ctx.technologyItems],
    ['infrastructure', ctx.infrastructure],
    ['biome', ctx.biome],
    ['climate', ctx.climate],
    ['flora_desc', ctx.floraDesc],
  ];

  for (const [key, val] of fields) {
    if (val) lines.push(`  <${key}>${val}</${key}>`);
  }

  lines.push('</world_context>');
  return lines.join('\n');
}

function formatChainForPrompt(chain: AncestorRow[]): string {
  return chain
    .map((pt) => {
      const level =
        pt.pointClass === 'coarse'
          ? `CP${pt.coarseLevel}`
          : `GP${pt.grainLevel}`;
      const title = pt.title ?? `[${level}]`;
      const summary = pt.summary ? `: ${pt.summary}` : '';
      return `${level} — ${title}${summary}`;
    })
    .join('\n');
}

// ─── Strategy A: generateCP2Outline ──────────────────────────────────────────

/**
 * Given a sourceId, reads its CP3 root summary + world context and produces
 * CP2 structural outlines in a single Grok call.
 */
export async function generateCP2Outline(sourceId: string): Promise<OutlineItem[]> {
  const cp3Points = await db
    .select({ id: points.id, title: points.title, summary: points.summary })
    .from(points)
    .where(
      and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 3),
      ),
    )
    .orderBy(asc(points.ordinal));

  const worldXml = await getWorldContextXml(sourceId);

  const cp3Summary = cp3Points
    .map((p) => `${p.title ?? '[Series]'}: ${p.summary ?? '(no summary)'}`)
    .join('\n');

  const systemPrompt = [
    'You are a narrative structure assistant.',
    'Given a CP3-level story overview and world context, generate CP2-level structural outlines',
    '(seasons, acts, or chapters). Each outline is a concise 1-2 sentence summary capturing',
    'the arc\'s narrative purpose and major throughline.',
    'Return JSON: { "outlines": [ { "summary": string, "order": number } ] }',
  ].join(' ');

  const userPrompt = [
    worldXml,
    '',
    'CP3 Context:',
    cp3Summary,
    '',
    'Generate CP2 structural outlines. Order starting at 0.',
  ].join('\n');

  const { data } = await chatJSON<{ outlines: OutlineItem[] }>(
    systemPrompt,
    userPrompt,
    { temperature: 0.4, maxTokens: 2048 },
  );

  return data.outlines ?? [];
}

// ─── Strategy B: generateCP1Sequential ───────────────────────────────────────

/**
 * For a given CP2 point, sequentially generates CP1 outlines.
 * Each call includes world context + CP3 breadcrumb + CP2 summary +
 * rolling context from previously generated CP1s.
 */
export async function generateCP1Sequential(cp2PointId: string): Promise<OutlineItem[]> {
  const cp2 = await getPoint(cp2PointId);
  if (!cp2) throw new Error(`CP2 point not found: ${cp2PointId}`);

  const ancestors = await buildAncestorChain(cp2PointId);
  const worldXml = await getWorldContextXml(cp2.sourceId);

  // Ancestors above cp2 give the CP3 breadcrumb
  const parentChain = ancestors.filter((p) => p.id !== cp2PointId);
  const chainText = formatChainForPrompt(parentChain);

  // Determine how many CP1s to generate (match existing count or default 3)
  const existingCP1 = await db
    .select({ id: points.id })
    .from(points)
    .where(
      and(
        eq(points.parentId, cp2PointId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 1),
      ),
    );

  const targetCount = existingCP1.length > 0 ? existingCP1.length : 3;
  const cp2Label = cp2.title ?? '[CP2]';
  const cp2Summary = cp2.summary ?? '(no summary)';

  const results: OutlineItem[] = [];

  for (let i = 0; i < targetCount; i++) {
    const rollingCtx =
      results.length > 0
        ? `\nCP1 outlines generated so far:\n${results.map((r, idx) => `${idx + 1}. ${r.summary}`).join('\n')}\n`
        : '';

    const systemPrompt = [
      'You are a narrative structure assistant.',
      'Generate the next CP1 structural outline (episode, sequence, or panel)',
      'within its CP2 container. A CP1 captures a self-contained narrative unit.',
      'Return JSON: { "summary": string }',
    ].join(' ');

    const userPrompt = [
      worldXml,
      '',
      'Ancestor Context (root → CP2 parent):',
      chainText,
      '',
      `CP2 Container — ${cp2Label}: ${cp2Summary}`,
      rollingCtx,
      `Generate CP1 #${i + 1} of ${targetCount}.`,
      'Write a concise 1-2 sentence summary for this structural unit.',
    ].join('\n');

    const { data } = await chatJSON<{ summary: string }>(
      systemPrompt,
      userPrompt,
      { temperature: 0.4, maxTokens: 512 },
    );

    results.push({ summary: data.summary ?? '', order: i });
  }

  return results;
}

// ─── Strategy C: generateGP1Parallel ─────────────────────────────────────────

/**
 * Generates GP1 scene/beat headings under a CP1 point in parallel Grok calls.
 * Each call receives the full breadcrumb chain (CP3→CP2→CP1) + positional context.
 */
export async function generateGP1Parallel(cp1PointId: string): Promise<OutlineItem[]> {
  const cp1 = await getPoint(cp1PointId);
  if (!cp1) throw new Error(`CP1 point not found: ${cp1PointId}`);

  const ancestors = await buildAncestorChain(cp1PointId);
  const worldXml = await getWorldContextXml(cp1.sourceId);
  const chainText = formatChainForPrompt(ancestors);

  // Determine scene count: match existing or default to 5
  const existingGP1 = await db
    .select({ id: points.id })
    .from(points)
    .where(
      and(
        eq(points.parentId, cp1PointId),
        eq(points.pointClass, 'grain'),
        eq(points.grainLevel, 1),
      ),
    );

  const sceneCount = existingGP1.length > 0 ? existingGP1.length : 5;

  const systemPrompt = [
    'You are a narrative structure assistant.',
    'Generate a GP1-level scene heading: a brief title with a one-sentence description',
    'of the scene\'s dramatic purpose and key action.',
    'Return JSON: { "summary": string }',
  ].join(' ');

  const tasks = Array.from({ length: sceneCount }, (_, i) => {
    const userPrompt = [
      worldXml,
      '',
      'Breadcrumb Context (CP3 → CP1):',
      chainText,
      '',
      `Generate scene heading for scene ${i + 1} of ${sceneCount}.`,
      'Format: "[Scene Title]: [one-sentence dramatic purpose]"',
    ].join('\n');

    return chatJSON<{ summary: string }>(systemPrompt, userPrompt, {
      temperature: 0.5,
      maxTokens: 256,
    }).then(({ data }) => ({ summary: data.summary ?? '', order: i }));
  });

  return Promise.all(tasks);
}

// ─── Strategy D: generateGP2Edit ─────────────────────────────────────────────

/**
 * Reads the current GP2 beat prose + breadcrumb chain (CP3→CP2→CP1→GP1) +
 * sibling beats context, then applies the user instruction via Grok.
 * Returns { prose, summary } for the edited beat.
 */
export async function generateGP2Edit(
  gp2PointId: string,
  instruction: string,
): Promise<GP2EditResult> {
  const gp2 = await getPoint(gp2PointId);
  if (!gp2) throw new Error(`GP2 point not found: ${gp2PointId}`);

  const ancestors = await buildAncestorChain(gp2PointId);
  const worldXml = await getWorldContextXml(gp2.sourceId);

  // Chain excludes self so we have CP3→CP2→CP1→GP1
  const parentChain = ancestors.filter((p) => p.id !== gp2PointId);
  const chainText = formatChainForPrompt(parentChain);

  // Sibling beats under the same GP1 parent
  const siblings = gp2.parentId
    ? await db
        .select({
          id: points.id,
          title: points.title,
          summary: points.summary,
          ordinal: points.ordinal,
        })
        .from(points)
        .where(
          and(
            eq(points.parentId, gp2.parentId),
            eq(points.pointClass, 'grain'),
            eq(points.grainLevel, 2),
            ne(points.id, gp2PointId),
          ),
        )
        .orderBy(asc(points.ordinal))
    : [];

  const siblingCtx =
    siblings.length > 0
      ? `\nSibling beats in this scene:\n${siblings
          .map((s, i) => `${i + 1}. ${s.title ?? s.summary ?? '[beat]'}`)
          .join('\n')}`
      : '';

  const currentContent = gp2.prose ?? gp2.summary ?? '(empty)';

  const systemPrompt = [
    'You are a narrative writing assistant.',
    'Edit or write beat-level prose for a GP2 story beat.',
    'Maintain consistency with the breadcrumb context and sibling beats.',
    'The prose should be vivid scene description, action, and/or dialogue at beat granularity.',
    'Return JSON: { "prose": string, "summary": string }',
    'where summary is a concise one-sentence description of what happens in the beat.',
  ].join(' ');

  const userPrompt = [
    worldXml,
    '',
    'Breadcrumb Context (CP3 → GP1):',
    chainText,
    siblingCtx,
    '',
    'Current beat content:',
    currentContent,
    '',
    `Instruction: ${instruction}`,
  ].join('\n');

  const { data } = await chatJSON<GP2EditResult>(systemPrompt, userPrompt, {
    temperature: 0.6,
    maxTokens: 2048,
  });

  return { prose: data.prose ?? '', summary: data.summary ?? '' };
}

// ─── Debug: buildMorpheusContext ──────────────────────────────────────────────

/** Preview the full context chain Morpheus would use for a given point. */
export async function buildMorpheusContext(pointId: string): Promise<MorpheusContext> {
  const pt = await getPoint(pointId);
  if (!pt) return { point: null, ancestors: [], worldXml: '<world_context/>' };

  const ancestors = await buildAncestorChain(pointId);
  const worldXml = await getWorldContextXml(pt.sourceId);

  return { point: pt, ancestors, worldXml };
}
