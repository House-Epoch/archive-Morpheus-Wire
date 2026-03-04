/**
 * Verb Extractor — Entity Action Triple Extraction
 * =================================================
 * For each entity, extracts {subject, verb, object} action triples
 * from the source text using the local Qwen 0.5B model.
 *
 * These triples build an "action profile" for each entity:
 *   Bruce: trains, fights, confronts, returns, discovers
 *   Alfred: serves, warns, supports, prepares, advises
 *
 * Input: Entity names + source text evidence blocks
 * Output: Action triples stored in entity_actions DB table
 *
 * Cost: $0.00 (local model)
 */

import type Database from 'better-sqlite3';
import { localChatJSON, isModelReady } from '../inference/local-llm.js';
import { warmUp } from '../inference/model-manager.js';
import { insertEntityAction } from '../context/db.js';
import { grabEntityContext } from '../extraction/context-grabber.js';

// ─── Types ─────────────────────────────────────────────────

export interface ActionTriple {
  subject: string;
  verb: string;
  object: string | null;
}

export interface VerbExtractResult {
  entitiesProcessed: number;
  actionsExtracted: number;
  totalDurationMs: number;
  errors: Array<{ entity: string; error: string }>;
}

export interface VerbExtractOptions {
  /** Model cache directory */
  cacheDir?: string;
  /** Max actions per entity (default 8) */
  maxActionsPerEntity?: number;
  /** Skip entities that already have actions in DB */
  skipExisting?: boolean;
}

// ─── Main Extractor ───────────────────────────────────────

/**
 * Extract action triples for a list of entities.
 *
 * @param db - SQLite database with entity_actions table
 * @param scriptText - Source text to extract from
 * @param entities - Entity names + aliases to process
 * @param options - Extraction options
 */
export async function extractEntityVerbs(
  db: Database.Database,
  scriptText: string,
  entities: Array<{ name: string; aliases?: string[] }>,
  options: VerbExtractOptions = {}
): Promise<VerbExtractResult> {
  const {
    cacheDir,
    maxActionsPerEntity = 8,
    skipExisting = true,
  } = options;

  console.log(`\n${'─'.repeat(50)}`);
  console.log('VERB EXTRACTOR — Entity Action Triples');
  console.log(`${'─'.repeat(50)}\n`);

  // Warm up model if needed
  if (!isModelReady()) {
    console.log('  Loading Qwen 0.5B model...');
    await warmUp({ cacheDir });
  }

  // Check existing actions
  const existingEntities = new Set<string>();
  if (skipExisting) {
    try {
      const rows = db.prepare('SELECT DISTINCT entity_name FROM entity_actions').all() as Array<{
        entity_name: string;
      }>;
      for (const r of rows) {
        existingEntities.add(r.entity_name.toLowerCase());
      }
    } catch { /* table might not exist */ }
  }

  const result: VerbExtractResult = {
    entitiesProcessed: 0,
    actionsExtracted: 0,
    totalDurationMs: 0,
    errors: [],
  };

  console.log(`  Entities to process: ${entities.length}`);

  for (let i = 0; i < entities.length; i++) {
    const entity = entities[i];

    // Skip if already extracted
    if (skipExisting && existingEntities.has(entity.name.toLowerCase())) {
      continue;
    }

    try {
      // Grab evidence block
      let evidenceBlock = '';
      try {
        const ctx = grabEntityContext(scriptText, entity.name, entity.aliases ?? []);
        evidenceBlock = ctx.evidenceBlock;
      } catch {
        evidenceBlock = '';
      }

      if (!evidenceBlock || evidenceBlock.length < 50) {
        continue; // Not enough evidence
      }

      // Truncate evidence for prompt
      const evidence = evidenceBlock.length > 1000
        ? evidenceBlock.slice(0, 1000)
        : evidenceBlock;

      // Extract action triples via LLM
      const systemPrompt = `Extract action verbs for ${entity.name} from the evidence. Return JSON array of objects with "verb" and "object" fields. Max ${maxActionsPerEntity} actions. Only include actions where ${entity.name} is the SUBJECT (the one doing the action). Example: [{"verb":"fights","object":"criminals"},{"verb":"trains","object":null}]`;

      const userPrompt = `EVIDENCE:\n${evidence}\n\nExtract ${entity.name}'s key actions:`;

      const start = Date.now();
      const response = await localChatJSON<ActionTriple[]>(
        systemPrompt,
        userPrompt,
        { maxNewTokens: 128, temperature: 0.2 }
      );
      const durationMs = Date.now() - start;

      result.totalDurationMs += durationMs;

      // Store actions
      const actions = Array.isArray(response.data) ? response.data : [];
      let stored = 0;
      for (const action of actions.slice(0, maxActionsPerEntity)) {
        if (action.verb && typeof action.verb === 'string') {
          insertEntityAction(
            db,
            entity.name,
            action.verb.toLowerCase(),
            action.object ?? null,
            undefined, // no specific context
            undefined  // no specific offset
          );
          stored++;
        }
      }

      result.entitiesProcessed++;
      result.actionsExtracted += stored;

      // Progress
      const actionList = actions.slice(0, 4).map(a => a.verb).join(', ');
      console.log(`  [${i + 1}/${entities.length}] ${entity.name}: ${stored} actions (${actionList})`);

    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      result.errors.push({ entity: entity.name, error: errMsg });
      console.log(`  [${i + 1}/${entities.length}] ${entity.name}: ✗ ${errMsg.slice(0, 60)}`);
    }
  }

  // Summary
  console.log(`\n  Entities: ${result.entitiesProcessed}, Actions: ${result.actionsExtracted}`);
  console.log(`  Duration: ${(result.totalDurationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    console.log(`  Errors: ${result.errors.length}`);
  }
  console.log(`${'─'.repeat(50)}\n`);

  return result;
}
