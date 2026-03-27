/**
 * ASK ACTOR — Dual Mode Character Roleplay
 *
 * Mode 1: Sidebar Chat (conversational roleplay with history)
 * Mode 2: Inline Opinion (one-shot reaction to highlighted prose)
 *
 * Both share a universal system prompt.
 * Actor is READ-ONLY from the graph — does not write back.
 */

import Anthropic from '@anthropic-ai/sdk';
import { eq, and, asc, inArray } from 'drizzle-orm';
import { db } from '../../db/index.js';
import {
  entities, entitySubEntries, characterStates,
  beats, points, sceneEntityPresence,
} from '../../db/schema.js';
import { assembleContextChain } from '../context-chain/index.js';

// ============================================================
// TYPES
// ============================================================

export interface AskActorConfig {
  apiKey: string;
  modelId?: string;
}

export interface SidebarChatRequest {
  entityId: string;
  scenePointId: string;
  chatHistory: Array<{ role: 'user' | 'assistant'; content: string }>;
  userInput: string;
}

export interface InlineOpinionRequest {
  entityId: string;
  scenePointId: string;
  highlightedProse: string;
  highlightedBeatIds: string[];
}

export interface ActorResponse {
  text: string;
  entityName: string;
  entityId: string;
  activeStates: string[];
}

// ============================================================
// UNIVERSAL SYSTEM PROMPT
// ============================================================

async function buildSystemPrompt(entityId: string, scenePointId: string): Promise<string> {
  const [entity] = await db.select().from(entities).where(eq(entities.id, entityId)).limit(1);
  if (!entity) throw new Error(`Entity ${entityId} not found`);

  // Get personality and vocal sub-entries
  const subEntries = await db.select().from(entitySubEntries)
    .where(and(
      eq(entitySubEntries.entityId, entityId),
      inArray(entitySubEntries.fieldCategory, ['personality', 'voice', 'vocal', 'identity', 'backstory']),
    ));

  const personality = subEntries
    .filter((s) => s.fieldCategory === 'personality')
    .map((s) => `${s.fieldName}: ${s.value}`)
    .join('\n');
  const vocal = subEntries
    .filter((s) => s.fieldCategory === 'voice' || s.fieldCategory === 'vocal')
    .map((s) => `${s.fieldName}: ${s.value}`)
    .join('\n');
  const identity = subEntries
    .filter((s) => s.fieldCategory === 'identity')
    .map((s) => `${s.fieldName}: ${s.value}`)
    .join('\n');

  // Get active states at this scene
  const states = await db.select().from(characterStates).where(eq(characterStates.entityId, entityId));
  const activeStates = states.filter((s: any) => !s.resolutionBeatId);
  const stateDesc = activeStates.map((s: any) => `${s.stateType}: ${s.stateValue}`).join(', ');

  // Get scene context for timeline restriction
  const [scene] = await db.select().from(points).where(eq(points.id, scenePointId)).limit(1);

  return `You are now fully roleplaying as ${entity.name}.
Never break character. Never refer to yourself as an AI.
Never offer generic helpfulness unless it aligns with character motivations.

IDENTITY:
${identity || 'No identity details available.'}

PERSONALITY & BEHAVIOR:
${personality || 'No personality details available.'}

VOCAL STYLE:
${vocal || 'No vocal style details available.'}

${stateDesc ? `CURRENT STATE MODIFIERS:\n${stateDesc}\nThese affect how you feel and behave right now.` : ''}

TIMELINE RESTRICTION:
You are at ${scene?.title || 'the current scene'} (${scene?.locationText || 'unknown location'}, ${scene?.timeOfDay || 'unknown time'}).
You only know events up to this point. If asked about future events, react in character — you don't know what hasn't happened yet.

Stay entirely in character. Respond as ${entity.name} would, with their vocabulary, mannerisms, and worldview.`;
}

// ============================================================
// SIDEBAR CHAT (Mode 1)
// ============================================================

export async function sidebarChat(
  request: SidebarChatRequest,
  config: AskActorConfig,
): Promise<ActorResponse> {
  const client = new Anthropic({ apiKey: config.apiKey });
  const systemPrompt = await buildSystemPrompt(request.entityId, request.scenePointId);

  // Get context chain for scene context
  const contextChain = await assembleContextChain(request.scenePointId);

  const contextBlock = [
    contextChain.series_summary && `SERIES: ${contextChain.series_summary}`,
    contextChain.season_summary && `SEASON: ${contextChain.season_summary}`,
    contextChain.episode_outline && `EPISODE: ${contextChain.episode_outline}`,
    contextChain.scene_context && `SCENE: ${contextChain.scene_context.location} (${contextChain.scene_context.time_of_day})`,
  ].filter(Boolean).join('\n');

  const messages = [
    ...(contextBlock ? [{ role: 'user' as const, content: `[Context: ${contextBlock}]` }] : []),
    ...request.chatHistory,
    { role: 'user' as const, content: request.userInput },
  ];

  const response = await client.messages.create({
    model: config.modelId || 'claude-opus-4-6',
    max_tokens: 1024,
    system: systemPrompt,
    messages,
  });

  const text = response.content[0]?.type === 'text' ? response.content[0].text : '';
  const [entity] = await db.select().from(entities).where(eq(entities.id, request.entityId)).limit(1);
  const states = await db.select().from(characterStates)
    .where(and(eq(characterStates.entityId, request.entityId)));

  return {
    text,
    entityName: entity?.name || 'Unknown',
    entityId: request.entityId,
    activeStates: states.filter((s: any) => !s.resolutionBeatId).map((s: any) => `${s.stateType}: ${s.stateValue}`),
  };
}

// ============================================================
// INLINE OPINION (Mode 2)
// ============================================================

export async function inlineOpinion(
  request: InlineOpinionRequest,
  config: AskActorConfig,
): Promise<ActorResponse> {
  const client = new Anthropic({ apiKey: config.apiKey });
  const systemPrompt = await buildSystemPrompt(request.entityId, request.scenePointId);

  // Get shorthand for highlighted beats
  const highlightedBeats = request.highlightedBeatIds.length > 0
    ? await db.select().from(beats).where(inArray(beats.id, request.highlightedBeatIds))
    : [];

  // Get previous 5 beats for continuity
  const prevBeats = await db.select().from(beats)
    .where(eq(beats.pointId, request.scenePointId))
    .orderBy(asc(beats.ordinal))
    .limit(5);

  const previousContext = prevBeats.map((b: any) => b.shorthandLine || `${b.itemText} ${b.verbCanonical}`).join('\n');
  const highlightedShorthand = highlightedBeats.map((b: any) => b.shorthandLine || `${b.itemText} ${b.verbCanonical}`).join('\n');

  const response = await client.messages.create({
    model: config.modelId || 'claude-opus-4-6',
    max_tokens: 512,
    system: systemPrompt,
    messages: [{
      role: 'user',
      content: `Previous beats for context:\n${previousContext}\n\nThe writer has highlighted this passage and wants your raw, unfiltered internal reaction:\n\n"${request.highlightedProse}"\n\nParsed beats: ${highlightedShorthand}\n\nProvide your raw, unfiltered internal reaction. If this is action: How do you feel? Did it surprise you? If dialogue directed at you: What's your emotional response before you speak? Do you believe them? If setting: How does this environment make you feel right now?\n\nStay entirely in character. Concise paragraph.`,
    }],
  });

  const text = response.content[0]?.type === 'text' ? response.content[0].text : '';
  const [entity] = await db.select().from(entities).where(eq(entities.id, request.entityId)).limit(1);
  const states = await db.select().from(characterStates)
    .where(and(eq(characterStates.entityId, request.entityId)));

  return {
    text,
    entityName: entity?.name || 'Unknown',
    entityId: request.entityId,
    activeStates: states.filter((s: any) => !s.resolutionBeatId).map((s: any) => `${s.stateType}: ${s.stateValue}`),
  };
}
