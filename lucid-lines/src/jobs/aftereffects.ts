/**
 * Pipeline Aftereffects — passive background tasks that fire after pipeline stages complete.
 *
 * These are fire-and-forget: they don't block pipeline completion and failures
 * are logged but never bubble up. Think of them as DB triggers at the app level.
 *
 * Aftereffects (run sequentially):
 *   1. summarizeUnsummarized() — Grok generates <=30-token summaries for grain points missing them
 *   2. bubbleCoarseSummaries() — aggregates child summaries bottom-up (GP3->GP2->GP1->CP1->CP2->CP3)
 *   3. classifySceneBeats() — LLM classifies 8-12 narrative beats across the story
 *   4. computeCharacterArcs() — LLM computes arc_type, trajectory, turning points per character
 *   5. synthesizeNarrativeProfile() — LLM generates 8-15 story beats as structured swimlane data
 */

import { eq, and, isNull, isNotNull, inArray } from 'drizzle-orm';
import { db } from '../db/index.js';
import {
  points,
  frameComponents,
  pointEntityPresence,
  entities,
  narrativeThreads,
  threadPoints,
} from '../db/schema.js';
import { chatJSON, chat } from '../api/grok.js';
import type { PipelineLogger } from '../lib/pipeline-logger.js';

// ═══════════════════════════════════════════════════════════════════════
// RESULT TYPE
// ═══════════════════════════════════════════════════════════════════════

export interface AftereffectsResult {
  grainSummaries: number;
  coarseSummaries: number;
  sceneBeats: number;
  characterArcs: number;
  narrativeProfile: number;
  errors: string[];
  durationMs: number;
}

// ═══════════════════════════════════════════════════════════════════════
// INTERNAL TYPES
// ═══════════════════════════════════════════════════════════════════════

interface PointSummaryInput {
  id: string;
  title: string | null;
  prose: string | null;
  pointType: string | null;
  grainLevel: number | null;
}

interface SummaryResult {
  id: string;
  summary: string;
}

interface SceneBeat {
  scene_label: string;
  beat_type: string;
  tension_level: number;
  dominant_emotion: string;
  characters_present: string[];
  one_line: string;
}

interface CharacterArc {
  name: string;
  arc_type: string;
  start_state: string;
  midpoint_state: string;
  end_state: string;
  trajectory: number;
  intensity: number;
  agency: number;
  turning_point: string;
}

interface ThematicThread {
  name: string;
  description: string;
  characters: string[];
  progression: string;
}

interface NarrativeBeat {
  field_name: string;
  field_label: string;
  field_value: string;
  beat_type: string;
  story_pct_start: number;
  story_pct_end: number;
  characters_involved: string;
  tension_level: number;
}

// ═══════════════════════════════════════════════════════════════════════
// CONSTANTS
// ═══════════════════════════════════════════════════════════════════════

const BATCH_SIZE = 15;
const TAG = '[aftereffect]';

// ═══════════════════════════════════════════════════════════════════════
// STEP 1: GRAIN POINT SUMMARIZER — batch Grok calls for <=30-token summaries
// ═══════════════════════════════════════════════════════════════════════

const SUMMARIZE_SYSTEM = `You are a concise narrative summarizer. Given a list of scene/beat/frame descriptions from a screenplay or novel, produce a <=30-token summary for each one.

Rules:
- Each summary must be ONE sentence, max 30 tokens
- Capture the core dramatic action or state change
- Use present tense
- No character counts, no metadata — just the narrative beat
- Return valid JSON: { "summaries": [{ "id": "...", "summary": "..." }, ...] }`;

/**
 * Find all grain points for a source that have no summary,
 * batch them to Grok, write summaries back to DB.
 */
async function summarizeUnsummarized(
  sourceId: string,
  log: (msg: string) => void,
): Promise<number> {
  const unsummarized = await db
    .select({
      id: points.id,
      title: points.title,
      prose: points.prose,
      pointType: points.pointClass,
      grainLevel: points.grainLevel,
    })
    .from(points)
    .where(and(eq(points.sourceId, sourceId), eq(points.pointClass, 'grain'), isNull(points.summary)));

  if (unsummarized.length === 0) {
    log('No grain points need summaries');
    return 0;
  }

  log(`${unsummarized.length} grain points need summaries`);

  let written = 0;
  for (let i = 0; i < unsummarized.length; i += BATCH_SIZE) {
    const batch = unsummarized.slice(i, i + BATCH_SIZE);
    written += await summarizeBatch(batch, log);
  }

  log(`Grain summaries complete: ${written}/${unsummarized.length} written`);
  return written;
}

async function summarizeBatch(
  batch: PointSummaryInput[],
  log: (msg: string) => void,
): Promise<number> {
  const pointList = batch.map((p, idx) => {
    const text = p.prose ? p.prose.slice(0, 300) : p.title ?? '(untitled)';
    const level = p.grainLevel === 1 ? 'Scene' : p.grainLevel === 2 ? 'Beat' : 'Frame';
    return `${idx + 1}. [${level}] id="${p.id}"\n${text}`;
  }).join('\n\n');

  const userPrompt = `Summarize each of these ${batch.length} narrative points in <=30 tokens each:\n\n${pointList}`;

  try {
    const { data } = await chatJSON<{ summaries: SummaryResult[] }>(
      SUMMARIZE_SYSTEM,
      userPrompt,
      { temperature: 0.2, maxTokens: 1024 },
    );

    if (!data.summaries || !Array.isArray(data.summaries)) {
      log('Unexpected response shape, skipping batch');
      return 0;
    }

    let count = 0;
    for (const result of data.summaries) {
      if (!result.id || !result.summary) continue;
      await db
        .update(points)
        .set({ summary: result.summary.slice(0, 500) })
        .where(eq(points.id, result.id));
      count++;
    }
    return count;
  } catch (err) {
    log(`Batch failed (${batch.length} points): ${(err as Error).message}`);
    return 0;
  }
}

// ═══════════════════════════════════════════════════════════════════════
// STEP 2: COARSE POINT SUMMARIZER — bottom-up aggregation
// GP3 frame summaries -> GP2 beat summaries -> GP1 scene summaries
// -> CP1 episode/sequence -> CP2 act -> CP3 series/feature
// ═══════════════════════════════════════════════════════════════════════

const BUBBLE_SYSTEM = `You are a concise narrative summarizer for a screenplay or novel's structural overview.
Given a list of child summaries that belong to a structural unit, write a natural-language brief that compacts the events into a cohesive overview.

Rules:
- Write 2-4 sentences for the brief
- Use present tense, third person
- Capture the dramatic arc: setup, escalation, turning points
- Be specific about characters and events — no generic filler
- Return ONLY the summary text, no formatting or labels`;

/**
 * Generate natural-language summaries for coarse points by aggregating
 * their children's summaries bottom-up. Also re-bubbles grain points
 * whose children (GP3 frames) now have summaries.
 *
 * Processing order: GP2 (from GP3 children) -> GP1 (from GP2) -> CP1 -> CP2 -> CP3
 */
async function bubbleCoarseSummaries(
  sourceId: string,
  log: (msg: string) => void,
): Promise<number> {
  let totalBubbled = 0;

  // Phase A: Bubble GP2 (beat) summaries from GP3 (frame) children
  totalBubbled += await bubbleLevel(sourceId, 'grain', 2, 'beat', log);

  // Phase B: Bubble GP1 (scene) summaries from GP2 (beat) children
  totalBubbled += await bubbleLevel(sourceId, 'grain', 1, 'scene', log);

  // Phase C: Bubble coarse points bottom-up: CP1 -> CP2 -> CP3
  for (const level of [1, 2, 3]) {
    const levelLabel = level === 3 ? 'series/feature' : level === 2 ? 'act/season' : 'episode/sequence';
    totalBubbled += await bubbleCoarseLevel(sourceId, level, levelLabel, log);
  }

  log(`Bubble complete: ${totalBubbled} points summarized`);
  return totalBubbled;
}

/**
 * Bubble summaries for grain points at a specific level by aggregating child summaries.
 */
async function bubbleLevel(
  sourceId: string,
  pointClass: 'grain' | 'coarse',
  grainLevel: number,
  levelName: string,
  log: (msg: string) => void,
): Promise<number> {
  // Find grain points at this level without summaries
  const targetPoints = await db
    .select({
      id: points.id,
      title: points.title,
      pointType: points.pointType,
    })
    .from(points)
    .where(and(
      eq(points.sourceId, sourceId),
      eq(points.pointClass, pointClass),
      eq(points.grainLevel, grainLevel),
      isNull(points.summary),
    ));

  if (targetPoints.length === 0) return 0;
  log(`${targetPoints.length} ${levelName} points need bubbled summaries`);

  let count = 0;
  for (const tp of targetPoints) {
    const children = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
        ordinal: points.ordinal,
      })
      .from(points)
      .where(and(eq(points.parentId, tp.id), isNotNull(points.summary)));

    if (children.length === 0) continue;
    children.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

    // For frames (GP3->GP2), also gather frame component content for richer context
    let extraContext = '';
    if (grainLevel === 2) {
      const childIds = children.map(c => c.id);
      if (childIds.length > 0) {
        const components = await db
          .select({
            componentType: frameComponents.componentType,
            content: frameComponents.content,
            speaker: frameComponents.speaker,
          })
          .from(frameComponents)
          .where(inArray(frameComponents.framePointId, childIds));

        const dialogueLines = components
          .filter(c => c.componentType === 'dialogue' && c.content)
          .map(c => `${c.speaker ?? 'UNKNOWN'}: "${(c.content ?? '').slice(0, 100)}"`)
          .slice(0, 5);
        if (dialogueLines.length > 0) {
          extraContext = `\n\nKey dialogue:\n${dialogueLines.join('\n')}`;
        }
      }
    }

    const childTexts = children.map((c, i) => {
      const label = c.title ?? `Point ${i + 1}`;
      return `${i + 1}. ${label}: ${c.summary}`;
    }).join('\n');

    const userPrompt = `Write a ${levelName}-level summary for "${tp.title ?? 'Untitled'}" based on these ${children.length} child summaries:\n\n${childTexts}${extraContext}`;

    try {
      const response = await chat(
        [
          { role: 'system', content: BUBBLE_SYSTEM },
          { role: 'user', content: userPrompt },
        ],
        { temperature: 0.3, maxTokens: 300 },
      );

      const summary = response.content.trim();
      if (summary) {
        await db.update(points).set({ summary }).where(eq(points.id, tp.id));
        count++;
      }
    } catch (err) {
      log(`Bubble failed for ${levelName} "${tp.title}": ${(err as Error).message}`);
    }
  }
  return count;
}

/**
 * Bubble summaries for coarse points at a specific coarseLevel.
 */
async function bubbleCoarseLevel(
  sourceId: string,
  coarseLevel: number,
  levelLabel: string,
  log: (msg: string) => void,
): Promise<number> {
  const coarsePoints = await db
    .select({
      id: points.id,
      title: points.title,
      pointType: points.pointType,
      coarseLevel: points.coarseLevel,
    })
    .from(points)
    .where(and(
      eq(points.sourceId, sourceId),
      eq(points.pointClass, 'coarse'),
      eq(points.coarseLevel, coarseLevel),
      isNull(points.summary),
    ));

  if (coarsePoints.length === 0) return 0;
  log(`${coarsePoints.length} ${levelLabel} coarse points need summaries`);

  let count = 0;
  for (const cp of coarsePoints) {
    const children = await db
      .select({
        id: points.id,
        title: points.title,
        summary: points.summary,
        ordinal: points.ordinal,
      })
      .from(points)
      .where(and(eq(points.parentId, cp.id), isNotNull(points.summary)));

    if (children.length === 0) continue;
    children.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

    // For CP1 (episode/sequence), gather character presence for richer context
    let characterContext = '';
    if (coarseLevel === 1) {
      const childIds = children.map(c => c.id);
      if (childIds.length > 0) {
        const presence = await db
          .select({
            entityId: pointEntityPresence.entityId,
            pointId: pointEntityPresence.pointId,
          })
          .from(pointEntityPresence)
          .where(inArray(pointEntityPresence.pointId, childIds));

        const uniqueEntityIds = [...new Set(presence.map(p => p.entityId))];
        if (uniqueEntityIds.length > 0) {
          const entityRows = await db
            .select({ id: entities.id, name: entities.name })
            .from(entities)
            .where(inArray(entities.id, uniqueEntityIds));
          const names = entityRows.map(e => e.name).slice(0, 10);
          characterContext = `\n\nCharacters present: ${names.join(', ')}`;
        }
      }
    }

    const childTexts = children.map((c, i) => {
      const label = c.title ?? `Point ${i + 1}`;
      return `${i + 1}. ${label}: ${c.summary}`;
    }).join('\n');

    const userPrompt = `Write a ${levelLabel}-level overview brief for "${cp.title ?? 'Untitled'}" based on these ${children.length} child summaries:\n\n${childTexts}${characterContext}`;

    try {
      const response = await chat(
        [
          { role: 'system', content: BUBBLE_SYSTEM },
          { role: 'user', content: userPrompt },
        ],
        { temperature: 0.3, maxTokens: 300 },
      );

      const summary = response.content.trim();
      if (summary) {
        await db.update(points).set({ summary }).where(eq(points.id, cp.id));
        log(`${levelLabel} "${cp.title}": ${summary.slice(0, 80)}...`);
        count++;
      }
    } catch (err) {
      log(`Bubble failed for ${cp.id}: ${(err as Error).message}`);
    }
  }
  return count;
}

// ═══════════════════════════════════════════════════════════════════════
// STEP 3: SCENE BEATS CLASSIFICATION — LLM classifies 8-12 story beats
// Ported from narrative-engine.ts classifyNarrativeElements()
// Stored as narrative_threads with narrativeType = 'story_beat'
// ═══════════════════════════════════════════════════════════════════════

const SCENE_BEATS_SYSTEM = `You are a master story analyst — a script reader who identifies the narrative DNA of screenplays and novels.

Given scene/episode summaries with character presence data, produce a JSON object with:

1. "scene_beats" — array of 8-12 story beats. Each captures WHAT happens narratively:
   {
     "scene_label": "A vivid, specific scene title (not 'Section 1')",
     "beat_type": "exposition" | "inciting_incident" | "rising_action" | "midpoint" | "complication" | "crisis" | "climax" | "falling_action" | "resolution",
     "tension_level": number (0 to 1),
     "dominant_emotion": "hostile" | "warm" | "tense" | "fearful" | "playful" | "reverent" | "neutral",
     "characters_present": ["character names in this beat"],
     "one_line": "One sentence — what happens in this beat"
   }

RULES:
- Output ONLY valid JSON. No markdown, no explanation.
- Scene beats should follow the ACTUAL story progression from the summaries.
- Be specific in labels — use character names and plot events.
- Tension levels should rise and fall naturally (classic dramatic arc).`;

async function classifySceneBeats(
  sourceId: string,
  log: (msg: string) => void,
): Promise<{ beats: SceneBeat[]; stored: number }> {
  // Gather all GP1 (scene) level points with summaries
  const scenes = await db
    .select({
      id: points.id,
      title: points.title,
      summary: points.summary,
      ordinal: points.ordinal,
    })
    .from(points)
    .where(and(
      eq(points.sourceId, sourceId),
      eq(points.pointClass, 'grain'),
      eq(points.grainLevel, 1),
      isNotNull(points.summary),
    ));

  scenes.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

  if (scenes.length === 0) {
    log('No scene-level summaries available for beat classification');
    return { beats: [], stored: 0 };
  }

  // Gather character presence per scene
  const sceneIds = scenes.map(s => s.id);
  const presenceRows = sceneIds.length > 0
    ? await db
        .select({
          pointId: pointEntityPresence.pointId,
          entityId: pointEntityPresence.entityId,
        })
        .from(pointEntityPresence)
        .where(inArray(pointEntityPresence.pointId, sceneIds))
    : [];

  const entityIds = [...new Set(presenceRows.map(p => p.entityId))];
  const entityNameMap = new Map<string, string>();
  if (entityIds.length > 0) {
    const entityRows = await db
      .select({ id: entities.id, name: entities.name })
      .from(entities)
      .where(inArray(entities.id, entityIds));
    for (const e of entityRows) entityNameMap.set(e.id, e.name);
  }

  // Build scene-to-characters map
  const sceneChars = new Map<string, string[]>();
  for (const p of presenceRows) {
    const name = entityNameMap.get(p.entityId);
    if (!name) continue;
    if (!sceneChars.has(p.pointId)) sceneChars.set(p.pointId, []);
    sceneChars.get(p.pointId)!.push(name);
  }

  // Build scene evidence text
  const sceneEvidence = scenes.map((s, i) => {
    const chars = sceneChars.get(s.id) ?? [];
    const charStr = chars.length > 0 ? ` [Characters: ${chars.slice(0, 6).join(', ')}]` : '';
    return `${i + 1}. ${s.title ?? `Scene ${i + 1}`}: ${s.summary}${charStr}`;
  }).join('\n');

  const userPrompt = `Analyze these ${scenes.length} scene summaries and classify the story into 8-12 narrative beats:\n\n${sceneEvidence}`;

  try {
    const { data } = await chatJSON<{ scene_beats: SceneBeat[] }>(
      SCENE_BEATS_SYSTEM,
      userPrompt,
      { temperature: 0.3, maxTokens: 2048 },
    );

    const beats = data.scene_beats ?? [];
    log(`Classified ${beats.length} scene beats`);

    // Store as narrative_threads with type 'story_beat'
    // First delete existing story_beat threads for this source
    const existingBeats = await db
      .select({ id: narrativeThreads.id })
      .from(narrativeThreads)
      .where(and(
        eq(narrativeThreads.sourceId, sourceId),
        eq(narrativeThreads.narrativeType, 'story_beat'),
      ));
    for (const eb of existingBeats) {
      await db.delete(threadPoints).where(eq(threadPoints.threadId, eb.id));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.id, eb.id));
    }

    let stored = 0;
    for (let i = 0; i < beats.length; i++) {
      const beat = beats[i];
      const beatColor = tensionToColor(beat.tension_level ?? 0.5);

      const [thread] = await db
        .insert(narrativeThreads)
        .values({
          sourceId,
          name: beat.scene_label ?? `Beat ${i + 1}`,
          description: beat.one_line ?? '',
          threadType: beat.beat_type ?? 'rising_action',
          color: beatColor,
          narrativeType: 'story_beat',
          isMainPlot: false,
        })
        .returning({ id: narrativeThreads.id });

      // Link beat to the nearest scene point by ordinal position
      if (thread && scenes.length > 0) {
        const sceneIdx = Math.min(
          Math.floor((i / beats.length) * scenes.length),
          scenes.length - 1,
        );
        await db.insert(threadPoints).values({
          threadId: thread.id,
          pointId: scenes[sceneIdx].id,
          intensity: beat.tension_level ?? 0.5,
          position: i / beats.length,
        });
      }

      stored++;
      log(`  ${String(i + 1).padStart(2)}. [${(beat.beat_type ?? '').padEnd(16)}] ${(beat.scene_label ?? '').slice(0, 40)} — ${(beat.one_line ?? '').slice(0, 60)}`);
    }

    return { beats, stored };
  } catch (err) {
    log(`Scene beats classification failed: ${(err as Error).message}`);
    return { beats: [], stored: 0 };
  }
}

function tensionToColor(tension: number): string {
  // Low tension = cool blue, high tension = hot red
  if (tension < 0.25) return '#3b82f6'; // blue
  if (tension < 0.45) return '#22c55e'; // green
  if (tension < 0.65) return '#eab308'; // yellow
  if (tension < 0.80) return '#f97316'; // orange
  return '#ef4444'; // red
}

// ═══════════════════════════════════════════════════════════════════════
// STEP 4: CHARACTER ARCS — LLM computes arc trajectories
// Ported from narrative-engine.ts computeCharacterArcs()
// Stored as narrative_threads with narrativeType = 'character_arc'
// ═══════════════════════════════════════════════════════════════════════

const CHARACTER_ARCS_SYSTEM = `You are a narrative analyst classifying character arcs and story themes.

Given character evidence — their scene presence, dialogue, and actions — output a JSON object with two keys:

1. "arcs" — array of objects, one per character:
   {
     "name": "CharacterName",
     "arc_type": "growth" | "fall" | "disillusionment" | "enlightenment" | "return" | "transformation" | "steadfast" | "corruption",
     "start_state": "brief phrase — character at story start",
     "midpoint_state": "brief phrase — character at midpoint crisis",
     "end_state": "brief phrase — character at story end",
     "trajectory": number (-1 to 1: -1=descending, 0=flat, 1=ascending),
     "intensity": number (0 to 1: how dramatic is the change),
     "agency": number (0 to 1: does the character drive events or react?),
     "turning_point": "brief phrase — the key moment that changes them"
   }

2. "themes" — array of 3-6 thematic threads:
   {
     "name": "theme name (1-3 words)",
     "description": "one sentence describing the theme",
     "characters": ["who embodies this theme"],
     "progression": "how the theme evolves across the story"
   }

RULES:
- Output ONLY valid JSON. No markdown, no explanation.
- Every character in the list gets an arc entry.
- Use the evidence to infer — don't echo data back.
- If evidence is thin, infer from genre conventions and character actions.`;

async function computeCharacterArcs(
  sourceId: string,
  log: (msg: string) => void,
): Promise<{ arcs: CharacterArc[]; themes: ThematicThread[]; stored: number }> {
  // Get all character entities for this source
  const entityRows = await db
    .select({
      id: entities.id,
      name: entities.name,
      entityType: entities.entityType,
      mentionCount: entities.mentionCount,
    })
    .from(entities)
    .where(and(eq(entities.sourceId, sourceId), eq(entities.entityType, 'character')));

  if (entityRows.length === 0) {
    log('No character entities found');
    return { arcs: [], themes: [], stored: 0 };
  }

  // Sort by mention count, take top 15
  entityRows.sort((a, b) => (b.mentionCount ?? 0) - (a.mentionCount ?? 0));
  const topCharacters = entityRows.slice(0, 15);

  // For each character, gather their presence across scenes
  const characterEvidence: Array<{ name: string; evidence: string }> = [];

  for (const char of topCharacters) {
    const parts: string[] = [`CHARACTER: ${char.name}`];
    parts.push(`Mentions: ${char.mentionCount ?? 0}`);

    // Get scenes where this character appears
    const presencePoints = await db
      .select({
        pointId: pointEntityPresence.pointId,
        role: pointEntityPresence.role,
      })
      .from(pointEntityPresence)
      .where(eq(pointEntityPresence.entityId, char.id));

    if (presencePoints.length > 0) {
      const pointIds = presencePoints.map(p => p.pointId);
      const scenePoints = await db
        .select({
          id: points.id,
          title: points.title,
          summary: points.summary,
          ordinal: points.ordinal,
          grainLevel: points.grainLevel,
        })
        .from(points)
        .where(and(
          inArray(points.id, pointIds),
          eq(points.pointClass, 'grain'),
          eq(points.grainLevel, 1),
        ));

      scenePoints.sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

      if (scenePoints.length > 0) {
        parts.push(`Appears in ${scenePoints.length} scenes`);

        // First, mid, and last scene summaries
        const first = scenePoints[0];
        const mid = scenePoints[Math.floor(scenePoints.length / 2)];
        const last = scenePoints[scenePoints.length - 1];

        if (first.summary) parts.push(`First scene: ${first.title} — ${first.summary}`);
        if (mid.summary && mid.id !== first.id) parts.push(`Mid scene: ${mid.title} — ${mid.summary}`);
        if (last.summary && last.id !== first.id && last.id !== mid.id) parts.push(`Last scene: ${last.title} — ${last.summary}`);
      }

      // Get dialogue content for this character
      const dialogueComps = await db
        .select({
          content: frameComponents.content,
          framePointId: frameComponents.framePointId,
        })
        .from(frameComponents)
        .where(and(
          eq(frameComponents.speakerEntityId, char.id),
          eq(frameComponents.componentType, 'dialogue'),
        ));

      if (dialogueComps.length > 0) {
        parts.push(`Dialogue lines: ${dialogueComps.length}`);
        // Sample a few dialogue lines
        const samples = dialogueComps
          .filter(d => d.content)
          .slice(0, 4)
          .map(d => `"${(d.content ?? '').slice(0, 120)}"`);
        if (samples.length > 0) parts.push(`Sample dialogue: ${samples.join(' | ')}`);
      }
    }

    characterEvidence.push({ name: char.name, evidence: parts.join('\n') });
  }

  const evidenceBlock = characterEvidence.map(c => `--- ${c.name} ---\n${c.evidence}`).join('\n\n');
  const charList = characterEvidence.map(c => c.name).join(', ');

  // Also gather overall story context from CP1/CP2 summaries
  const coarseSummaries = await db
    .select({
      title: points.title,
      summary: points.summary,
      coarseLevel: points.coarseLevel,
      ordinal: points.ordinal,
    })
    .from(points)
    .where(and(
      eq(points.sourceId, sourceId),
      eq(points.pointClass, 'coarse'),
      isNotNull(points.summary),
    ));

  coarseSummaries.sort((a, b) => (a.coarseLevel ?? 0) - (b.coarseLevel ?? 0));
  const storyContext = coarseSummaries
    .map(c => {
      const level = c.coarseLevel === 3 ? 'Series' : c.coarseLevel === 2 ? 'Act' : 'Episode';
      return `[${level}] ${c.title}: ${c.summary}`;
    })
    .join('\n');

  const userPrompt = `STORY OVERVIEW:\n${storyContext || '(not available)'}\n\nCHARACTERS TO ANALYZE: ${charList}\n\n${evidenceBlock}\n\nClassify each character's arc and identify 3-6 story themes.`;

  try {
    const { data } = await chatJSON<{ arcs: CharacterArc[]; themes: ThematicThread[] }>(
      CHARACTER_ARCS_SYSTEM,
      userPrompt,
      { temperature: 0.3, maxTokens: 2048 },
    );

    const arcs = data.arcs ?? [];
    const themes = data.themes ?? [];

    log(`Computed ${arcs.length} character arcs, ${themes.length} themes`);

    // Delete existing character_arc threads
    const existingArcs = await db
      .select({ id: narrativeThreads.id })
      .from(narrativeThreads)
      .where(and(
        eq(narrativeThreads.sourceId, sourceId),
        eq(narrativeThreads.narrativeType, 'character_arc'),
      ));
    for (const ea of existingArcs) {
      await db.delete(threadPoints).where(eq(threadPoints.threadId, ea.id));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.id, ea.id));
    }

    let stored = 0;
    for (const arc of arcs) {
      const arcDescription = [
        `Arc: ${arc.arc_type}`,
        `Start: ${arc.start_state}`,
        `Midpoint: ${arc.midpoint_state ?? ''}`,
        `End: ${arc.end_state}`,
        `Turning point: ${arc.turning_point ?? ''}`,
        `Trajectory: ${arc.trajectory ?? 0}, Intensity: ${arc.intensity ?? 0}, Agency: ${arc.agency ?? 0}`,
      ].join(' | ');

      const arcColor = trajectoryToColor(arc.trajectory ?? 0);

      await db.insert(narrativeThreads).values({
        sourceId,
        name: `${arc.name} — ${arc.arc_type}`,
        description: arcDescription,
        threadType: arc.arc_type ?? 'unknown',
        color: arcColor,
        narrativeType: 'character_arc',
        isMainPlot: false,
      });

      stored++;
      const arrow = (arc.trajectory ?? 0) > 0 ? 'UP' : (arc.trajectory ?? 0) < 0 ? 'DN' : '--';
      log(`  ${arrow} ${arc.name.padEnd(22)} ${(arc.arc_type ?? '').padEnd(16)} intensity:${(arc.intensity ?? 0).toFixed(1)} agency:${(arc.agency ?? 0).toFixed(1)}`);
    }

    // Store themes as narrative_threads with narrativeType = 'theme'
    const existingThemes = await db
      .select({ id: narrativeThreads.id })
      .from(narrativeThreads)
      .where(and(
        eq(narrativeThreads.sourceId, sourceId),
        eq(narrativeThreads.narrativeType, 'theme' as any),
      ));
    for (const et of existingThemes) {
      await db.delete(threadPoints).where(eq(threadPoints.threadId, et.id));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.id, et.id));
    }

    for (const theme of themes) {
      await db.insert(narrativeThreads).values({
        sourceId,
        name: theme.name,
        description: `${theme.description} | Characters: ${(theme.characters ?? []).join(', ')} | Progression: ${theme.progression ?? ''}`,
        threadType: 'theme',
        color: '#8b5cf6', // purple for themes
        narrativeType: 'theme' as any,
        isMainPlot: false,
      });
      log(`  Theme: ${theme.name} — ${(theme.characters ?? []).join(', ')}`);
    }

    return { arcs, themes, stored };
  } catch (err) {
    log(`Character arcs computation failed: ${(err as Error).message}`);
    return { arcs: [], themes: [], stored: 0 };
  }
}

function trajectoryToColor(trajectory: number): string {
  if (trajectory > 0.3) return '#22c55e'; // green — ascending
  if (trajectory < -0.3) return '#ef4444'; // red — descending
  return '#6b7280'; // gray — flat
}

// ═══════════════════════════════════════════════════════════════════════
// STEP 5: NARRATIVE PROFILE SYNTHESIS — swimlane-style story outline
// Ported from narrative-engine.ts buildNarrativeProfile()
// Stores structured beat data in the `prose` field of the CP3 (top-level) point
// and as narrative_threads with narrativeType = 'narrative_profile'
// ═══════════════════════════════════════════════════════════════════════

const NARRATIVE_PROFILE_SYSTEM = `You are a story analyst writing a narrative outline for a screenplay bible.

Given story summaries, character arcs, and scene beats, produce a JSON array of narrative beats that outline the story from beginning to end.

Each beat is an object:
{
  "field_name": "beat_01_opening_hook",
  "field_label": "Opening Hook",
  "field_value": "A prose description of this story beat (2-4 sentences)",
  "beat_type": "exposition" | "inciting_incident" | "rising_action" | "midpoint" | "complication" | "crisis" | "climax" | "falling_action" | "resolution" | "denouement",
  "story_pct_start": 0.0,
  "story_pct_end": 0.10,
  "characters_involved": "Character1, Character2",
  "tension_level": 0.3
}

RULES:
- Output ONLY valid JSON array. No markdown, no explanation.
- Create 8-15 beats that tell the complete story arc.
- Each beat's field_value should be vivid prose — not a data dump.
- Use the evidence as INSPIRATION, not as data to echo back.
- Cover the full story: opening -> inciting incident -> rising action -> midpoint -> complications -> crisis -> climax -> resolution -> denouement.
- Beats should flow as a coherent narrative summary.
- tension_level: 0.0 (calm) to 1.0 (maximum tension).
- story_pct_start/end: approximate position in the story (0.0 to 1.0).
- field_name: use snake_case with beat number prefix (beat_01_, beat_02_, etc.).`;

async function synthesizeNarrativeProfile(
  sourceId: string,
  sceneBeats: SceneBeat[],
  characterArcs: CharacterArc[],
  themes: ThematicThread[],
  log: (msg: string) => void,
): Promise<number> {
  // Gather all coarse + grain scene summaries for story evidence
  const allSummaries = await db
    .select({
      title: points.title,
      summary: points.summary,
      pointClass: points.pointClass,
      coarseLevel: points.coarseLevel,
      grainLevel: points.grainLevel,
      ordinal: points.ordinal,
    })
    .from(points)
    .where(and(
      eq(points.sourceId, sourceId),
      isNotNull(points.summary),
    ));

  // Build evidence sections
  const evidence: string[] = [];

  // Story structure from coarse summaries
  const coarsePts = allSummaries
    .filter(p => p.pointClass === 'coarse')
    .sort((a, b) => (a.coarseLevel ?? 0) - (b.coarseLevel ?? 0));

  if (coarsePts.length > 0) {
    evidence.push('STORY STRUCTURE:');
    for (const c of coarsePts) {
      const level = c.coarseLevel === 3 ? 'Series/Feature' : c.coarseLevel === 2 ? 'Act' : 'Episode/Sequence';
      evidence.push(`  [${level}] ${c.title}: ${c.summary}`);
    }
    evidence.push('');
  }

  // Scene summaries (GP1) for detailed progression
  const scenePts = allSummaries
    .filter(p => p.pointClass === 'grain' && p.grainLevel === 1)
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0));

  if (scenePts.length > 0) {
    evidence.push(`SCENE PROGRESSION (${scenePts.length} scenes):`);
    for (const s of scenePts.slice(0, 20)) {
      evidence.push(`  ${s.title}: ${s.summary}`);
    }
    evidence.push('');
  }

  // Scene beats from step 3
  if (sceneBeats.length > 0) {
    evidence.push('CLASSIFIED BEATS:');
    for (const b of sceneBeats) {
      evidence.push(`  [${b.beat_type}] ${b.scene_label}: ${b.one_line} (tension: ${b.tension_level})`);
    }
    evidence.push('');
  }

  // Character arcs from step 4
  if (characterArcs.length > 0) {
    evidence.push('CHARACTER ARCS:');
    for (const a of characterArcs) {
      evidence.push(`  ${a.name}: ${a.arc_type} — "${a.start_state}" -> "${a.end_state}" (turning point: ${a.turning_point})`);
    }
    evidence.push('');
  }

  // Themes
  if (themes.length > 0) {
    evidence.push('THEMES:');
    for (const t of themes) {
      evidence.push(`  ${t.name}: ${t.description} (${(t.characters ?? []).join(', ')})`);
    }
    evidence.push('');
  }

  if (evidence.length === 0) {
    log('No evidence available for narrative profile');
    return 0;
  }

  try {
    const { data } = await chatJSON<NarrativeBeat[]>(
      NARRATIVE_PROFILE_SYSTEM,
      evidence.join('\n'),
      { temperature: 0.3, maxTokens: 3000 },
    );

    let beats: NarrativeBeat[];
    if (Array.isArray(data)) {
      beats = data;
    } else if (typeof data === 'object' && 'beats' in (data as any)) {
      beats = (data as any).beats;
    } else {
      log('Unexpected narrative profile response shape');
      return 0;
    }

    log(`Synthesized ${beats.length} narrative profile beats`);

    // Delete existing narrative_profile threads
    const existingProfile = await db
      .select({ id: narrativeThreads.id })
      .from(narrativeThreads)
      .where(and(
        eq(narrativeThreads.sourceId, sourceId),
        eq(narrativeThreads.narrativeType, 'narrative_profile' as any),
      ));
    for (const ep of existingProfile) {
      await db.delete(threadPoints).where(eq(threadPoints.threadId, ep.id));
      await db.delete(narrativeThreads).where(eq(narrativeThreads.id, ep.id));
    }

    // Store each beat as a narrative_thread
    let stored = 0;
    for (let i = 0; i < beats.length; i++) {
      const b = beats[i];
      const beatColor = tensionToColor(b.tension_level ?? 0.5);

      const description = [
        b.field_value ?? '',
        `Characters: ${b.characters_involved ?? ''}`,
        `Story position: ${((b.story_pct_start ?? 0) * 100).toFixed(0)}%-${((b.story_pct_end ?? 0) * 100).toFixed(0)}%`,
        `Tension: ${b.tension_level ?? 0.5}`,
      ].join(' | ');

      await db.insert(narrativeThreads).values({
        sourceId,
        name: b.field_label ?? `Beat ${i + 1}`,
        description,
        threadType: b.beat_type ?? 'rising_action',
        color: beatColor,
        narrativeType: 'narrative_profile' as any,
        isMainPlot: i === 0, // mark first beat
      });

      stored++;
      const tensionBar = '#'.repeat(Math.round((b.tension_level ?? 0.5) * 10));
      log(`  ${b.field_label?.toUpperCase() ?? `BEAT ${i + 1}`} [${((b.story_pct_start ?? 0) * 100).toFixed(0)}%-${((b.story_pct_end ?? 0) * 100).toFixed(0)}%] ${tensionBar} ${(b.field_value ?? '').slice(0, 60)}`);
    }

    // Also store the full profile as prose on the CP3 (top-level) point
    const cp3 = await db
      .select({ id: points.id })
      .from(points)
      .where(and(
        eq(points.sourceId, sourceId),
        eq(points.pointClass, 'coarse'),
        eq(points.coarseLevel, 3),
      ));

    if (cp3.length > 0) {
      const profileProse = beats.map((b, i) => {
        return `## ${b.field_label ?? `Beat ${i + 1}`} (${b.beat_type})\n${b.field_value ?? ''}\nCharacters: ${b.characters_involved ?? 'N/A'}`;
      }).join('\n\n');

      await db
        .update(points)
        .set({ prose: profileProse })
        .where(eq(points.id, cp3[0].id));
    }

    return stored;
  } catch (err) {
    log(`Narrative profile synthesis failed: ${(err as Error).message}`);
    return 0;
  }
}

// ═══════════════════════════════════════════════════════════════════════
// MAIN ENTRY POINT — orchestrates the full aftereffects pipeline
// ═══════════════════════════════════════════════════════════════════════

/**
 * Run the full aftereffects pipeline for a source:
 *   1. Grain summaries (GP3 frames)
 *   2. Bottom-up bubbling (GP2 -> GP1 -> CP1 -> CP2 -> CP3)
 *   3. Scene beats classification
 *   4. Character arcs computation
 *   5. Narrative profile synthesis
 *
 * Returns structured results. Non-blocking — errors are captured, not thrown.
 */
export async function runAftereffects(
  sourceId: string,
  logger?: PipelineLogger,
): Promise<AftereffectsResult> {
  const startTime = Date.now();
  const result: AftereffectsResult = {
    grainSummaries: 0,
    coarseSummaries: 0,
    sceneBeats: 0,
    characterArcs: 0,
    narrativeProfile: 0,
    errors: [],
    durationMs: 0,
  };

  const log = (msg: string) => {
    const line = `${TAG} ${msg}`;
    console.log(line);
    logger?.info('aftereffects', msg);
  };

  log(`Starting aftereffects pipeline for source ${sourceId}`);

  // Step 1: Grain summaries
  try {
    log('[1/5] Summarizing grain points...');
    result.grainSummaries = await summarizeUnsummarized(sourceId, log);
  } catch (err) {
    const msg = `Grain summaries failed: ${(err as Error).message}`;
    result.errors.push(msg);
    log(msg);
  }

  // Step 2: Bottom-up bubbling
  try {
    log('[2/5] Bubbling coarse summaries...');
    result.coarseSummaries = await bubbleCoarseSummaries(sourceId, log);
  } catch (err) {
    const msg = `Coarse bubbling failed: ${(err as Error).message}`;
    result.errors.push(msg);
    log(msg);
  }

  // Step 3: Scene beats
  let sceneBeats: SceneBeat[] = [];
  try {
    log('[3/5] Classifying scene beats...');
    const beatResult = await classifySceneBeats(sourceId, log);
    sceneBeats = beatResult.beats;
    result.sceneBeats = beatResult.stored;
  } catch (err) {
    const msg = `Scene beats failed: ${(err as Error).message}`;
    result.errors.push(msg);
    log(msg);
  }

  // Step 4: Character arcs
  let characterArcs: CharacterArc[] = [];
  let themes: ThematicThread[] = [];
  try {
    log('[4/5] Computing character arcs...');
    const arcResult = await computeCharacterArcs(sourceId, log);
    characterArcs = arcResult.arcs;
    themes = arcResult.themes;
    result.characterArcs = arcResult.stored;
  } catch (err) {
    const msg = `Character arcs failed: ${(err as Error).message}`;
    result.errors.push(msg);
    log(msg);
  }

  // Step 5: Narrative profile
  try {
    log('[5/5] Synthesizing narrative profile...');
    result.narrativeProfile = await synthesizeNarrativeProfile(
      sourceId, sceneBeats, characterArcs, themes, log,
    );
  } catch (err) {
    const msg = `Narrative profile failed: ${(err as Error).message}`;
    result.errors.push(msg);
    log(msg);
  }

  result.durationMs = Date.now() - startTime;

  log('='.repeat(50));
  log('AFTEREFFECTS COMPLETE');
  log(`  Grain summaries: ${result.grainSummaries}`);
  log(`  Coarse summaries: ${result.coarseSummaries}`);
  log(`  Scene beats: ${result.sceneBeats}`);
  log(`  Character arcs: ${result.characterArcs}`);
  log(`  Narrative profile: ${result.narrativeProfile}`);
  log(`  Duration: ${(result.durationMs / 1000).toFixed(1)}s`);
  if (result.errors.length > 0) {
    log(`  Errors: ${result.errors.length}`);
    for (const e of result.errors) log(`    ${e}`);
  }
  log('='.repeat(50));

  return result;
}
