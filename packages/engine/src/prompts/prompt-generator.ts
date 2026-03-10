/**
 * Prompt Generator — CLR-024/018
 * Generates writing prompts for beat-level points using world context + point chain.
 */
import type Database from 'better-sqlite3';
import { chat } from '../api/claude-cli.js';
import { getModelForTask } from '../api/model-router.js';
import {
  getPoint, getAncestorChain, getChildPoints,
} from '../points/point-crud.js';
import type { PointRow } from '../points/point-crud.js';
import {
  getWorldParams, getAllCharacters, getAllNarratives,
} from '../context/db.js';

// ─── Types ────────────────────────────────────────────────────────

interface CharRow { id: string; name: string; role: string | null }
interface NarRow { id: string; name: string; type: string | null; description: string | null }
type WorldRow = Record<string, unknown>;

export interface BeatPrompt {
  pointId: string;
  pointTitle: string;
  breadcrumb: string;
  prompt: string;
  promptType: 'dialogue' | 'visual' | 'action' | 'state' | 'general';
}

export interface PromptGenerationResult {
  prompts: BeatPrompt[];
  model: string;
  generatedAt: string;
}

export interface PromptOptions {
  /** Generate prompts for specific fields, or 'general' for all-in-one */
  promptType?: BeatPrompt['promptType'];
  /** Max beats to process in one batch */
  maxBeats?: number;
}

// ─── Context Builder ─────────────────────────────────────────────

function buildBeatContext(
  db: Database.Database,
  beat: PointRow,
  ancestors: PointRow[],
  siblings: PointRow[],
): string {
  const blocks: string[] = [];

  // World context (compact)
  const wp = getWorldParams(db) as WorldRow | null;
  if (wp) {
    const relevant = ['genre', 'tone', 'themes', 'central_conflict', 'tech_level']
      .filter(k => wp[k])
      .map(k => `  ${k}: ${String(wp[k])}`)
      .join('\n');
    if (relevant) blocks.push(`[WORLD]\n${relevant}`);
  }

  // Characters (top 5 by role)
  const chars = (getAllCharacters(db) as CharRow[]).slice(0, 5);
  if (chars.length > 0) {
    const charList = chars.map(c => `  ${c.name} (${c.role ?? 'unknown'})`).join('\n');
    blocks.push(`[KEY CHARACTERS]\n${charList}`);
  }

  // Active narratives
  const narratives = (getAllNarratives(db) as NarRow[]).slice(0, 3);
  if (narratives.length > 0) {
    const narList = narratives.map(n => `  ${n.name}: ${n.description ?? n.type ?? ''}`).join('\n');
    blocks.push(`[ACTIVE NARRATIVES]\n${narList}`);
  }

  // Point chain (breadcrumb context)
  if (ancestors.length > 0) {
    const chain = ancestors.map(a => `  ${a.tier}: ${a.title}`).join('\n');
    blocks.push(`[STORY POSITION]\n${chain}\n  → CURRENT: ${beat.tier}: ${beat.title}`);
  }

  // Current beat content (what's already written)
  const existing = [
    beat.content_dialogue && `  Dialogue: ${beat.content_dialogue.slice(0, 200)}`,
    beat.content_visual && `  Visual: ${beat.content_visual.slice(0, 200)}`,
    beat.content_action && `  Action: ${beat.content_action.slice(0, 200)}`,
    beat.content_state && `  State: ${beat.content_state.slice(0, 200)}`,
  ].filter(Boolean).join('\n');
  if (existing) {
    blocks.push(`[EXISTING CONTENT]\n${existing}`);
  }

  // Sibling beats for flow context
  const sibLines = siblings
    .filter(s => s.id !== beat.id)
    .slice(0, 4)
    .map(s => {
      const flag = s.signaled ? ' ★' : '';
      return `  ${s.idx}. ${s.title}${flag}`;
    })
    .join('\n');
  if (sibLines) {
    blocks.push(`[SURROUNDING BEATS]\n${sibLines}`);
  }

  return blocks.join('\n\n');
}

// ─── Single Beat Prompt Generation ───────────────────────────────

async function generateSinglePrompt(
  db: Database.Database,
  beat: PointRow,
  promptType: BeatPrompt['promptType'],
): Promise<string> {
  const ancestors = getAncestorChain(db, beat.id);
  const siblings = beat.parent_id
    ? getChildPoints(db, beat.project_id, beat.parent_id)
    : [];

  const context = buildBeatContext(db, beat, ancestors, siblings);

  const fieldInstructions: Record<string, string> = {
    dialogue: 'Write a writing prompt focused on DIALOGUE for this beat. Guide the writer on what characters should say, the emotional subtext, and conversational dynamics.',
    visual: 'Write a writing prompt focused on VISUAL DESCRIPTION for this beat. Guide the writer on setting details, lighting, character positioning, and visual mood.',
    action: 'Write a writing prompt focused on ACTION for this beat. Guide the writer on physical movement, pacing, choreography, and kinetic energy.',
    state: 'Write a writing prompt focused on INTERNAL STATE for this beat. Guide the writer on character thoughts, emotional shifts, and psychological dynamics.',
    general: 'Write a comprehensive writing prompt for this beat covering dialogue, visuals, action, and internal state. Be specific about what should happen and why it matters to the story.',
  };

  const response = await chat(
    [
      {
        role: 'system',
        content: `You are a writing prompt generator for LucidLines, a story writing application.
Generate a specific, actionable writing prompt for the given beat/scene.
The prompt should help the writer know exactly what to write.
Be concise (3-5 sentences). Reference character names and story elements.
Do NOT write the actual scene — write the PROMPT that guides the writer.`,
      },
      {
        role: 'user',
        content: `${context}\n\n---\n\n${fieldInstructions[promptType]}\n\nBeat: "${beat.title}"`,
      },
    ],
    {
      model: getModelForTask('SUGGEST_PROMPT'),
      maxTokens: 300,
    },
  );

  return response.content;
}

// ─── Batch Generation (Main Entry) ──────────────────────────────

export async function generatePrompts(
  db: Database.Database,
  projectId: string,
  parentId: string | null,
  options: PromptOptions = {},
): Promise<PromptGenerationResult> {
  const promptType = options.promptType ?? 'general';
  const maxBeats = options.maxBeats ?? 10;

  // Get beats under the given parent
  const beats = getChildPoints(db, projectId, parentId)
    .filter((p: PointRow) => p.tier === 'beat' || p.tier === 'panel')
    .slice(0, maxBeats);

  // If no beats found, try getting all grain-tier points
  const targets = beats.length > 0
    ? beats
    : getChildPoints(db, projectId, parentId).slice(0, maxBeats);

  const prompts: BeatPrompt[] = [];

  for (const beat of targets) {
    const ancestors = getAncestorChain(db, beat.id);
    const breadcrumb = [...ancestors.map((a: PointRow) => a.title), beat.title].join(' > ');

    const prompt = await generateSinglePrompt(db, beat, promptType);

    prompts.push({
      pointId: beat.id,
      pointTitle: beat.title,
      breadcrumb,
      prompt,
      promptType,
    });
  }

  return {
    prompts,
    model: 'sonnet',
    generatedAt: new Date().toISOString(),
  };
}

/**
 * Generate a prompt for a single beat by ID.
 */
export async function generateSingleBeatPrompt(
  db: Database.Database,
  pointId: string,
  promptType: BeatPrompt['promptType'] = 'general',
): Promise<BeatPrompt> {
  const beat = getPoint(db, pointId);
  if (!beat) throw new Error(`Point ${pointId} not found`);

  const ancestors = getAncestorChain(db, pointId);
  const breadcrumb = [...ancestors.map((a: PointRow) => a.title), beat.title].join(' > ');

  const prompt = await generateSinglePrompt(db, beat, promptType);

  return {
    pointId: beat.id,
    pointTitle: beat.title,
    breadcrumb,
    prompt,
    promptType,
  };
}
