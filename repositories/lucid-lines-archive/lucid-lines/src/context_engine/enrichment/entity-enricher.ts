/**
 * Glyph Entity Enricher — World-Context-Driven Enrichment Pipeline
 *
 * 3-stage pipeline:
 * 1. EXTRACT (pure TS): Entity + evidence extraction with 20-token context windows
 * 2. SYNTHESIZE (DeepSeek V4 Flash): World context + structured fields per entity
 * 3. MAP (pure TS): Field-to-glyph mapping using lookup tables
 *
 * Low-evidence entities get INFERRED descriptions from world context, never left blank.
 */

import OpenAI from 'openai';
import type { SceneFrame, EntityProfile, EnrichedEntity, WorldContext, GlyphTable, Mention } from '../types.js';
import {
  HAIR_LENGTH_GLYPH, HAIR_STYLE_GLYPH, HAIR_COLOR_GLYPH, BUILD_GLYPH, SKIN_GLYPH,
  CLOTHING_GLYPH, CLOTHING_STYLE_GLYPH, PROP_GLYPH, ENV_GLYPH, TIME_GLYPH, MOOD_GLYPH,
  ERA_GLYPH, ACTION_KEYWORDS, SCENE_EVENT_KEYWORDS, DYNAMICS_KEYWORDS, DY_EMOTION_KEYWORDS,
  MATERIAL_MAP, POSTURE_GLYPH, CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH,
  CLOTHING_FABRIC_GLYPH, CLOTHING_LOWER_GLYPH, CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
  CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH, LIGHTING_KEYWORD_MAP, COLOR_GLYPH,
} from '../glyphs/auto-prompter.js';
import {
  HAIR_LENGTH, HAIR_STYLE, HAIR_COLOR, BUILD_KEYWORDS, SKIN_KEYWORDS,
  CLOTHING_KEYWORDS, CLOTHING_STYLE, PROP_KEYWORDS, LOCATION_TYPE, ERA_KEYWORDS,
} from '../extraction/entity-extractor.js';
import { grabEntityContext } from '../extraction/context-grabber.js';
import { createLiteClient, getLiteApiKey, getLiteModel } from '../../api/lite-llm.js';

// ═══════════════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export type KeywordTable = Record<string, string>;

// Two-step tables: keyword -> canonical -> glyph
export interface TwoStepTable {
  keywords: KeywordTable;
  glyphs: GlyphTable;
}

// ═══════════════════════════════════════════════════════════════════════════════
// CONSTANTS
// ═══════════════════════════════════════════════════════════════════════════════

const NOISE_NAMES = new Set([
  'THE', 'AND', 'BUT', 'FOR', 'NOT', 'WITH', 'HIS', 'HER', 'HAS', 'HAD',
  'WAS', 'ARE', 'THIS', 'THAT', 'THEY', 'THEM', 'THEN', 'THAN', 'INTO',
  'FROM', 'WILL', 'EACH', 'WHICH', 'THEIR', 'HAVE', 'BEEN', 'DOES', 'DONE',
  'JUST', 'ONLY', 'VERY', 'ALSO', 'FLASH', 'BEAT', 'RAPID', 'MONTAGE',
  'CONTINUED', 'CONT', 'CUT', 'FADE', 'PRESENT', 'ANGLE', 'CLOSE', 'WIDE',
  'SHOT', 'OVER', 'BACK', 'KILLS', 'STARRING', 'CONFIDENTIAL', 'PREPARED',
  'CONCEPT', 'SIZZLE', 'SCENE', 'FINAL', 'ALL', 'RIGHTS', 'RESERVED',
]);

const NON_CHARACTER_KEYWORDS = [
  'project', 'code', 'software', 'system', 'device', 'program', 'engine',
  'platform', 'app', 'application', 'module', 'framework', 'protocol',
  'tool', 'product', 'service', 'database', 'server', 'network',
];

const AGE_VARIANT_PREFIXES = new Set([
  'OLDER', 'YOUNGER', 'YOUNG', 'OLD', 'LITTLE', 'TEENAGE', 'TEEN', 'ADULT', 'CHILD',
]);

// ═══════════════════════════════════════════════════════════════════════════════
// ENTITY ENRICHER
// ═══════════════════════════════════════════════════════════════════════════════

export class EntityEnricher {
  private grokClient: OpenAI | null = null;
  private scriptTokens: string[] = [];
  private tokenCharOffsets: number[] = [];

  constructor(private apiKey?: string) {}

  private getGrokClient(): OpenAI {
    // Lite path: DeepSeek V4 Flash (legacy method name retained)
    if (!this.grokClient) {
      this.grokClient = createLiteClient(this.apiKey ?? getLiteApiKey());
    }
    return this.grokClient;
  }

  // ─── STAGE 1: EXTRACT — pure TS entity + evidence extraction ──────────────

  /**
   * Extract entities with 20-token evidence blocks from script text.
   * Pure TypeScript — no LLM call. Requires pre-parsed scenes.
   */
  extractEntities(scriptText: string, scenes: SceneFrame[]): Record<string, EntityProfile> {
    const entities: Record<string, EntityProfile> = {};

    // Detect actor hints from header
    const actorMap = this.detectActors(scriptText);

    // Pre-tokenize the full script for 20-token context windows
    this.scriptTokens = scriptText.split(/\s+/).filter(Boolean);
    this.tokenCharOffsets = [];
    let pos = 0;
    for (const tok of this.scriptTokens) {
      const idx = scriptText.indexOf(tok, pos);
      this.tokenCharOffsets.push(idx);
      pos = idx + tok.length;
    }

    // Collect all character names across scenes
    const allChars = new Set<string>();
    const allLocations = new Set<string>();
    const charScenes: Record<string, number[]> = {};
    const locScenes: Record<string, number[]> = {};
    const cooccurrence: Record<string, Record<string, number>> = {};

    for (const scene of scenes) {
      for (const char of scene.characters_present) {
        if (!NOISE_NAMES.has(char) && char.length >= 2) {
          allChars.add(char);
          if (!charScenes[char]) charScenes[char] = [];
          charScenes[char].push(scene.scene_number);
        }
      }
      if (scene.location) {
        allLocations.add(scene.location);
        if (!locScenes[scene.location]) locScenes[scene.location] = [];
        locScenes[scene.location].push(scene.scene_number);
      }

      // Build co-occurrence
      const charsInScene = scene.characters_present.filter(c => !NOISE_NAMES.has(c));
      for (let i = 0; i < charsInScene.length; i++) {
        for (let j = i + 1; j < charsInScene.length; j++) {
          const c1 = charsInScene[i];
          const c2 = charsInScene[j];
          if (!cooccurrence[c1]) cooccurrence[c1] = {};
          if (!cooccurrence[c2]) cooccurrence[c2] = {};
          cooccurrence[c1][c2] = (cooccurrence[c1][c2] || 0) + 1;
          cooccurrence[c2][c1] = (cooccurrence[c2][c1] || 0) + 1;
        }
      }
    }

    // Merge compound character names (OLDER EARL -> EARL)
    const mergedVariants: Record<string, string[]> = {};
    const charsToRemove = new Set<string>();

    for (const char of allChars) {
      const parts = char.split(' ');
      if (parts.length >= 2 && AGE_VARIANT_PREFIXES.has(parts[0])) {
        const baseName = parts.slice(1).join(' ');
        if (allChars.has(baseName)) {
          if (!mergedVariants[baseName]) mergedVariants[baseName] = [];
          mergedVariants[baseName].push(char);
          charsToRemove.add(char);
          if (!charScenes[baseName]) charScenes[baseName] = [];
          charScenes[baseName].push(...(charScenes[char] || []));
          for (const [coChar, count] of Object.entries(cooccurrence[char] || {})) {
            if (!cooccurrence[baseName]) cooccurrence[baseName] = {};
            if (!cooccurrence[coChar]) cooccurrence[coChar] = {};
            cooccurrence[baseName][coChar] = (cooccurrence[baseName][coChar] || 0) + count;
            cooccurrence[coChar][baseName] = (cooccurrence[coChar][baseName] || 0) + count;
          }
        }
      }
    }
    for (const r of charsToRemove) allChars.delete(r);

    // Reclassify non-characters
    const nonChars = new Set<string>();
    const lowerText = scriptText.toLowerCase();
    for (const char of allChars) {
      if (this.isNonCharacter(char, lowerText)) {
        nonChars.add(char);
      }
    }
    for (const nc of nonChars) allChars.delete(nc);

    // Build character profiles with evidence
    for (const char of allChars) {
      let mentions = this.collectMentions(char, scriptText, scenes);
      for (const variant of mergedVariants[char] || []) {
        mentions.push(...this.collectMentions(variant, scriptText, scenes));
      }
      // Deduplicate by offset
      const seenOffsets = new Set<number>();
      const deduped: Mention[] = [];
      for (const m of mentions) {
        if (!seenOffsets.has(m.offset)) {
          deduped.push(m);
          seenOffsets.add(m.offset);
        }
      }
      mentions = deduped.sort((a, b) => a.offset - b.offset);

      const actor = actorMap[char.toUpperCase()] || actorMap[char] || '';
      const lowConf = mentions.length <= 1;

      entities[char] = {
        name: char,
        entityType: 'character',
        mentions,
        relations: { ...(cooccurrence[char] || {}) },
        sceneIds: [...new Set(charScenes[char] || [])].sort((a, b) => a - b),
        actorHint: actor,
        ageVariants: mergedVariants[char] || [],
        lowConfidence: lowConf,
      };
    }

    // Build non-character entities as props
    for (const nc of nonChars) {
      const mentions = this.collectMentions(nc, scriptText, scenes);
      entities[nc] = {
        name: nc,
        entityType: 'prop',
        mentions,
        relations: {},
        sceneIds: [...new Set(charScenes[nc] || [])].sort((a, b) => a - b),
        actorHint: '',
        ageVariants: [],
        lowConfidence: false,
      };
    }

    // Build location profiles
    for (const loc of allLocations) {
      const mentions = this.collectLocationMentions(loc, scriptText, scenes);
      entities[loc] = {
        name: loc,
        entityType: 'location',
        mentions,
        relations: {},
        sceneIds: locScenes[loc] || [],
        actorHint: '',
        ageVariants: [],
        lowConfidence: false,
      };
    }

    return entities;
  }

  private isNonCharacter(name: string, lowerText: string): boolean {
    if (name !== name.toUpperCase()) return false;
    const lowerName = name.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    for (const kw of NON_CHARACTER_KEYWORDS) {
      const pattern1 = new RegExp(`\\b${lowerName}\\b\\s+${kw}|${kw}\\s+\\b${lowerName}\\b`);
      if (pattern1.test(lowerText)) return true;
      const pattern2 = new RegExp(`the\\s+${lowerName}\\s+${kw}`);
      if (pattern2.test(lowerText)) return true;
    }
    return false;
  }

  private detectActors(text: string): Record<string, string> {
    const actors: Record<string, string> = {};
    const header = text.slice(0, 500);

    const starringMatch = header.match(/STARRING\s+(.+?)\s+as\s+([\w\s]+?)(?:\n|$)/i);
    if (starringMatch) {
      const actorName = starringMatch[1].trim();
      const charFull = starringMatch[2].trim();
      actors[charFull.toUpperCase()] = actorName;
      for (const word of charFull.split(/\s+/)) {
        actors[word.toUpperCase()] = actorName;
      }
    }

    const castPattern = /(\w+)\s*\((\w+)\)/g;
    let m: RegExpExecArray | null;
    while ((m = castPattern.exec(text)) !== null) {
      const char = m[1].trim().toUpperCase();
      const actorHint = m[2].trim();
      const skipParens = new Set(["V.O.", "O.S.", "CONT'D", "VO", "OS", "CONT"]);
      if (!skipParens.has(actorHint.toUpperCase())) {
        if ((char in actors && (actors[char] || '').toUpperCase().includes(actorHint.toUpperCase()))) {
          // already matched
        } else if (!(char in actors) && actorHint.length > 2) {
          actors[char] = actorHint;
        }
      }
    }

    return actors;
  }

  private collectMentions(
    name: string,
    text: string,
    scenes: SceneFrame[],
    tokenWindow = 20,
  ): Mention[] {
    const mentions: Mention[] = [];
    const lowerText = text.toLowerCase();
    const lowerName = name.toLowerCase();
    const nameTokenCount = lowerName.split(/\s+/).length;
    let pos = 0;

    while (pos < lowerText.length) {
      const idx = lowerText.indexOf(lowerName, pos);
      if (idx === -1) break;

      const tokIdx = this.charOffsetToTokenIdx(idx);
      const startTok = Math.max(0, tokIdx - tokenWindow);
      const endTok = Math.min(this.scriptTokens.length, tokIdx + nameTokenCount + tokenWindow);

      const before = this.scriptTokens.slice(startTok, tokIdx);
      const entityToks = this.scriptTokens.slice(tokIdx, tokIdx + nameTokenCount);
      const after = this.scriptTokens.slice(tokIdx + nameTokenCount, endTok);
      const block = `${before.join(' ')} [${entityToks.join(' ')}] ${after.join(' ')}`.trim();

      let sceneNum = 0;
      for (const scene of scenes) {
        if (scene.offset <= idx) sceneNum = scene.scene_number;
      }

      mentions.push({ text: block, sceneNumber: sceneNum, offset: idx });
      pos = idx + name.length;
    }

    return mentions;
  }

  private charOffsetToTokenIdx(charOffset: number): number {
    const offsets = this.tokenCharOffsets;
    let lo = 0;
    let hi = offsets.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (offsets[mid] < charOffset) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  private collectLocationMentions(
    location: string,
    text: string,
    scenes: SceneFrame[],
    tokenWindow = 20,
  ): Mention[] {
    const mentions: Mention[] = [];
    const searchTerms = location
      .split(/\s+/)
      .filter(w => w.length > 3 && !NOISE_NAMES.has(w.toUpperCase()))
      .slice(0, 2);

    if (searchTerms.length === 0) searchTerms.push(location);

    const lowerText = text.toLowerCase();
    const seenOffsets = new Set<number>();

    for (const term of searchTerms) {
      const lowerTerm = term.toLowerCase();
      const termTokenCount = term.split(/\s+/).length;
      let pos = 0;

      while (pos < lowerText.length) {
        const idx = lowerText.indexOf(lowerTerm, pos);
        if (idx === -1) break;
        if (seenOffsets.has(idx)) {
          pos = idx + term.length;
          continue;
        }
        seenOffsets.add(idx);

        const tokIdx = this.charOffsetToTokenIdx(idx);
        const startTok = Math.max(0, tokIdx - tokenWindow);
        const endTok = Math.min(this.scriptTokens.length, tokIdx + termTokenCount + tokenWindow);

        const before = this.scriptTokens.slice(startTok, tokIdx);
        const entityToks = this.scriptTokens.slice(tokIdx, tokIdx + termTokenCount);
        const after = this.scriptTokens.slice(tokIdx + termTokenCount, endTok);
        const block = `${before.join(' ')} [${entityToks.join(' ')}] ${after.join(' ')}`.trim();

        let sceneNum = 0;
        for (const scene of scenes) {
          if (scene.offset <= idx) sceneNum = scene.scene_number;
        }

        mentions.push({ text: block, sceneNumber: sceneNum, offset: idx });
        pos = idx + term.length;
      }
    }

    return mentions;
  }

  private extractEntityContext(name: string, text: string, maxChars = 4000): string {
    if (!text || !name) return text?.slice(0, maxChars) ?? '';

    const paragraphs = text.split('\n\n');
    const nameLower = name.toLowerCase();
    const nameParts = name.split(/\s+/).filter(p => p.length > 2);

    const relevant: string[] = [];
    for (const para of paragraphs) {
      const paraLower = para.toLowerCase();
      if (paraLower.includes(nameLower) || nameParts.some(p => paraLower.includes(p.toLowerCase()))) {
        relevant.push(para.trim());
      }
    }

    if (relevant.length > 0) {
      const context = relevant.join('\n\n');
      return context.length > maxChars ? context.slice(0, maxChars) + '...' : context;
    }

    return text.length > maxChars ? text.slice(0, maxChars) : text;
  }

  // ─── STAGE 2: SYNTHESIZE — Grok API world context + structured fields ─────

  /**
   * Generate world context from the full script.
   * Sends first 6000 chars to Grok to extract era, culture, clothing norms, etc.
   */
  async buildWorldContext(scriptText: string): Promise<WorldContext> {
    const client = this.getGrokClient();
    const contextLimit = Math.min(scriptText.length, 6000);

    const prompt =
      'You are a world-building expert analyzing a screenplay. ' +
      'Extract these world parameters from the script text below:\n\n' +
      '- era: time period and decade (e.g., "1970s Los Angeles")\n' +
      '- culture: cultural milieu, social class, subculture (e.g., "Hollywood music scene")\n' +
      '- clothing_norms: what people in this world typically wear (e.g., "70s rock fashion, suits, leather")\n' +
      '- architecture_style: dominant building styles and interiors\n' +
      '- color_palette: dominant visual colors of this world\n' +
      '- lighting_style: natural lighting conditions, time of day tendencies\n' +
      '- mood: overall emotional tone\n' +
      '- technology_level: technology era label (e.g., "pre-industrial", "modern", "near-future", "post-apocalyptic")\n' +
      '- technology_items: key technological artifacts present (e.g., "pulse rifles, hover transports, neural interfaces")\n' +
      '- infrastructure: prose describing built environment and infrastructure tech\n' +
      '- biome: dominant natural biome (e.g., "temperate_forest", "arid_desert", "tropical", "tundra", "urban")\n' +
      '- climate: climate descriptor (e.g., "wet", "dry", "cold", "temperate", "extreme")\n' +
      '- flora_desc: notable plant life and natural environment description\n' +
      '- natural_mood: environmental mood (e.g., "lush", "barren", "overgrown", "pristine", "blighted")\n\n' +
      'Return as JSON with these exact keys, each value 30-50 words. ' +
      'Return ONLY valid JSON, no markdown fences.\n\n' +
      `SCRIPT:\n${scriptText.slice(0, contextLimit)}`;

    try {
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 1200,
      });

      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      // Strip markdown fences if present
      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }
      return JSON.parse(raw) as WorldContext;
    } catch (e) {
      console.warn(`[WARN] World context generation failed: ${e}`);
      return {
        era: 'unknown',
        culture: 'unknown',
        clothing_norms: 'unknown',
        architecture_style: 'unknown',
        color_palette: 'unknown',
        lighting_style: 'unknown',
        mood: 'unknown',
      };
    }
  }

  private buildXmlWorldContext(worldContext: WorldContext): string {
    const lines = ['<world_context>'];
    for (const [key, value] of Object.entries(worldContext)) {
      if (value && value !== 'unknown') {
        lines.push(`  <${key}>${value}</${key}>`);
      }
    }
    lines.push('</world_context>');
    return lines.join('\n');
  }

  /**
   * Generate structured visual fields per entity via Grok API,
   * grounded in world context. Low-evidence entities get INFERRED
   * descriptions from world context instead of rejections.
   */
  async synthesizeFields(
    entities: Record<string, EntityProfile>,
    worldContext: WorldContext,
    scriptText: string,
    scenes?: SceneFrame[],
  ): Promise<Record<string, Record<string, string>>> {
    const fields: Record<string, Record<string, string>> = {};
    const worldXml = this.buildXmlWorldContext(worldContext);

    // Pre-collect dialogue lines per character from scenes
    const charDialogue: Record<string, string[]> = {};
    if (scenes) {
      for (const scene of scenes) {
        for (const dl of scene.dialogue_lines) {
          const speaker = dl.character.toUpperCase();
          if (!charDialogue[speaker]) charDialogue[speaker] = [];
          charDialogue[speaker].push(dl.text);
        }
      }
    }

    // Parallelize Grok calls — all confirmed entities at once
    const MAX_CONCURRENT = 20;
    const entityEntries = Object.entries(entities);

    // Process in batches of MAX_CONCURRENT
    for (let i = 0; i < entityEntries.length; i += MAX_CONCURRENT) {
      const batch = entityEntries.slice(i, i + MAX_CONCURRENT);
      const results = await Promise.all(
        batch.map(async ([name, profile]) => {
          const evidenceBlocks = [...new Set(profile.mentions.map(m => m.text))].slice(0, 15);
          const evidenceStr = evidenceBlocks.length > 0
            ? evidenceBlocks.join('\n---\n')
            : '(no direct evidence)';

          const entityCtx = grabEntityContext(scriptText, name, profile.ageVariants || []);
          const evidenceBlock = entityCtx.evidenceBlock;

          let result: Record<string, string> = {};
          if (profile.entityType === 'prop') {
            result = await this.synthesizePropFields(name, profile, evidenceStr, evidenceBlock, worldXml);
          } else if (profile.entityType === 'character') {
            const dialogueLines = charDialogue[name.toUpperCase()]?.slice(0, 5) || [];
            result = await this.synthesizeCharacterFields(name, profile, evidenceStr, evidenceBlock, worldXml, dialogueLines);
          } else if (profile.entityType === 'location' || (profile.entityType as string) === 'world') {
            result = await this.synthesizeLocationFields(name, profile, evidenceStr, evidenceBlock, worldXml);
          } else if (profile.entityType === 'faction') {
            result = await this.synthesizeFactionFields(name, profile, evidenceStr, evidenceBlock, worldXml);
          } else {
            // Unknown entity type — fall back to location-style enrichment
            result = await this.synthesizeLocationFields(name, profile, evidenceStr, evidenceBlock, worldXml);
          }
          return [name, result] as const;
        }),
      );
      for (const [name, result] of results) {
        // Cap each field at ~150 tokens (~600 chars) for initial pass
        const capped: Record<string, string> = {};
        for (const [k, v] of Object.entries(result)) {
          capped[k] = typeof v === 'string' && v.length > 600 ? v.slice(0, 600) : v;
        }
        fields[name] = capped;
      }
    }

    return fields;
  }

  private async synthesizeCharacterFields(
    name: string,
    profile: EntityProfile,
    evidenceStr: string,
    evidenceBlock: string,
    worldXml: string,
    dialogueLines: string[] = [],
  ): Promise<Record<string, string>> {
    const client = this.getGrokClient();

    let actorNote = '';
    let actorConstraint = '';
    if (profile.actorHint) {
      actorNote = ` (played by ${profile.actorHint})`;
      actorConstraint =
        `\nThe actor ${profile.actorHint} is cast — use this ONLY to infer ` +
        'basic physical type (approximate build, age range, ethnicity). ' +
        'Do NOT infer specific wardrobe, accessories, or hairstyle from the actor.';
    }

    let variantNote = '';
    if (profile.ageVariants.length > 0) {
      variantNote =
        `\nNote: this character also appears as ${profile.ageVariants.join(', ')} ` +
        '— same person at different ages.';
    }

    const inferenceRule =
      '\n\nCRITICAL: If direct description is limited, INFER appearance from the ' +
      'world context. A character in the specified era and culture would typically ' +
      'appear as... Use the world context to fill gaps. Every character MUST have ' +
      'a complete visual description. Do NOT say "insufficient evidence" — instead, ' +
      'infer from era, culture, and setting.';

    const prompt =
      `You are a character designer for cinematic pre-production.\n\n` +
      `${worldXml}\n\n` +
      `CHARACTER: ${name}${actorNote}\n` +
      `ROLE IN STORY: appears in scenes ${JSON.stringify(profile.sceneIds)}\n` +
      `${actorConstraint}${variantNote}${inferenceRule}\n\n` +
      `SCRIPT CONTEXT:\n${evidenceBlock}\n\n` +
      `EVIDENCE BLOCKS:\n${evidenceStr}\n\n` +
      (dialogueLines.length > 0
        ? `DIALOGUE SAMPLES:\n${dialogueLines.map((l, i) => `${i + 1}. "${l}"`).join('\n')}\n\n`
        : '') +
      `Generate these EXACT fields as JSON (no markdown fences):\n` +
      `- "body": ethnicity, age, gender, build, height, skin tone, ` +
      `distinguishing physical traits. MUST match world cultural context and era. (30-50 words)\n` +
      `- "head_face": face shape, eye details, nose, lips, jaw, hair color/length/style, ` +
      `facial hair, scars/marks. Features must be ethnically consistent. (30-50 words)\n` +
      `- "clothing": garment types, silhouettes, fabrics, colors, patterns, accessories. ` +
      `MUST match world clothing norms and era. (30-50 words)\n` +
      `- "posture": stance, movement style, body language, energy. (20-30 words)\n` +
      `- "faction_affiliation": name of the faction/organization/group this character ` +
      `belongs to, or "none" if independent. Just the faction name, nothing else.\n` +
      `- "summary": 2-3 sentence character overview focusing on appearance, personality, and demeanor — NOT their plot role. What makes them visually and behaviorally distinct. (30-50 words)\n` +
      `- "appearance": prose paragraph combining hair, build, skin, clothing into a unified visual description. (40-60 words)\n` +
      `- "psychology": personality traits, motivations, and inner conflicts. (30-50 words)\n` +
      `- "tendencies": behavioral patterns derived from scene dynamics, recurring props, and spatial habits. (30-50 words)\n` +
      `- "language": speech patterns based on dialogue lines and vocal style — formality, rhythm, register. (30-50 words)\n` +
      `- "voice_description": describe this character's speaking voice as a subject — age range, gender, pitch (high/mid/low), tone (warm/cold/gravelly/smooth/etc), accent if any, pace (fast/measured/slow), and vocal energy. Do NOT reference AI or synthesis. (20-40 words)\n\n` +
      `Return ONLY valid JSON with these 11 keys.`;

    try {
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 600,
      });
      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }
      return JSON.parse(raw);
    } catch (e) {
      return {
        body: `[Grok API error: ${e}]`,
        head_face: '',
        clothing: '',
        posture: '',
        summary: '',
        appearance: '',
        psychology: '',
        tendencies: '',
        language: '',
        voice_description: '',
      };
    }
  }

  private async synthesizeFactionFields(
    name: string,
    profile: EntityProfile,
    evidenceStr: string,
    evidenceBlock: string,
    worldXml: string,
  ): Promise<Record<string, string>> {
    const client = this.getGrokClient();

    const prompt =
      `You are a faction designer for cinematic pre-production.\n\n` +
      `${worldXml}\n\n` +
      `FACTION / ORGANIZATION: ${name}\n` +
      `APPEARS IN SCENES: ${JSON.stringify(profile.sceneIds)}\n\n` +
      `SCRIPT CONTEXT:\n${evidenceBlock}\n\n` +
      `EVIDENCE BLOCKS:\n${evidenceStr}\n\n` +
      `If direct description is limited, INFER from world context. ` +
      `A faction in this era and setting would typically look like...\n\n` +
      `Generate these EXACT fields as JSON (no markdown fences):\n` +
      `- "uniform": standard uniform/dress code — colors, materials, insignia placement, ` +
      `headwear, footwear, silhouette. MUST match world era and culture. (30-50 words)\n` +
      `- "insignia": visual symbols, badges, patches, markings, tattoos, ` +
      `flags that identify faction members. (20-35 words)\n` +
      `- "equipment": standard-issue gear, weapons, tools, devices ` +
      `carried by faction members. (20-35 words)\n` +
      `- "hierarchy_look": how rank is visually distinguished — ` +
      `officer vs enlisted differences in clothing, accessories, colors, decorations. (20-35 words)\n` +
      `- "color_scheme": faction's signature colors — primary, secondary, accent. (15-25 words)\n\n` +
      `Return ONLY valid JSON with these 5 keys.`;

    try {
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 500,
      });
      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }
      return JSON.parse(raw);
    } catch (e) {
      return {
        uniform: `[Grok API error: ${e}]`,
        insignia: '',
        equipment: '',
        hierarchy_look: '',
        color_scheme: '',
      };
    }
  }

  private async synthesizeLocationFields(
    name: string,
    profile: EntityProfile,
    evidenceStr: string,
    evidenceBlock: string,
    worldXml: string,
  ): Promise<Record<string, string>> {
    const client = this.getGrokClient();

    const prompt =
      `You are a production designer for cinematic pre-production.\n\n` +
      `${worldXml}\n\n` +
      `LOCATION: ${name}\n` +
      `APPEARS IN SCENES: ${JSON.stringify(profile.sceneIds)}\n\n` +
      `SCRIPT CONTEXT:\n${evidenceBlock}\n\n` +
      `EVIDENCE BLOCKS:\n${evidenceStr}\n\n` +
      `If direct description is limited, INFER from world context. ` +
      `A location in this era and setting would typically look like...\n\n` +
      `CRITICAL: Describe ONLY the physical environment. ` +
      `Do NOT mention any people, characters, figures, or human presence. ` +
      `Describe the EMPTY space as if photographed with no one in it.\n\n` +
      `Generate these EXACT fields as JSON (no markdown fences):\n` +
      `- "atmosphere": lighting, mood, sensory impression, sounds. NO people. (30-50 words)\n` +
      `- "architecture": building style, materials, key structures, era markers. NO people. (30-50 words)\n` +
      `- "props": furniture, objects, decorative elements that define the space. NO people. (20-35 words)\n\n` +
      `Return ONLY valid JSON with these 3 keys.`;

    try {
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 400,
      });
      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }
      return JSON.parse(raw);
    } catch (e) {
      return {
        atmosphere: `[Grok API error: ${e}]`,
        architecture: '',
        props: '',
      };
    }
  }

  private async synthesizePropFields(
    name: string,
    profile: EntityProfile,
    evidenceStr: string,
    evidenceBlock: string,
    worldXml: string,
  ): Promise<Record<string, string>> {
    const client = this.getGrokClient();

    const prompt =
      `You are a props master for cinematic pre-production.\n\n` +
      `${worldXml}\n\n` +
      `PROP/OBJECT: ${name}\n\n` +
      `SCRIPT CONTEXT:\n${evidenceBlock}\n\n` +
      `EVIDENCE BLOCKS:\n${evidenceStr}\n\n` +
      `If direct description is limited, INFER from world context. ` +
      `A prop in this era and setting would typically look like...\n\n` +
      `CRITICAL: Describe ONLY the object itself. ` +
      `Do NOT mention any people, characters, hands, or human interaction. ` +
      `Describe the ISOLATED object as if photographed on a neutral background.\n\n` +
      `Generate these EXACT fields as JSON (no markdown fences):\n` +
      `- "appearance": shape, size, color, distinguishing visual features. NO people. (30-50 words)\n` +
      `- "material": what it is made of — metal, wood, fabric, plastic, etc. NO people. (15-30 words)\n` +
      `- "function": what the object does or is used for, described physically. NO people. (15-30 words)\n\n` +
      `Return ONLY valid JSON with these 3 keys.`;

    try {
      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [{ role: 'user', content: prompt }],
        max_tokens: 400,
      });
      let raw = response.choices[0]?.message?.content?.trim() ?? '{}';
      if (raw.startsWith('```')) {
        raw = raw.replace(/^```(?:json)?\s*/, '').replace(/\s*```$/, '');
      }
      return JSON.parse(raw);
    } catch (e) {
      return {
        appearance: `[Grok API error: ${e}]`,
        material: '',
        function: '',
      };
    }
  }

  // ─── STAGE 3: MAP — pure TS field-to-glyph mapping ────────────────────────

  /**
   * Map structured fields to glyph chains using field-specific domain mapping.
   *
   * body -> Body glyphs (build, skin, posture)
   * head_face -> Hair glyphs (length, style) + Color (hair color)
   * clothing -> Clothing glyphs (style, fit, garment, fabric, accessory)
   * posture -> Action glyphs
   * atmosphere -> Mood + Lighting
   * architecture -> Environment + Material
   */
  mapFieldsToGlyphs(entityFields: Record<string, Record<string, string>>): Record<string, string[]> {
    const result: Record<string, string[]> = {};

    const BODY_TABLES: TwoStepTable[] = [
      { keywords: BUILD_KEYWORDS, glyphs: BUILD_GLYPH },
      { keywords: SKIN_KEYWORDS, glyphs: SKIN_GLYPH },
    ];
    const HEAD_FACE_TABLES: TwoStepTable[] = [
      { keywords: HAIR_LENGTH, glyphs: HAIR_LENGTH_GLYPH },
      { keywords: HAIR_STYLE, glyphs: HAIR_STYLE_GLYPH },
      { keywords: HAIR_COLOR, glyphs: HAIR_COLOR_GLYPH },
    ];
    const CLOTHING_TABLES: TwoStepTable[] = [
      { keywords: CLOTHING_KEYWORDS, glyphs: CLOTHING_GLYPH },
      { keywords: CLOTHING_STYLE, glyphs: CLOTHING_STYLE_GLYPH },
    ];

    for (const [name, fieldsDict] of Object.entries(entityFields)) {
      const glyphs: string[] = [];
      const seen = new Set<string>();

      const add = (glyph: string): void => {
        if (!seen.has(glyph)) {
          glyphs.push(glyph);
          seen.add(glyph);
        }
      };

      const scanTwoStep = (text: string, tables: TwoStepTable[]): void => {
        const lower = text.toLowerCase();
        for (const { keywords: keywordTable, glyphs: glyphTable } of tables) {
          for (const [keyword, canonical] of Object.entries(keywordTable)) {
            if (lower.includes(keyword) && canonical in glyphTable) {
              add(glyphTable[canonical]);
            }
          }
        }
      };

      const scanDirect = (text: string, ...tables: GlyphTable[]): void => {
        const lower = text.toLowerCase();
        for (const table of tables) {
          for (const [keyword, glyph] of Object.entries(table)) {
            if (lower.includes(keyword)) {
              add(glyph);
            }
          }
        }
      };

      // Map body field -> Body domain glyphs
      const bodyText = fieldsDict.body || '';
      if (bodyText) {
        scanTwoStep(bodyText, BODY_TABLES);
        scanDirect(bodyText, POSTURE_GLYPH);
      }

      // Map head_face field -> Hair + Color domain glyphs
      const headText = fieldsDict.head_face || '';
      if (headText) {
        scanTwoStep(headText, HEAD_FACE_TABLES);
        scanDirect(headText, COLOR_GLYPH);
      }

      // Map clothing field -> Clothing domain glyphs (all subtables)
      const clothingText = fieldsDict.clothing || '';
      if (clothingText) {
        scanTwoStep(clothingText, CLOTHING_TABLES);
        scanDirect(
          clothingText,
          CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH,
          CLOTHING_FABRIC_GLYPH, CLOTHING_LOWER_GLYPH,
          CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
          CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH,
          MATERIAL_MAP,
        );
      }

      // Map posture field -> Action glyphs
      const postureText = fieldsDict.posture || '';
      if (postureText) {
        scanDirect(postureText, ACTION_KEYWORDS, POSTURE_GLYPH);
        scanDirect(postureText, DYNAMICS_KEYWORDS, DY_EMOTION_KEYWORDS);
      }

      // Map atmosphere field -> Mood + Lighting glyphs (locations)
      const atmoText = fieldsDict.atmosphere || '';
      if (atmoText) {
        scanDirect(atmoText, MOOD_GLYPH, LIGHTING_KEYWORD_MAP, COLOR_GLYPH);
      }

      // Map architecture field -> Environment + Material glyphs (locations)
      const archText = fieldsDict.architecture || '';
      if (archText) {
        scanDirect(archText, ENV_GLYPH, MATERIAL_MAP, ERA_GLYPH);
      }

      // Map props field -> Prop glyphs (locations)
      const propsText = fieldsDict.props || '';
      if (propsText) {
        const lowerProps = propsText.toLowerCase();
        for (const [keyword, canonical] of Object.entries(PROP_KEYWORDS)) {
          if (lowerProps.includes(keyword) && canonical in PROP_GLYPH) {
            add(PROP_GLYPH[canonical]);
          }
        }
        scanDirect(propsText, PROP_GLYPH);
      }

      // Map prop entity fields -> Material + Color + Prop glyphs
      const appearanceText = fieldsDict.appearance || '';
      if (appearanceText) {
        scanDirect(appearanceText, COLOR_GLYPH, MATERIAL_MAP, PROP_GLYPH);
      }
      const materialText = fieldsDict.material || '';
      if (materialText) {
        scanDirect(materialText, MATERIAL_MAP, COLOR_GLYPH);
      }

      // Map faction uniform field -> Clothing domain glyphs
      const uniformText = fieldsDict.uniform || '';
      if (uniformText) {
        scanTwoStep(uniformText, CLOTHING_TABLES);
        scanDirect(
          uniformText,
          CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH,
          CLOTHING_FABRIC_GLYPH, CLOTHING_LOWER_GLYPH,
          CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
          CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH,
          MATERIAL_MAP, COLOR_GLYPH,
        );
      }

      // Map faction insignia field -> Accessory + Color glyphs
      const insigniaText = fieldsDict.insignia || '';
      if (insigniaText) {
        scanDirect(insigniaText, CLOTHING_ACCESSORY_GLYPH, COLOR_GLYPH);
      }

      // Map faction equipment field -> Prop domain glyphs
      const equipmentText = fieldsDict.equipment || '';
      if (equipmentText) {
        const lowerEquip = equipmentText.toLowerCase();
        for (const [keyword, canonical] of Object.entries(PROP_KEYWORDS)) {
          if (lowerEquip.includes(keyword) && canonical in PROP_GLYPH) {
            add(PROP_GLYPH[canonical]);
          }
        }
        scanDirect(equipmentText, PROP_GLYPH);
      }

      // Map faction color_scheme -> Color glyphs
      const colorSchemeText = fieldsDict.color_scheme || '';
      if (colorSchemeText) {
        scanDirect(colorSchemeText, COLOR_GLYPH);
      }

      // Map faction hierarchy_look -> Clothing + Accessory glyphs
      const hierarchyText = fieldsDict.hierarchy_look || '';
      if (hierarchyText) {
        scanTwoStep(hierarchyText, CLOTHING_TABLES);
        scanDirect(hierarchyText, CLOTHING_ACCESSORY_GLYPH, COLOR_GLYPH);
      }

      // Also scan any summary field
      const summaryText = fieldsDict.summary || '';
      if (summaryText) {
        scanDirect(summaryText, MOOD_GLYPH, ERA_GLYPH);
      }

      result[name] = glyphs;
    }

    return result;
  }

  /**
   * Like mapFieldsToGlyphs but returns [glyph, sourceField] tuples
   * for DB storage with field provenance.
   */
  mapGlyphsWithSourceFields(
    entityFields: Record<string, Record<string, string>>,
  ): Record<string, Array<[string, string]>> {
    const BODY_TABLES: TwoStepTable[] = [
      { keywords: BUILD_KEYWORDS, glyphs: BUILD_GLYPH },
      { keywords: SKIN_KEYWORDS, glyphs: SKIN_GLYPH },
    ];
    const HEAD_FACE_TABLES: TwoStepTable[] = [
      { keywords: HAIR_LENGTH, glyphs: HAIR_LENGTH_GLYPH },
      { keywords: HAIR_STYLE, glyphs: HAIR_STYLE_GLYPH },
      { keywords: HAIR_COLOR, glyphs: HAIR_COLOR_GLYPH },
    ];
    const CLOTHING_TABLES: TwoStepTable[] = [
      { keywords: CLOTHING_KEYWORDS, glyphs: CLOTHING_GLYPH },
      { keywords: CLOTHING_STYLE, glyphs: CLOTHING_STYLE_GLYPH },
    ];

    const result: Record<string, Array<[string, string]>> = {};

    for (const [name, fieldsDict] of Object.entries(entityFields)) {
      const glyphs: Array<[string, string]> = [];
      const seen = new Set<string>();

      const add = (glyph: string, source: string): void => {
        if (!seen.has(glyph)) {
          glyphs.push([glyph, source]);
          seen.add(glyph);
        }
      };

      const scanTwoStep = (text: string, tables: TwoStepTable[], source: string): void => {
        const lower = text.toLowerCase();
        for (const { keywords: keywordTable, glyphs: glyphTable } of tables) {
          for (const [keyword, canonical] of Object.entries(keywordTable)) {
            if (lower.includes(keyword) && canonical in glyphTable) {
              add(glyphTable[canonical], source);
            }
          }
        }
      };

      const scanDirect = (text: string, source: string, ...tables: GlyphTable[]): void => {
        const lower = text.toLowerCase();
        for (const table of tables) {
          for (const [keyword, glyph] of Object.entries(table)) {
            if (lower.includes(keyword)) {
              add(glyph, source);
            }
          }
        }
      };

      const bodyText = fieldsDict.body || '';
      if (bodyText) {
        scanTwoStep(bodyText, BODY_TABLES, 'body');
        scanDirect(bodyText, 'body', POSTURE_GLYPH);
      }

      const headText = fieldsDict.head_face || '';
      if (headText) {
        scanTwoStep(headText, HEAD_FACE_TABLES, 'head_face');
        scanDirect(headText, 'head_face', COLOR_GLYPH);
      }

      const clothingText = fieldsDict.clothing || '';
      if (clothingText) {
        scanTwoStep(clothingText, CLOTHING_TABLES, 'clothing');
        scanDirect(
          clothingText, 'clothing',
          CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH,
          CLOTHING_FABRIC_GLYPH, CLOTHING_LOWER_GLYPH,
          CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
          CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH,
          MATERIAL_MAP,
        );
      }

      const postureText = fieldsDict.posture || '';
      if (postureText) {
        scanDirect(postureText, 'posture', ACTION_KEYWORDS, POSTURE_GLYPH);
        scanDirect(postureText, 'posture', DYNAMICS_KEYWORDS, DY_EMOTION_KEYWORDS);
      }

      const atmoText = fieldsDict.atmosphere || '';
      if (atmoText) {
        scanDirect(atmoText, 'atmosphere', MOOD_GLYPH, LIGHTING_KEYWORD_MAP, COLOR_GLYPH);
      }

      const archText = fieldsDict.architecture || '';
      if (archText) {
        scanDirect(archText, 'architecture', ENV_GLYPH, MATERIAL_MAP, ERA_GLYPH);
      }

      const propsText = fieldsDict.props || '';
      if (propsText) {
        const lowerProps = propsText.toLowerCase();
        for (const [keyword, canonical] of Object.entries(PROP_KEYWORDS)) {
          if (lowerProps.includes(keyword) && canonical in PROP_GLYPH) {
            add(PROP_GLYPH[canonical], 'props');
          }
        }
        scanDirect(propsText, 'props', PROP_GLYPH);
      }

      const uniformText = fieldsDict.uniform || '';
      if (uniformText) {
        scanTwoStep(uniformText, CLOTHING_TABLES, 'uniform');
        scanDirect(
          uniformText, 'uniform',
          CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH,
          CLOTHING_FABRIC_GLYPH, CLOTHING_LOWER_GLYPH,
          CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
          CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH,
          MATERIAL_MAP, COLOR_GLYPH,
        );
      }

      const insigniaText = fieldsDict.insignia || '';
      if (insigniaText) {
        scanDirect(insigniaText, 'insignia', CLOTHING_ACCESSORY_GLYPH, COLOR_GLYPH);
      }

      const equipmentText = fieldsDict.equipment || '';
      if (equipmentText) {
        const lowerEquip = equipmentText.toLowerCase();
        for (const [keyword, canonical] of Object.entries(PROP_KEYWORDS)) {
          if (lowerEquip.includes(keyword) && canonical in PROP_GLYPH) {
            add(PROP_GLYPH[canonical], 'equipment');
          }
        }
        scanDirect(equipmentText, 'equipment', PROP_GLYPH);
      }

      const colorSchemeText = fieldsDict.color_scheme || '';
      if (colorSchemeText) {
        scanDirect(colorSchemeText, 'color_scheme', COLOR_GLYPH);
      }

      const hierarchyText = fieldsDict.hierarchy_look || '';
      if (hierarchyText) {
        scanTwoStep(hierarchyText, CLOTHING_TABLES, 'hierarchy_look');
        scanDirect(hierarchyText, 'hierarchy_look', CLOTHING_ACCESSORY_GLYPH, COLOR_GLYPH);
      }

      const summaryText = fieldsDict.summary || '';
      if (summaryText) {
        scanDirect(summaryText, 'summary', MOOD_GLYPH, ERA_GLYPH);
      }

      result[name] = glyphs;
    }

    return result;
  }

  // ─── FULL PIPELINE ────────────────────────────────────────────────────────

  /**
   * Full enrichment pipeline:
   * 1. Extract entities + evidence (pure TS)
   * 2. Build world context (Grok)
   * 3. Synthesize structured fields per entity (Grok)
   * 4. Map structured fields to glyphs (pure TS)
   * 5. Return EnrichedEntity objects
   */
  async enrich(
    scriptText: string,
    scenes: SceneFrame[],
  ): Promise<Record<string, EnrichedEntity>> {
    // Stage 1: Extract entities + evidence
    const entities = this.extractEntities(scriptText, scenes);
    console.log(`[EXTRACT] ${Object.keys(entities).length} entities found`);

    // Stage 2: Build world context + synthesize structured fields
    const worldContext = await this.buildWorldContext(scriptText);
    const structuredFields = await this.synthesizeFields(entities, worldContext, scriptText, scenes);

    // Stage 3: Map fields to glyphs
    const glyphChains = this.mapFieldsToGlyphs(structuredFields);

    // Assemble final output
    const result: Record<string, EnrichedEntity> = {};
    for (const [name, profile] of Object.entries(entities)) {
      const chain = glyphChains[name] || [];
      result[name] = {
        name,
        entityType: profile.entityType,
        rawEvidence: profile.mentions.map(m => m.text),
        structuredFields: structuredFields[name] || {},
        glyphChain: chain,
        glyphPromptFragment: chain.join(' \u2227 '),
        lowConfidence: profile.lowConfidence,
      };
    }

    return result;
  }

  // ═══════════════════════════════════════════════════════════════════════════════
  // WAVE-BASED ENRICHMENT (ported from Glyph Breadcrumb RAG profiler.ts)
  // ═══════════════════════════════════════════════════════════════════════════════
  //
  // Two-wave enrichment pattern:
  //   Wave 1 — foundational fields (role, race, age, personality, skills, speech_pattern)
  //   Wave 2 — derived fields (appearance, arc_start, arc_end) enriched by Wave 1 results
  //
  // Faction inheritance: characters with no explicit clothing/equipment who belong
  // to a faction inherit that faction's theme/visual identity.

  // ─── FieldPromptContext ────────────────────────────────────────────────────

  /**
   * Full context structure for wave-based field prompt generation.
   * Provides everything the LLM needs to generate a single profile field.
   */
  static buildFieldPromptContext(opts: {
    entityName: string;
    entityType: 'character' | 'location' | 'faction' | 'prop';
    fieldName: string;
    evidenceBlock: string;
    worldSummary: string;
    graphSignals: {
      pagerank?: number;
      community?: string;
      importance?: number;
      betweenness?: number;
    };
    temporal: {
      firstSegment?: string;
      presenceRatio?: number;
    };
    existingFields: Record<string, string>;
    relationships: Array<{ target: string; type: string; description?: string }>;
    aliases: string[];
  }): FieldPromptContext {
    return { ...opts };
  }

  // ─── Wave Field Definitions ───────────────────────────────────────────────

  private static readonly WAVE_FIELDS: Record<string, WaveFieldDef[]> = {
    character: [
      // Wave 1: Foundational
      { name: 'role', prompt: 'Narrative role?', rubric: '1-3 words. e.g., Protagonist, Antagonist, Mentor', wave: 1, maxTokens: 64 },
      { name: 'race', prompt: 'Race or ethnicity? Infer from context clues, setting, names, world.', rubric: 'Short phrase. e.g., "Caucasian", "East Asian", "Lyran alien".', wave: 1, maxTokens: 64 },
      { name: 'age', prompt: 'Age or life stage? Infer from role, relationships, dialogue style.', rubric: 'Short phrase. e.g., "late 20s", "elderly", "teen".', wave: 1, maxTokens: 64 },
      { name: 'personality', prompt: 'Core personality traits? Infer from dialogue, actions, relationships.', rubric: 'Comma-separated traits with brief context.', wave: 1, maxTokens: 128 },
      { name: 'skills', prompt: 'Demonstrated or implied abilities?', rubric: 'Comma-separated skills.', wave: 1, maxTokens: 128 },
      { name: 'speech_pattern', prompt: 'How do they talk? Infer from dialogue style, role, personality.', rubric: 'Description of speech style and register.', wave: 1, maxTokens: 128 },
      // Wave 2: Derived (enriched by Wave 1)
      { name: 'appearance', prompt: 'Key visual details? Infer from race, age, build, role, world setting.', rubric: 'Visual description informed by profiled traits.', wave: 2, maxTokens: 128 },
      { name: 'arc_start', prompt: 'Character state at story beginning? Infer from intro scenes, relationships.', rubric: 'Starting state description.', wave: 2, maxTokens: 128 },
      { name: 'arc_end', prompt: 'Character state at story end? Infer from climax, resolution, final scenes.', rubric: 'Ending state description.', wave: 2, maxTokens: 128 },
    ],
    location: [
      { name: 'type', prompt: 'Location type?', rubric: '1-3 words. e.g., City, Mansion, Cave', wave: 1, maxTokens: 64 },
      { name: 'visual', prompt: 'Key visual details?', rubric: 'Visual description of the space.', wave: 1, maxTokens: 128 },
      { name: 'atmosphere', prompt: 'Mood and atmosphere?', rubric: 'Atmosphere description.', wave: 1, maxTokens: 128 },
      { name: 'significance', prompt: 'Narrative function?', rubric: 'Narrative significance.', wave: 1, maxTokens: 128 },
    ],
    faction: [
      { name: 'type', prompt: 'Organization type?', rubric: '1-3 words. e.g., Criminal syndicate, Military order', wave: 1, maxTokens: 64 },
      { name: 'goals_public', prompt: 'Public-facing goal?', rubric: 'Public goals with context.', wave: 1, maxTokens: 128 },
      { name: 'goals_hidden', prompt: 'Hidden agenda or true motive?', rubric: 'Hidden motives.', wave: 1, maxTokens: 128 },
      { name: 'structure', prompt: 'How is it organized?', rubric: 'Organizational structure.', wave: 1, maxTokens: 128 },
    ],
    prop: [
      { name: 'type', prompt: 'Object type?', rubric: '1-3 words. e.g., Vehicle, Weapon, Suit', wave: 1, maxTokens: 64 },
      { name: 'description', prompt: 'Key features?', rubric: 'Description with detail.', wave: 1, maxTokens: 128 },
      { name: 'significance', prompt: 'Story function?', rubric: 'Narrative significance.', wave: 1, maxTokens: 128 },
    ],
  };

  // ─── Wave Prompt Builders ─────────────────────────────────────────────────

  private buildWaveSystemPrompt(
    context: FieldPromptContext,
    field: WaveFieldDef,
  ): string {
    const typeLabel: Record<string, string> = {
      character: 'a character',
      location: 'a location',
      faction: 'a faction/organization',
      prop: 'an object/prop',
    };

    return `You are a creative story analyst writing character profiles for a screenplay bible.

TASK: You are given structured evidence about ${typeLabel[context.entityType] ?? 'an entity'} — story excerpts, world details, graph analysis, and relationships. Synthesize it into prose that reads like a writer's character sheet.

RULES:
- Output ONLY the profile description. No labels, no preamble, no reasoning.
- Write in natural prose — concise but vivid.
- NEVER output "unknown", "not evident", "none", or "n/a". Always produce a value.
- If evidence is thin, INFER creatively from the world, genre, role, tone, and narrative logic.
- Do NOT reference graph scores, pagerank, community IDs, or technical metadata.

STYLE: ${field.rubric}`;
  }

  private buildWaveUserPrompt(
    context: FieldPromptContext,
    field: WaveFieldDef,
  ): string {
    const sections: string[] = [];

    // Entity identity
    sections.push('=== ENTITY ===');
    sections.push(`Name: ${context.entityName}`);
    sections.push(`Type: ${context.entityType}`);
    if (context.aliases.length > 0) {
      sections.push(`Aliases: ${context.aliases.join(', ')}`);
    }

    // World setting
    if (context.worldSummary && context.worldSummary.length > 0) {
      sections.push('\n=== WORLD SETTING ===');
      sections.push(context.worldSummary);
    }

    // Graph analysis
    const hasGraph = context.graphSignals.importance !== undefined;
    const hasTemporal = !!context.temporal.firstSegment;
    if (hasGraph || hasTemporal) {
      sections.push('\n=== GRAPH ANALYSIS ===');
      if (hasGraph) {
        const gParts: string[] = [];
        gParts.push(`Narrative importance: ${context.graphSignals.importance!.toFixed(2)}/1.00`);
        if (context.graphSignals.community) gParts.push(`Community cluster: ${context.graphSignals.community}`);
        if (context.graphSignals.betweenness && context.graphSignals.betweenness > 0.01) {
          gParts.push(`Bridge score: ${context.graphSignals.betweenness.toFixed(3)}`);
        }
        sections.push(gParts.join(' | '));
      }
      if (hasTemporal) {
        sections.push(`Timeline: first appears in ${context.temporal.firstSegment}, present for ${((context.temporal.presenceRatio ?? 0) * 100).toFixed(0)}% of story`);
      }
    }

    // Already profiled fields (wave 2 gets wave 1 results)
    const seeds = Object.entries(context.existingFields)
      .filter(([, v]) => v && v.length > 0 && v !== 'unknown')
      .slice(0, 7);
    if (seeds.length > 0) {
      sections.push('\n=== ALREADY PROFILED ===');
      for (const [k, v] of seeds) {
        sections.push(`${k}: ${v.slice(0, 80)}`);
      }
    }

    // Relationships
    if (context.relationships.length > 0) {
      sections.push('\n=== RELATIONSHIPS ===');
      for (const r of context.relationships.slice(0, 5)) {
        const desc = r.description ? ` — ${r.description.slice(0, 40)}` : '';
        sections.push(`- ${r.target} (${r.type}${desc})`);
      }
    }

    // Story evidence
    if (context.evidenceBlock && context.evidenceBlock.length > 0) {
      sections.push('\n=== STORY EVIDENCE ===');
      const trunc = context.evidenceBlock.length > 1200
        ? context.evidenceBlock.slice(0, 1200) + '\n[...]'
        : context.evidenceBlock;
      sections.push(trunc);
    }

    // The question
    sections.push('\n=== QUESTION ===');
    sections.push(`For ${context.entityName}: ${field.prompt}`);

    return sections.join('\n');
  }

  private cleanWaveFieldOutput(raw: string): string {
    let text = raw.trim();

    // Strip preamble patterns
    text = text.replace(/^(Based on (the )?evidence[,:]?\s*)/i, '');
    text = text.replace(/^(According to[^,]*[,:]?\s*)/i, '');
    text = text.replace(/^(The (character|location|faction|object|entity)\s+(is|has|appears)\s+)/i, '');
    text = text.replace(/^(Here (is|are)[^:]*:\s*)/i, '');
    text = text.replace(/^(Answer:\s*)/i, '');

    // Strip quotes
    if (text.startsWith('"') && text.endsWith('"')) text = text.slice(1, -1);
    if (text.startsWith("'") && text.endsWith("'")) text = text.slice(1, -1);

    // Strip markdown
    text = text.replace(/\*\*/g, '').replace(/\*/g, '');
    text = text.replace(/^#+\s*/, '');

    // First line only
    text = text.split('\n')[0].trim();

    // Remove trailing punctuation artifacts
    text = text.replace(/[,;:\s]+$/, '');

    // Replace "unknown" with empty
    if (/^(unknown|not evident|not described|none|n\/a)$/i.test(text)) {
      text = '';
    }

    return text;
  }

  // ─── Concurrency Pool ─────────────────────────────────────────────────────

  private async pool<T>(
    items: T[],
    fn: (item: T) => Promise<void>,
    concurrency: number,
  ): Promise<void> {
    let idx = 0;
    const workers = Array.from(
      { length: Math.min(concurrency, items.length) },
      async () => {
        while (idx < items.length) {
          const i = idx++;
          if (i < items.length) {
            await fn(items[i]);
          }
        }
      },
    );
    await Promise.all(workers);
  }

  // ─── enrichWaves() — Wave-Based Enrichment ───────────────────────────────

  /**
   * Wave-based enrichment pipeline (ported from Glyph Breadcrumb RAG).
   *
   * Wave 1: Foundational fields (role, race, age, personality, skills, speech_pattern)
   *         All fire concurrently for maximum speed.
   * Wave 2: Derived fields (appearance, arc_start, arc_end)
   *         Enriched by Wave 1 results injected into context.
   *
   * Faction inheritance: if a character has no explicit clothing/equipment
   * AND belongs to a faction, inherit the faction's theme/visual identity.
   *
   * @param scriptText - Raw script/source text
   * @param scenes - Pre-parsed scene frames
   * @param options - Configuration overrides
   * @returns Enriched entities with wave-generated fields
   */
  async enrichWaves(
    scriptText: string,
    scenes: SceneFrame[],
    options: WaveEnrichOptions = {},
  ): Promise<WaveEnrichResult> {
    const {
      temperature = 0.2,
      concurrency = 30,
      entityFilter,
      typeFilter,
    } = options;

    const startTime = Date.now();
    const client = this.getGrokClient();

    console.log(`\n${'='.repeat(60)}`);
    console.log('WAVE-BASED ENRICHMENT PIPELINE');
    console.log(`${'='.repeat(60)}\n`);

    // Stage 1: Extract entities + evidence (reuse existing method)
    const entityProfiles = this.extractEntities(scriptText, scenes);
    console.log(`[EXTRACT] ${Object.keys(entityProfiles).length} entities found`);

    // Build world context for prompt seeding
    const worldContext = await this.buildWorldContext(scriptText);
    const worldSummary = this.buildCompactWorldSummary(worldContext);

    // Filter entities if requested
    let entityEntries = Object.entries(entityProfiles);
    if (typeFilter && typeFilter.length > 0) {
      entityEntries = entityEntries.filter(([, p]) => typeFilter.includes(p.entityType as any));
    }
    if (entityFilter && entityFilter.length > 0) {
      const filterLower = entityFilter.map(n => n.toLowerCase());
      entityEntries = entityEntries.filter(([n]) => filterLower.includes(n.toLowerCase()));
    }

    // Sort by mention count descending (most important first)
    entityEntries.sort((a, b) => b[1].mentions.length - a[1].mentions.length);

    // Build faction lookup for inheritance
    const factionFields: Record<string, Record<string, string>> = {};

    // ─── Build work items split by wave ────────────────────────────────────

    interface WaveWorkItem {
      entityName: string;
      entityType: 'character' | 'location' | 'faction' | 'prop';
      field: WaveFieldDef;
      context: FieldPromptContext;
    }

    const wave1Items: WaveWorkItem[] = [];
    const wave2Items: WaveWorkItem[] = [];

    for (const [name, profile] of entityEntries) {
      const fields = EntityEnricher.WAVE_FIELDS[profile.entityType] ?? [];
      if (fields.length === 0) continue;

      const entityCtx = grabEntityContext(scriptText, name, profile.ageVariants || []);
      const evidenceBlock = entityCtx.evidenceBlock;

      const relationships: Array<{ target: string; type: string; description?: string }> = [];
      for (const [coName, count] of Object.entries(profile.relations)) {
        relationships.push({ target: coName, type: 'co-occurrence', description: `${count} shared scenes` });
      }

      for (const field of fields) {
        const context: FieldPromptContext = {
          entityName: name,
          entityType: profile.entityType as 'character' | 'location' | 'faction' | 'prop',
          fieldName: field.name,
          evidenceBlock,
          worldSummary,
          graphSignals: {},
          temporal: {},
          existingFields: {},
          relationships: relationships.slice(0, 5),
          aliases: profile.ageVariants || [],
        };

        const target = field.wave === 2 ? wave2Items : wave1Items;
        target.push({ entityName: name, entityType: profile.entityType as any, field, context });
      }
    }

    console.log(`  Wave 1: ${wave1Items.length} foundational fields`);
    console.log(`  Wave 2: ${wave2Items.length} derived fields`);
    console.log(`  Concurrency: ${concurrency}\n`);

    // ─── Result tracking ───────────────────────────────────────────────────

    const result: WaveEnrichResult = {
      entities: {},
      fieldsGenerated: 0,
      totalTokens: 0,
      errors: [],
      durationMs: 0,
    };

    const entityFieldResults = new Map<string, Record<string, string>>();

    // ─── Execute single field via Grok API ─────────────────────────────────

    const executeField = async (item: WaveWorkItem): Promise<string> => {
      const systemPrompt = this.buildWaveSystemPrompt(item.context, item.field);
      const userPrompt = this.buildWaveUserPrompt(item.context, item.field);

      const response = await client.chat.completions.create({
        model: getLiteModel(),
        messages: [
          { role: 'system', content: systemPrompt },
          { role: 'user', content: userPrompt },
        ],
        temperature,
        max_tokens: item.field.maxTokens,
      });

      const raw = response.choices[0]?.message?.content ?? '';
      result.totalTokens += (response.usage?.total_tokens ?? 0);

      let value = this.cleanWaveFieldOutput(raw);
      if (!value || value.length === 0) value = 'inferred: not determined';

      return value;
    };

    // ─── Wave 1: Foundational fields ──────────────────────────────────────

    if (wave1Items.length > 0) {
      console.log(`[Wave 1] ${wave1Items.length} fields (${concurrency} concurrent)...`);
      let w1done = 0;

      await this.pool(wave1Items, async (item) => {
        try {
          const value = await executeField(item);

          // Store result
          if (!entityFieldResults.has(item.entityName)) {
            entityFieldResults.set(item.entityName, {});
          }
          entityFieldResults.get(item.entityName)![item.field.name] = value;

          // Track faction fields for inheritance
          if (item.entityType === 'faction') {
            if (!factionFields[item.entityName]) factionFields[item.entityName] = {};
            factionFields[item.entityName][item.field.name] = value;
          }

          result.fieldsGenerated++;
        } catch (error) {
          const errMsg = error instanceof Error ? error.message : String(error);
          result.errors.push({ entity: item.entityName, field: item.field.name, error: errMsg });
        }

        w1done++;
        if (w1done % 20 === 0 || w1done === wave1Items.length) {
          console.log(`    ${w1done}/${wave1Items.length} done`);
        }
      }, concurrency);

      // Enrich wave 2 contexts with wave 1 results
      for (const item of wave2Items) {
        const w1 = entityFieldResults.get(item.entityName);
        if (w1) {
          for (const [k, v] of Object.entries(w1)) {
            item.context.existingFields[k] = v;
          }
        }
      }
    }

    // ─── Wave 2: Derived fields ───────────────────────────────────────────

    if (wave2Items.length > 0) {
      console.log(`\n[Wave 2] ${wave2Items.length} derived fields (enriched by wave 1)...`);
      let w2done = 0;

      await this.pool(wave2Items, async (item) => {
        try {
          const value = await executeField(item);

          if (!entityFieldResults.has(item.entityName)) {
            entityFieldResults.set(item.entityName, {});
          }
          entityFieldResults.get(item.entityName)![item.field.name] = value;

          result.fieldsGenerated++;
        } catch (error) {
          const errMsg = error instanceof Error ? error.message : String(error);
          result.errors.push({ entity: item.entityName, field: item.field.name, error: errMsg });
        }

        w2done++;
        if (w2done % 10 === 0 || w2done === wave2Items.length) {
          console.log(`    ${w2done}/${wave2Items.length} done`);
        }
      }, concurrency);
    }

    // ─── Faction Inheritance ──────────────────────────────────────────────
    // Characters with no explicit clothing/equipment who belong to a faction
    // inherit the faction's theme/visual identity.

    for (const [name, profile] of entityEntries) {
      if (profile.entityType !== 'character') continue;

      const fields = entityFieldResults.get(name) ?? {};
      const hasClothing = fields.appearance && !fields.appearance.includes('not determined');

      if (!hasClothing) {
        // Check if character has a faction_affiliation from synthesized fields
        const factionName = fields.faction_affiliation;
        if (factionName && factionName !== 'none' && factionFields[factionName]) {
          const fFields = factionFields[factionName];
          // Inherit faction visual identity into appearance
          const inheritedParts: string[] = [];
          if (fFields.type) inheritedParts.push(`Member of ${factionName} (${fFields.type})`);
          if (fFields.goals_public) inheritedParts.push(`aligned with: ${fFields.goals_public}`);

          if (inheritedParts.length > 0) {
            const inheritedNote = inheritedParts.join('. ');
            fields.appearance = fields.appearance
              ? `${fields.appearance}. ${inheritedNote}`
              : inheritedNote;
            entityFieldResults.set(name, fields);
          }
        }
      }
    }

    // ─── Assemble final enriched entities ────────────────────────────────

    for (const [name, profile] of entityEntries) {
      const fields = entityFieldResults.get(name) ?? {};
      const glyphChains = this.mapFieldsToGlyphs({ [name]: fields });
      const chain = glyphChains[name] || [];

      result.entities[name] = {
        name,
        entityType: profile.entityType,
        rawEvidence: profile.mentions.map(m => m.text),
        structuredFields: fields,
        glyphChain: chain,
        glyphPromptFragment: chain.join(' \u2227 '),
        lowConfidence: profile.lowConfidence,
      };
    }

    // ─── Summary ─────────────────────────────────────────────────────────

    result.durationMs = Date.now() - startTime;

    console.log(`\n${'='.repeat(60)}`);
    console.log('WAVE ENRICHMENT COMPLETE');
    console.log(`  Entities: ${Object.keys(result.entities).length}`);
    console.log(`  Fields generated: ${result.fieldsGenerated}`);
    console.log(`  Tokens: ${result.totalTokens}`);
    console.log(`  Duration: ${(result.durationMs / 1000).toFixed(1)}s`);
    if (result.errors.length > 0) {
      console.log(`  Errors: ${result.errors.length}`);
      for (const e of result.errors.slice(0, 5)) {
        console.log(`    ${e.entity}.${e.field}: ${e.error}`);
      }
    }
    console.log(`${'='.repeat(60)}\n`);

    return result;
  }

  // ─── Helper: compact world summary for prompt seeding ─────────────────

  private buildCompactWorldSummary(wc: WorldContext): string {
    const parts: string[] = [];
    if (wc.era && wc.era !== 'unknown') parts.push(`era: ${wc.era}`);
    if (wc.culture && wc.culture !== 'unknown') parts.push(`culture: ${wc.culture}`);
    if (wc.mood && wc.mood !== 'unknown') parts.push(`mood: ${wc.mood}`);
    if (wc.technology_level && wc.technology_level !== 'unknown') parts.push(`tech: ${wc.technology_level}`);
    if (wc.climate && wc.climate !== 'unknown') parts.push(`climate: ${wc.climate}`);

    let summary = parts.join(' | ');
    if (summary.length > 200) {
      summary = summary.slice(0, 200);
      const lastPipe = summary.lastIndexOf(' | ');
      if (lastPipe > 100) summary = summary.slice(0, lastPipe);
    }
    return summary;
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// Wave Enrichment Types
// ═══════════════════════════════════════════════════════════════════════════════

export interface FieldPromptContext {
  entityName: string;
  entityType: 'character' | 'location' | 'faction' | 'prop';
  fieldName: string;
  evidenceBlock: string;
  worldSummary: string;
  graphSignals: {
    pagerank?: number;
    community?: string;
    importance?: number;
    betweenness?: number;
  };
  temporal: {
    firstSegment?: string;
    presenceRatio?: number;
  };
  existingFields: Record<string, string>;
  relationships: Array<{ target: string; type: string; description?: string }>;
  aliases: string[];
}

export interface WaveFieldDef {
  name: string;
  prompt: string;
  rubric: string;
  wave: number;
  maxTokens: number;
}

export interface WaveEnrichOptions {
  temperature?: number;
  concurrency?: number;
  entityFilter?: string[];
  typeFilter?: ('character' | 'location' | 'faction' | 'prop')[];
}

export interface WaveEnrichResult {
  entities: Record<string, EnrichedEntity>;
  fieldsGenerated: number;
  totalTokens: number;
  errors: Array<{ entity: string; field: string; error: string }>;
  durationMs: number;
}
