/**
 * Input Judge — CLR-002a/004A
 * Two-phase LLM context resolution:
 *
 * Phase 1 (Haiku): Given the table index + user query, select which entities
 *   are relevant and what context strategy to use.
 *
 * Phase 2 (Sonnet): Given the selected entity data + point chain context,
 *   produce the actual response.
 */
import type Database from 'better-sqlite3';
import { chatJSON, chat } from '../api/claude-cli.js';
import { getModelForTask, getModelIdForTask } from '../api/model-router.js';
import { buildTableIndex } from './table-index.js';
import type { TableIndex, TableIndexEntry } from './table-index.js';
import {
  getAllCharacters, getAllLocations, getAllFactions, getAllProps,
  getAllNarratives, getWorldParams, getEntityProfiles,
} from './db.js';
import { getAncestorChain, getChildPoints, getPoint } from '../points/point-crud.js';
import type { PointRow } from '../points/point-crud.js';

// Row shapes for getAll* casts
interface CharRow { id: string; name: string; role: string | null; visual?: string | null; significance?: string | null }
interface LocRow { id: string; name: string; type: string | null; visual: string | null; significance: string | null }
interface FacRow { id: string; name: string; type: string | null; goal_public: string | null; leader: string | null }
interface PropR { id: string; name: string; type: string | null; significance: string | null }
interface NarRow { id: string; name: string; type: string | null; status: string | null; description: string | null }
interface ProfileRow { field_name: string; field_value: string | null }
type WorldRow = Record<string, unknown>;

// ─── Types ────────────────────────────────────────────────────────

export type ContextStrategy = 'entity_scaffold' | 'point_chain' | 'world_context' | 'hybrid';

export interface FieldRequestForm {
  /** Entity IDs selected by Phase 1 */
  selectedEntityIds: string[];
  /** Strategy the judge decided on */
  strategy: ContextStrategy;
  /** Optional point ID for point-chain scoping */
  scopePointId: string | null;
  /** Brief explanation of why these entities were selected */
  reasoning: string;
}

export interface JudgeResult {
  /** Phase 1 field request form */
  fieldRequest: FieldRequestForm;
  /** Phase 2 response text */
  response: string;
  /** Combined context that was sent to Phase 2 */
  contextUsed: string;
  /** Model used for each phase */
  models: { phase1: string; phase2: string };
}

export interface JudgeOptions {
  /** Current point ID (for scope context) */
  pointId?: string;
  /** Max tokens for Phase 2 response */
  maxResponseTokens?: number;
  /** Skip Phase 1 and use these entity IDs directly */
  forceEntityIds?: string[];
  /** Skip Phase 1 and use this strategy directly */
  forceStrategy?: ContextStrategy;
}

// ─── Cache ────────────────────────────────────────────────────────

interface CacheEntry {
  result: JudgeResult;
  timestamp: number;
}

const cache = new Map<string, CacheEntry>();
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes

function cacheKey(query: string, pointId?: string): string {
  return `${query}::${pointId ?? 'root'}`;
}

function getCached(key: string): JudgeResult | null {
  const entry = cache.get(key);
  if (!entry) return null;
  if (Date.now() - entry.timestamp > CACHE_TTL_MS) {
    cache.delete(key);
    return null;
  }
  return entry.result;
}

export function clearContextCache(): void {
  cache.clear();
}

// ─── Phase 1: Index Selection (Haiku) ─────────────────────────────

async function runPhase1(
  tableIndex: TableIndex,
  query: string,
  pointId?: string,
): Promise<FieldRequestForm> {
  const systemPrompt = `You are a context selection engine for a story writing application.
Given a table index of all entities in a story project and a user query,
select the entities most relevant to answering the query.

RULES:
- Select at most 8 entities. Fewer is better if the query is narrow.
- Choose a strategy:
  - "entity_scaffold": query is about characters, locations, or world building
  - "point_chain": query is about plot sequence, what happens next, or story structure
  - "world_context": query is about world rules, tone, themes, or setting
  - "hybrid": query spans both entities and plot structure
- If a scopePointId is relevant (the user is currently editing a specific beat/scene), include it.
- Respond with valid JSON only.`;

  const userPrompt = `TABLE INDEX:
${tableIndex.textBlock}

USER QUERY: ${query}
${pointId ? `CURRENT SCOPE POINT: ${pointId}` : ''}

Select relevant entities. Return JSON:
{
  "selectedEntityIds": ["id1", "id2"],
  "strategy": "entity_scaffold|point_chain|world_context|hybrid",
  "scopePointId": null or "pointId",
  "reasoning": "brief explanation"
}`;

  const { data } = await chatJSON<FieldRequestForm>(systemPrompt, userPrompt, {
    model: getModelForTask('INDEX_SELECT'),
    maxTokens: 512,
  });

  return data;
}

// ─── Phase 2: Context Assembly + Response (Sonnet) ────────────────

async function assembleContext(
  db: Database.Database,
  fieldRequest: FieldRequestForm,
): Promise<string> {
  const blocks: string[] = [];
  const selectedIds = new Set(fieldRequest.selectedEntityIds);

  // World context (always include if world_context or hybrid)
  if (fieldRequest.strategy === 'world_context' || fieldRequest.strategy === 'hybrid') {
    const wp = getWorldParams(db) as WorldRow | null;
    if (wp) {
      const worldLines = Object.entries(wp)
        .filter(([k, v]) => v && k !== 'id')
        .map(([k, v]) => `  ${k}: ${String(v)}`)
        .join('\n');
      blocks.push(`[WORLD PARAMETERS]\n${worldLines}`);
    }
  }

  // Entity data for selected IDs
  const characters = getAllCharacters(db) as CharRow[];
  const locations = getAllLocations(db) as LocRow[];
  const factions = getAllFactions(db) as FacRow[];
  const props = getAllProps(db) as PropR[];
  const narratives = getAllNarratives(db) as NarRow[];

  for (const c of characters) {
    if (!selectedIds.has(c.id)) continue;
    const profiles = getEntityProfiles(db, c.name) as ProfileRow[];
    const profileText = profiles
      .map((p) => `  ${p.field_name}: ${p.field_value ?? '(unknown)'}`)
      .join('\n');
    blocks.push(`[CHARACTER: ${c.name}]\n  Role: ${c.role ?? 'unknown'}\n${profileText}`);
  }

  for (const l of locations) {
    if (!selectedIds.has(l.id)) continue;
    blocks.push(`[LOCATION: ${l.name}]\n  Type: ${l.type ?? 'unknown'}\n  Visual: ${l.visual ?? ''}\n  Significance: ${l.significance ?? ''}`);
  }

  for (const f of factions) {
    if (!selectedIds.has(f.id)) continue;
    blocks.push(`[FACTION: ${f.name}]\n  Type: ${f.type ?? 'unknown'}\n  Goal: ${f.goal_public ?? ''}\n  Leader: ${f.leader ?? ''}`);
  }

  for (const p of props) {
    if (!selectedIds.has(p.id)) continue;
    blocks.push(`[PROP: ${p.name}]\n  Type: ${p.type ?? 'unknown'}\n  Significance: ${p.significance ?? ''}`);
  }

  for (const n of narratives) {
    if (!selectedIds.has(n.id)) continue;
    blocks.push(`[NARRATIVE: ${n.name}]\n  Type: ${n.type ?? 'unknown'}\n  Status: ${n.status ?? ''}\n  Description: ${n.description ?? ''}`);
  }

  // Point chain context
  if (fieldRequest.scopePointId) {
    try {
      const ancestors = getAncestorChain(db, fieldRequest.scopePointId);
      if (ancestors.length > 0) {
        const chain = ancestors
          .map((a: PointRow) => `  ${a.tier}: ${a.title}`)
          .join('\n');
        blocks.push(`[POINT CHAIN — current scope]\n${chain}`);
      }

      const currentPoint = getPoint(db, fieldRequest.scopePointId);
      if (currentPoint) {
        const fields = [
          currentPoint.content_dialogue && `  Dialogue: ${currentPoint.content_dialogue}`,
          currentPoint.content_visual && `  Visual: ${currentPoint.content_visual}`,
          currentPoint.content_action && `  Action: ${currentPoint.content_action}`,
          currentPoint.content_state && `  State: ${currentPoint.content_state}`,
        ].filter(Boolean).join('\n');
        if (fields) {
          blocks.push(`[CURRENT POINT: ${currentPoint.title} (${currentPoint.tier})]\n${fields}`);
        }

        // Sibling points for context
        const siblings = getChildPoints(db, currentPoint.project_id, currentPoint.parent_id);
        const siblingLines = siblings
          .filter((s: PointRow) => s.id !== fieldRequest.scopePointId)
          .slice(0, 5)
          .map((s: PointRow) => `  ${s.title} (${s.tier})${s.signaled ? ' ★' : ''}`)
          .join('\n');
        if (siblingLines) {
          blocks.push(`[SIBLING POINTS]\n${siblingLines}`);
        }
      }
    } catch {
      // Point may not exist
    }
  }

  return blocks.join('\n\n');
}

async function runPhase2(
  context: string,
  query: string,
  maxTokens: number,
): Promise<string> {
  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a story writing assistant for a creative writing application called LucidLines.
You have access to the project's world bible, entity data, and story structure.
Answer the user's query using ONLY the context provided. Be specific and reference entity names.
If the context doesn't contain enough information, say so honestly.`,
      },
      {
        role: 'user',
        content: `PROJECT CONTEXT:\n${context}\n\n---\n\nQUESTION: ${query}`,
      },
    ],
    {
      model: getModelForTask('ANSWER'),
      maxTokens,
    },
  );

  return response.content;
}

// ─── Main Entry Point ─────────────────────────────────────────────

export async function resolveContext(
  db: Database.Database,
  query: string,
  options: JudgeOptions = {},
): Promise<JudgeResult> {
  // Check cache
  const key = cacheKey(query, options.pointId);
  const cached = getCached(key);
  if (cached) return cached;

  // Phase 1: Select entities
  let fieldRequest: FieldRequestForm;

  if (options.forceEntityIds && options.forceStrategy) {
    fieldRequest = {
      selectedEntityIds: options.forceEntityIds,
      strategy: options.forceStrategy,
      scopePointId: options.pointId ?? null,
      reasoning: 'Forced by caller',
    };
  } else {
    const tableIndex = buildTableIndex(db);
    fieldRequest = await runPhase1(tableIndex, query, options.pointId);
  }

  // Phase 2: Assemble context and generate response
  const contextUsed = await assembleContext(db, fieldRequest);
  const response = await runPhase2(
    contextUsed,
    query,
    options.maxResponseTokens ?? 1024,
  );

  const result: JudgeResult = {
    fieldRequest,
    response,
    contextUsed,
    models: {
      phase1: getModelIdForTask('INDEX_SELECT'),
      phase2: getModelIdForTask('ANSWER'),
    },
  };

  // Cache
  cache.set(key, { result, timestamp: Date.now() });

  return result;
}
