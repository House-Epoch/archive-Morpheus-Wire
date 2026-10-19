/**
 * prompt-test-harness.ts — Dual prompt test harness (◈OUI-20)
 *
 * Generates two beat shots per beat using nano-banana-2, comparing
 * glyph-context vs natural-language prompt modes side-by-side.
 *
 * CONSTRAINT: Does NOT touch /src/context_engine/.
 */

import fs from 'fs';
import path from 'path';
import { eq } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points,
  frameComponents,
  pointEntityPresence,
  entities,
  sources,
  projects,
  beatShots,
} from '../db/schema.js';
import { buildBeatShotPrompt } from './prompt-builder.js';
import { analyzeGeneratedImage, type ImageQAResult } from './image-qa.js';
import { runPrediction } from './replicate-client.js';

// ─── Constants ────────────────────────────────────────────────────────────────

const NANO_BANANA_2_MODEL = 'nanobananai/nano-banana-2';
const GLYPH_LEGEND_PATH =
  '/home/nikoles16/Documents/Lucid Lines AI/reference/core_legend/master_glyph.png';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface PromptTestParams {
  pointId: string;     // GP2/Beat point to test
  sourceId: string;    // project source ID
  projectType: string; // e.g. 'series', 'feature', 'comic_book'
}

export interface PromptTestResult {
  pointId: string;
  beatTitle: string;
  nl: {
    prompt: string;
    imageUrl: string | null;
    beatShotId: string | null;
    qa: ImageQAResult | null;
  };
  glyphContext: {
    prompt: string;
    imageUrl: string | null;
    beatShotId: string | null;
    qa: ImageQAResult | null;
  };
  winner: 'nl' | 'glyph-context' | 'tie';
  reasoning: string;
  reportPath: string;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

/**
 * Extract the first image URL from a Replicate prediction output.
 */
function extractImageUrl(output: string[] | string | null): string | null {
  if (Array.isArray(output)) return output[0] ?? null;
  if (typeof output === 'string') return output;
  return null;
}

/**
 * Determine the winner from two QA results.
 * - Both pass: higher score wins; within 1 point → 'tie'
 * - Only one passes: that one wins
 * - Neither passes: compare scores; 'tie' if equal
 */
function determineWinner(
  nlScore: number,
  nlPassed: boolean,
  gcScore: number,
  gcPassed: boolean,
): 'nl' | 'glyph-context' | 'tie' {
  if (nlPassed && gcPassed) {
    if (Math.abs(nlScore - gcScore) <= 1) return 'tie';
    return nlScore > gcScore ? 'nl' : 'glyph-context';
  }
  if (nlPassed && !gcPassed) return 'nl';
  if (!nlPassed && gcPassed) return 'glyph-context';
  // Neither passed
  if (nlScore === gcScore) return 'tie';
  return nlScore > gcScore ? 'nl' : 'glyph-context';
}

/**
 * Build a human-readable 2-sentence reasoning string comparing the two modes.
 */
function buildReasoning(
  winner: 'nl' | 'glyph-context' | 'tie',
  nlScore: number,
  gcScore: number,
  nlPassed: boolean,
  gcPassed: boolean,
  nlFlags: string[],
  gcFlags: string[],
): string {
  const nlDesc = `Natural Language scored ${nlScore}/10 (${nlPassed ? 'passed' : 'failed'}${nlFlags.length > 0 ? ', flags: ' + nlFlags.join(', ') : ''})`;
  const gcDesc = `Glyph-Context scored ${gcScore}/10 (${gcPassed ? 'passed' : 'failed'}${gcFlags.length > 0 ? ', flags: ' + gcFlags.join(', ') : ''})`;

  if (winner === 'tie') {
    return `${nlDesc} and ${gcDesc} — scores are within acceptable margin, result is a tie. Both prompt modes produced comparable visual output for this beat.`;
  }
  const winnerLabel = winner === 'nl' ? 'Natural Language' : 'Glyph-Context';
  const loserLabel = winner === 'nl' ? 'Glyph-Context' : 'Natural Language';
  return `${winnerLabel} wins this beat: ${winner === 'nl' ? nlDesc : gcDesc}. ${loserLabel} underperformed: ${winner === 'nl' ? gcDesc : nlDesc}.`;
}

/**
 * Write the markdown comparison report to the project's docs directory.
 * Returns the absolute path of the written file.
 */
function writeReport(params: {
  beatTitle: string;
  pointId: string;
  nl: PromptTestResult['nl'];
  glyphContext: PromptTestResult['glyphContext'];
  winner: PromptTestResult['winner'];
  reasoning: string;
  projectName: string;
  timestamp: string;
}): string {
  const { beatTitle, pointId, nl, glyphContext, winner, reasoning, projectName, timestamp } = params;

  const docsDir = path.join(
    '/home/nikoles16/Documents/Lucid Lines AI/projects',
    projectName,
    'docs',
  );
  fs.mkdirSync(docsDir, { recursive: true });

  const safeTimestamp = timestamp.replace(/[:.]/g, '-');
  const reportPath = path.join(docsDir, `prompt-test-${safeTimestamp}.md`);

  const nlQa = nl.qa;
  const gcQa = glyphContext.qa;

  const winnerLabel =
    winner === 'nl' ? 'Natural Language' : winner === 'glyph-context' ? 'Glyph-Context' : 'Tie';

  const report = `# Prompt Test Report — ${beatTitle}
Generated: ${timestamp}
Model: nano-banana-2 (${NANO_BANANA_2_MODEL})
Point: ${pointId}

## Natural Language Prompt
**Prompt:** ${nl.prompt}
**Image:** ${nl.imageUrl ?? 'generation failed'}
**QA Score:** ${nlQa ? `${nlQa.score}/10` : 'N/A'} | **Flags:** ${nlQa && nlQa.flags.length > 0 ? nlQa.flags.join(', ') : 'none'} | **Passed:** ${nlQa ? (nlQa.passed ? 'Yes' : 'No') : 'N/A'}
**Notes:** ${nlQa?.notes ?? 'QA not available'}

## Glyph-Context Prompt
**Prompt:** ${glyphContext.prompt}
**Glyph Legend:** reference/core_legend/master_glyph.png
**Image:** ${glyphContext.imageUrl ?? 'generation failed'}
**QA Score:** ${gcQa ? `${gcQa.score}/10` : 'N/A'} | **Flags:** ${gcQa && gcQa.flags.length > 0 ? gcQa.flags.join(', ') : 'none'} | **Passed:** ${gcQa ? (gcQa.passed ? 'Yes' : 'No') : 'N/A'}
**Notes:** ${gcQa?.notes ?? 'QA not available'}

## Result
**Winner:** ${winnerLabel}
**Reasoning:** ${reasoning}
`;

  fs.writeFileSync(reportPath, report, 'utf8');
  return reportPath;
}

// ─── Core ─────────────────────────────────────────────────────────────────────

/**
 * Run a dual prompt test for a single GP2/Beat point.
 *
 * Generates two images in parallel (NL vs glyph-context), runs QA on both,
 * determines a winner, and writes a comparison report to the project docs dir.
 */
export async function runPromptTest(params: PromptTestParams): Promise<PromptTestResult> {
  const { pointId, sourceId, projectType } = params;

  // ── Step 1: Fetch point (title + summary as beatText) ──────────────────────
  const [point] = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
      prose: points.prose,
    })
    .from(points)
    .where(eq(points.id, pointId))
    .limit(1);

  if (!point) {
    throw new Error(`Point not found: ${pointId}`);
  }

  const beatTitle = point.title ?? pointId;

  // ── Step 2: Fetch frame components prose (action lines preferred) ──────────
  const frameComps = await db
    .select({ content: frameComponents.content, componentType: frameComponents.componentType })
    .from(frameComponents)
    .where(eq(frameComponents.framePointId, pointId));

  // Prefer action/signals content; fall back to summary or prose
  const actionContent = frameComps
    .filter(fc => fc.componentType === 'action' || fc.componentType === 'signals')
    .map(fc => fc.content ?? '')
    .filter(Boolean)
    .join(' ');

  const beatText =
    actionContent ||
    point.prose ||
    point.summary ||
    beatTitle;

  // ── Step 3: Fetch entities at this point ───────────────────────────────────
  const presenceRows = await db
    .select({
      entityName: entities.name,
      entityType: entities.entityType,
    })
    .from(pointEntityPresence)
    .innerJoin(entities, eq(pointEntityPresence.entityId, entities.id))
    .where(eq(pointEntityPresence.pointId, pointId));

  const entityList = presenceRows.map(r => ({ name: r.entityName, entityType: r.entityType }));

  // ── Step 4: Partition entities — find the first location for locationName ──
  const locationEntity = entityList.find(e => e.entityType === 'location');
  const locationName = locationEntity?.name;

  // ── Step 5: Build both prompts ─────────────────────────────────────────────
  const nlPrompt = buildBeatShotPrompt({
    beatText,
    pointId,
    projectType,
    entities: entityList,
    locationName,
    mode: 'natural-language',
  });

  const glyphPrompt = buildBeatShotPrompt({
    beatText,
    pointId,
    projectType,
    entities: entityList,
    locationName,
    mode: 'glyph-context',
    glyphLegendPath: GLYPH_LEGEND_PATH,
  });

  // ── Step 6: Run BOTH predictions in parallel ───────────────────────────────
  const [nlPrediction, gcPrediction] = await Promise.all([
    runPrediction(NANO_BANANA_2_MODEL, { prompt: nlPrompt }),
    runPrediction(NANO_BANANA_2_MODEL, { prompt: glyphPrompt }),
  ]);

  const nlImageUrl = extractImageUrl(nlPrediction.output);
  const gcImageUrl = extractImageUrl(gcPrediction.output);

  // ── Step 7: Insert beat shot records ──────────────────────────────────────
  const nlStatus = nlPrediction.status === 'succeeded' && nlImageUrl ? 'complete' : 'error';
  const gcStatus = gcPrediction.status === 'succeeded' && gcImageUrl ? 'complete' : 'error';

  const [nlRecord] = await db
    .insert(beatShots)
    .values({
      pointId,
      sourceId,
      prompt: nlPrompt,
      modelId: NANO_BANANA_2_MODEL,
      status: nlStatus,
      imageUrl: nlImageUrl ?? undefined,
      replicateId: nlPrediction.id,
      testMode: 'nl_test',
    })
    .returning();

  const [gcRecord] = await db
    .insert(beatShots)
    .values({
      pointId,
      sourceId,
      prompt: glyphPrompt,
      modelId: NANO_BANANA_2_MODEL,
      status: gcStatus,
      imageUrl: gcImageUrl ?? undefined,
      replicateId: gcPrediction.id,
      testMode: 'glyph_test',
    })
    .returning();

  // ── Step 8: Run QA on both in parallel (non-blocking safe — image-qa never throws) ──
  const [nlQa, gcQa] = await Promise.all([
    nlImageUrl
      ? analyzeGeneratedImage({
          imageUrl: nlImageUrl,
          prompt: nlPrompt,
          beatShotId: nlRecord.id,
          model: NANO_BANANA_2_MODEL,
        })
      : Promise.resolve(null),
    gcImageUrl
      ? analyzeGeneratedImage({
          imageUrl: gcImageUrl,
          prompt: glyphPrompt,
          beatShotId: gcRecord.id,
          model: NANO_BANANA_2_MODEL,
        })
      : Promise.resolve(null),
  ]);

  // Persist QA results back to their beat shot records
  if (nlQa) {
    await db.update(beatShots).set({ qaResult: nlQa }).where(eq(beatShots.id, nlRecord.id));
  }
  if (gcQa) {
    await db.update(beatShots).set({ qaResult: gcQa }).where(eq(beatShots.id, gcRecord.id));
  }

  // ── Step 9: Determine winner ───────────────────────────────────────────────
  const nlScore = nlQa?.score ?? 0;
  const gcScore = gcQa?.score ?? 0;
  const nlPassed = nlQa?.passed ?? false;
  const gcPassed = gcQa?.passed ?? false;
  const nlFlags = nlQa?.flags ?? [];
  const gcFlags = gcQa?.flags ?? [];

  const winner = determineWinner(nlScore, nlPassed, gcScore, gcPassed);
  const reasoning = buildReasoning(winner, nlScore, gcScore, nlPassed, gcPassed, nlFlags, gcFlags);

  // ── Step 10: Fetch project name via sources → projects ─────────────────────
  const [sourceRow] = await db
    .select({ projectId: sources.projectId })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  let projectName = 'unknown';
  if (sourceRow) {
    const [projectRow] = await db
      .select({ name: projects.name })
      .from(projects)
      .where(eq(projects.id, sourceRow.projectId))
      .limit(1);
    if (projectRow) projectName = projectRow.name;
  }

  // ── Step 11: Write comparison report ──────────────────────────────────────
  const timestamp = new Date().toISOString();

  const nlResult: PromptTestResult['nl'] = {
    prompt: nlPrompt,
    imageUrl: nlImageUrl,
    beatShotId: nlRecord.id,
    qa: nlQa,
  };
  const gcResult: PromptTestResult['glyphContext'] = {
    prompt: glyphPrompt,
    imageUrl: gcImageUrl,
    beatShotId: gcRecord.id,
    qa: gcQa,
  };

  const reportPath = writeReport({
    beatTitle,
    pointId,
    nl: nlResult,
    glyphContext: gcResult,
    winner,
    reasoning,
    projectName,
    timestamp,
  });

  return {
    pointId,
    beatTitle,
    nl: nlResult,
    glyphContext: gcResult,
    winner,
    reasoning,
    reportPath,
  };
}
