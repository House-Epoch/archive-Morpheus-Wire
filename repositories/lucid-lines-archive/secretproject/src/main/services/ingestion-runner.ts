/**
 * Ingestion Runner — orchestrates the full pipeline with progress events.
 * CLR-006/007: Upload → Parse → Discover → Resolve → Graph → World Synthesis → Profile → Narrative
 */
import type { BrowserWindow } from 'electron';
import type Database from 'better-sqlite3';
import path from 'node:path';
import fs from 'node:fs';
import {
  parseScript,
  runDiscoverPipeline,
  runResolve,
  runGraphEngine,
  runWorldSynthesis,
  runProfile,
  runNarrativeEngine,
  insertCharacter,
  insertLocation,
  insertFaction,
  insertProp,
  insertNarrative,
  insertEntityRegistration,
} from '@lucidlines/engine';
import { getActiveDb, getActiveProjectId, getActiveProjectDir } from './db-manager';

export interface PipelineProgress {
  stage: string;
  stageIndex: number;
  totalStages: number;
  message: string;
  percent: number;
}

export interface PipelineResult {
  success: boolean;
  stages: string[];
  errors: string[];
  stats: {
    entities: number;
    graphNodes: number;
    worldFields: number;
    narrativePoints: number;
  };
}

const STAGES = [
  'parse',
  'discover',
  'resolve',
  'insert-entities',
  'graph',
  'world-synthesis',
  'profile',
  'narrative',
] as const;

function sendProgress(win: BrowserWindow | null, progress: PipelineProgress): void {
  if (win && !win.isDestroyed()) {
    win.webContents.send('engine:progress', progress);
  }
}

function makeProgress(stageIndex: number, message: string): PipelineProgress {
  return {
    stage: STAGES[stageIndex],
    stageIndex,
    totalStages: STAGES.length,
    message,
    percent: Math.round(((stageIndex + 1) / STAGES.length) * 100),
  };
}

export async function runFullPipeline(
  scriptPath: string,
  win: BrowserWindow | null,
): Promise<PipelineResult> {
  const db = getActiveDb();
  const projectId = getActiveProjectId();
  const projectDir = getActiveProjectDir();
  if (!projectId || !projectDir) throw new Error('No active project');

  const errors: string[] = [];
  const completedStages: string[] = [];
  let entityCount = 0;
  let graphNodes = 0;
  let worldFields = 0;
  let narrativePoints = 0;

  try {
    // ─── Stage 0: Parse ────────────────────────────
    sendProgress(win, makeProgress(0, 'Parsing script...'));
    const parsed = await parseScript(scriptPath);
    const scriptText = parsed.segments.map((s) => s.content).join('\n\n');
    completedStages.push('parse');

    // Copy script to project dir
    const destPath = path.join(projectDir, 'script' + path.extname(scriptPath));
    fs.copyFileSync(scriptPath, destPath);

    // ─── Stage 1: Discover ─────────────────────────
    sendProgress(win, makeProgress(1, 'Discovering entities...'));
    const outputDir = path.join(projectDir, 'discover');
    fs.mkdirSync(outputDir, { recursive: true });
    const discovered = await runDiscoverPipeline(scriptPath, outputDir, {
      concurrency: 5,
      minMentions: 2,
    });
    completedStages.push('discover');

    // ─── Stage 2: Resolve ──────────────────────────
    sendProgress(win, makeProgress(2, 'Resolving entity types...'));
    const resolved = await runResolve(
      discovered.roster,
      discovered.cleanText,
      { concurrency: 3 },
    );
    completedStages.push('resolve');

    // ─── Stage 3: Insert Entities ──────────────────
    sendProgress(win, makeProgress(3, 'Populating world bible...'));
    const confirmed = resolved.audit.confirmed;
    for (const entity of confirmed) {
      try {
        const eType = entity.deducedType;
        insertEntityRegistration(
          db, entity.name, eType, entity.confidence,
          entity.mentionCount, [], 'pipeline',
        );

        switch (eType) {
          case 'character':
            insertCharacter(db, { id: entity.name, name: entity.name, role: null });
            break;
          case 'location':
            insertLocation(db, { id: entity.name, name: entity.name, type: null });
            break;
          case 'faction':
            insertFaction(db, { id: entity.name, name: entity.name, type: null });
            break;
          case 'prop':
            insertProp(db, { id: entity.name, name: entity.name, type: null });
            break;
          default:
            // noise/partial/uncertain — skip or insert as narrative
            if (eType !== 'noise' && eType !== 'partial') {
              insertNarrative(db, { id: entity.name, name: entity.name, type: eType });
            }
            break;
        }
        entityCount++;
      } catch {
        // Duplicate entity, skip
      }
    }
    completedStages.push('insert-entities');

    // ─── Stage 4: Graph ────────────────────────────
    sendProgress(win, makeProgress(4, 'Building story graph...'));
    const graphResult = await runGraphEngine(db, scriptText, 'source');
    graphNodes = graphResult.nodeCount;
    completedStages.push('graph');

    // ─── Stage 5: World Synthesis ──────────────────
    sendProgress(win, makeProgress(5, 'Synthesizing world parameters...'));
    const worldResult = await runWorldSynthesis(db, scriptText);
    worldFields = worldResult.fieldsPopulated;
    completedStages.push('world-synthesis');

    // ─── Stage 6: Profile ──────────────────────────
    sendProgress(win, makeProgress(6, 'Enriching entity profiles...'));
    const polishedEntities = confirmed
      .filter((e) => ['character', 'location', 'faction', 'prop'].includes(e.deducedType))
      .map((e) => ({
        name: e.name,
        confirmedType: e.deducedType as 'character' | 'location' | 'faction' | 'prop',
        confidence: e.confidence,
        mentionCount: e.mentionCount,
        fields: {} as Record<string, string>,
        aliases: [] as string[],
        relationships: [] as Array<{ target: string; type: string }>,
      }));
    await runProfile(db, scriptText, polishedEntities, { concurrency: 10 });
    completedStages.push('profile');

    // ─── Stage 7: Narrative ────────────────────────
    sendProgress(win, makeProgress(7, 'Running narrative analysis...'));
    const narResult = await runNarrativeEngine(db, scriptText);
    narrativePoints = narResult.tensionPoints + narResult.anchors + narResult.sceneBeats;
    completedStages.push('narrative');

    // Notify complete
    if (win && !win.isDestroyed()) {
      win.webContents.send('engine:complete', { success: true });
    }

    return {
      success: true,
      stages: completedStages,
      errors,
      stats: {
        entities: entityCount,
        graphNodes,
        worldFields,
        narrativePoints,
      },
    };
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    errors.push(msg);

    if (win && !win.isDestroyed()) {
      win.webContents.send('engine:error', { error: msg, stage: completedStages.length });
    }

    return {
      success: false,
      stages: completedStages,
      errors,
      stats: { entities: entityCount, graphNodes, worldFields, narrativePoints },
    };
  }
}
