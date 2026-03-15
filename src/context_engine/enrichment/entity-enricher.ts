/**
 * Glyph Entity Enricher — World-Context-Driven Enrichment Pipeline
 *
 * 3-stage pipeline:
 * 1. EXTRACT (pure TS): Entity + evidence extraction with 20-token context windows
 * 2. SYNTHESIZE (Grok via xAI): World context generation + structured fields per entity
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
    if (!this.grokClient) {
      this.grokClient = new OpenAI({
        apiKey: this.apiKey ?? process.env.XAI_API_KEY ?? '',
        baseURL: 'https://api.x.ai/v1',
      });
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
        model: 'grok-4-1-fast',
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

    // Parallelize Grok calls — up to 5 concurrent entity syntheses
    const MAX_CONCURRENT = 5;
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
          } else if (profile.entityType === 'location') {
            result = await this.synthesizeLocationFields(name, profile, evidenceStr, evidenceBlock, worldXml);
          } else if (profile.entityType === 'faction') {
            result = await this.synthesizeFactionFields(name, profile, evidenceStr, evidenceBlock, worldXml);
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
      `- "summary": 1-2 sentence character overview — who they are and their role in the story. (20-40 words)\n` +
      `- "appearance": prose paragraph combining hair, build, skin, clothing into a unified visual description. (40-60 words)\n` +
      `- "psychology": personality traits, motivations, and inner conflicts. (30-50 words)\n` +
      `- "tendencies": behavioral patterns derived from scene dynamics, recurring props, and spatial habits. (30-50 words)\n` +
      `- "language": speech patterns based on dialogue lines and vocal style — formality, rhythm, register. (30-50 words)\n\n` +
      `Return ONLY valid JSON with these 10 keys.`;

    try {
      const response = await client.chat.completions.create({
        model: 'grok-4-1-fast',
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
        model: 'grok-4-1-fast',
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
        model: 'grok-4-1-fast',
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
        model: 'grok-4-1-fast',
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
}
