/**
 * Glyph Point Engine — Hierarchical narrative point system with breadcrumb chains.
 *
 * Handles:
 * 1. Ingestion from Grok event inference JSON -> tier/grain points
 * 2. Prose parsing via /s/ /b/ /f/ markers -> scene/beat/frame hierarchy
 * 3. Summary bubbling (bottom-up via Grok)
 * 4. Glyph mapping at frame level
 * 5. Prompt assembly with breadcrumb context inheritance
 */

import OpenAI from 'openai';
import type { CompositionResult } from './composition-engine.js';

// ═══════════════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export type GlyphTable = Record<string, string>;

// Placeholder glyph tables — inject with setPointGlyphTables() at startup
export let MOOD_GLYPH: GlyphTable = {};
export let ENV_GLYPH: GlyphTable = {};
export let TIME_GLYPH: GlyphTable = {};
export let ACTION_KEYWORDS: GlyphTable = {};
export let SCENE_EVENT_KEYWORDS: GlyphTable = {};
export let DYNAMICS_KEYWORDS: GlyphTable = {};
export let DY_EMOTION_KEYWORDS: GlyphTable = {};
export let SCENE_INTENSITY_MAP: GlyphTable = {};
export let LIGHTING_KEYWORD_MAP: GlyphTable = {};
export let MATERIAL_MAP: GlyphTable = {};
export let COLOR_GLYPH: GlyphTable = {};
export let ERA_GLYPH: GlyphTable = {};
export let SPATIAL_POSITION_MAP: GlyphTable = {};
export let SPATIAL_FOCAL_MAP: GlyphTable = {};
export let NARRATIVE_BEAT_MAP: GlyphTable = {};
export let LIGHTING_PRESETS: GlyphTable = {};

/** Media preset string (import from glyph library). */
export let MEDIA_PRESET = '';

export function setPointGlyphTables(tables: Record<string, GlyphTable | string>): void {
  if (tables.MOOD_GLYPH) MOOD_GLYPH = tables.MOOD_GLYPH as GlyphTable;
  if (tables.ENV_GLYPH) ENV_GLYPH = tables.ENV_GLYPH as GlyphTable;
  if (tables.TIME_GLYPH) TIME_GLYPH = tables.TIME_GLYPH as GlyphTable;
  if (tables.ACTION_KEYWORDS) ACTION_KEYWORDS = tables.ACTION_KEYWORDS as GlyphTable;
  if (tables.SCENE_EVENT_KEYWORDS) SCENE_EVENT_KEYWORDS = tables.SCENE_EVENT_KEYWORDS as GlyphTable;
  if (tables.DYNAMICS_KEYWORDS) DYNAMICS_KEYWORDS = tables.DYNAMICS_KEYWORDS as GlyphTable;
  if (tables.DY_EMOTION_KEYWORDS) DY_EMOTION_KEYWORDS = tables.DY_EMOTION_KEYWORDS as GlyphTable;
  if (tables.SCENE_INTENSITY_MAP) SCENE_INTENSITY_MAP = tables.SCENE_INTENSITY_MAP as GlyphTable;
  if (tables.LIGHTING_KEYWORD_MAP) LIGHTING_KEYWORD_MAP = tables.LIGHTING_KEYWORD_MAP as GlyphTable;
  if (tables.MATERIAL_MAP) MATERIAL_MAP = tables.MATERIAL_MAP as GlyphTable;
  if (tables.COLOR_GLYPH) COLOR_GLYPH = tables.COLOR_GLYPH as GlyphTable;
  if (tables.ERA_GLYPH) ERA_GLYPH = tables.ERA_GLYPH as GlyphTable;
  if (tables.SPATIAL_POSITION_MAP) SPATIAL_POSITION_MAP = tables.SPATIAL_POSITION_MAP as GlyphTable;
  if (tables.SPATIAL_FOCAL_MAP) SPATIAL_FOCAL_MAP = tables.SPATIAL_FOCAL_MAP as GlyphTable;
  if (tables.NARRATIVE_BEAT_MAP) NARRATIVE_BEAT_MAP = tables.NARRATIVE_BEAT_MAP as GlyphTable;
  if (tables.LIGHTING_PRESETS) LIGHTING_PRESETS = tables.LIGHTING_PRESETS as GlyphTable;
  if (typeof tables.MEDIA_PRESET === 'string') MEDIA_PRESET = tables.MEDIA_PRESET;
}

// ═══════════════════════════════════════════════════════════════════════════════
// VALID TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export const TIER_TYPES: Record<number, string[]> = {
  3: ['series', 'feature', 'book'],
  2: ['season', 'act', 'chapter'],
  1: ['episode', 'sequence', 'panel'],
};

export const GRAIN_TYPES: Record<number, string> = {
  1: 'scene',
  2: 'beat',
  3: 'frame',
};

// ═══════════════════════════════════════════════════════════════════════════════
// DB INTERFACE — abstract the storage backend
// ═══════════════════════════════════════════════════════════════════════════════

export interface PointRecord {
  id: number;
  source_id: number;
  parent_id: number | null;
  point_class: 'tier' | 'grain';
  point_type: string;
  tier_level?: number;
  grain_level?: number;
  title: string;
  summary?: string;
  prose?: string;
  ordinal: number;
  breadcrumb?: string;
}

export interface FrameComponent {
  id?: number;
  point_id: number;
  component_type: 'action' | 'dialogue' | 'visual';
  content: string;
  speaker?: string | null;
  ordinal: number;
}

export interface PointCharacter {
  point_id: number;
  entity_id: number | null;
  character_name: string;
}

export interface PointDB {
  storePoint(opts: {
    sourceId: number;
    parentId: number | null;
    pointClass: 'tier' | 'grain';
    pointType: string;
    tierLevel?: number;
    grainLevel?: number;
    title: string;
    summary?: string;
    prose?: string;
    ordinal: number;
  }): number;

  getPoint(id: number): PointRecord | null;
  getPointChildren(id: number): PointRecord[];
  getPointsBySource(sourceId: number, opts?: { pointClass?: string; pointType?: string }): PointRecord[];
  updateBreadcrumb(id: number): void;
  updateSummary(id: number, summary: string): void;
  storeFrameComponent(pointId: number, componentType: string, content: string, opts?: { speaker?: string; ordinal?: number }): void;
  getFrameComponents(pointId: number): FrameComponent[];
  storePointGlyph(pointId: number, glyph: string, domain: string, source: string): void;
  getPointGlyphChain(pointId: number, inherit?: boolean): string[];
  getPointCharacters(pointId: number): PointCharacter[];
  linkPointCharacter(pointId: number, entityId: number | null, characterName: string): void;
  getGlyphs(entityId: number): string[];
  getEntities(sourceId: number): Array<{ entity_id: number; entity_name: string }>;
}

// ═══════════════════════════════════════════════════════════════════════════════
// EVENT TYPES (from Grok inference)
// ═══════════════════════════════════════════════════════════════════════════════

export interface NarrativeEvent {
  type: 'point' | 'scene' | 'frame';
  title?: string;
  description?: string;
  characters_present?: string[];
  location?: string;
  mood?: string;
  time?: string;
}

export interface IngestResult {
  counts: Record<string, number>;
  ids: Record<string, number[]>;
}

// ═══════════════════════════════════════════════════════════════════════════════
// POINT ENGINE
// ═══════════════════════════════════════════════════════════════════════════════

export class PointEngine {
  private db: PointDB;
  private grokClient: OpenAI | null = null;

  constructor(db: PointDB, private apiKey?: string) {
    this.db = db;
  }

  private getGrokClient(): OpenAI {
    if (!this.grokClient) {
      this.grokClient = new OpenAI({
        apiKey: this.apiKey ?? process.env.XAI_API_KEY ?? '',
        baseURL: 'https://api.x.ai/v1',
      });
    }
    return this.grokClient;
  }

  // ─── 1. INGESTION from Grok event inference ─────────────────────────────

  /**
   * Map Grok event inference JSON -> points.
   * Returns dict with counts and created point IDs.
   */
  ingestEvents(
    events: NarrativeEvent[],
    sourceId: number,
    parentPointId: number | null = null,
  ): IngestResult {
    const created: Record<string, number[]> = { point: [], scene: [], frame: [] };

    // Group events by type
    const points = events.filter(e => e.type === 'point');
    const scenes = events.filter(e => e.type === 'scene');
    const frames = events.filter(e => e.type === 'frame');

    // Story points -> tier 1 (episode-level beats)
    const pointIds: Record<string, number> = {};
    for (let i = 0; i < points.length; i++) {
      const ev = points[i];
      const pid = this.db.storePoint({
        sourceId,
        parentId: parentPointId,
        pointClass: 'tier',
        pointType: 'episode',
        tierLevel: 1,
        title: ev.title ?? `Point ${i + 1}`,
        summary: ev.description ?? '',
        ordinal: i,
      });
      pointIds[ev.title ?? ''] = pid;
      created.point.push(pid);
    }

    // Scenes -> grain scene points
    const sceneIds: Record<string, number> = {};
    for (let i = 0; i < scenes.length; i++) {
      const ev = scenes[i];
      const sceneParent = this.findBestParent(ev, pointIds, parentPointId);
      const pid = this.db.storePoint({
        sourceId,
        parentId: sceneParent,
        pointClass: 'grain',
        pointType: 'scene',
        grainLevel: 1,
        title: ev.title ?? `Scene ${i + 1}`,
        prose: ev.description ?? '',
        ordinal: i,
      });
      sceneIds[ev.title ?? ''] = pid;
      created.scene.push(pid);
    }

    // Frames -> grain frame points, parented under matching scene
    for (let i = 0; i < frames.length; i++) {
      const ev = frames[i];
      const frameParent = this.findBestParent(ev, sceneIds, parentPointId);
      const pid = this.db.storePoint({
        sourceId,
        parentId: frameParent,
        pointClass: 'grain',
        pointType: 'frame',
        grainLevel: 3,
        title: ev.title ?? `Frame ${i + 1}`,
        prose: ev.description ?? '',
        ordinal: i,
      });
      created.frame.push(pid);

      // Store mood/location as frame components (visual type)
      const mood = ev.mood ?? '';
      const location = ev.location ?? '';
      if (mood) {
        this.db.storeFrameComponent(pid, 'visual', `mood: ${mood}`, { ordinal: 0 });
      }
      if (location) {
        this.db.storeFrameComponent(pid, 'visual', `location: ${location}`, { ordinal: 1 });
      }
    }

    // Build breadcrumbs for all created points
    const allIds = [...created.point, ...created.scene, ...created.frame];
    for (const pid of allIds) {
      this.db.updateBreadcrumb(pid);
    }

    return {
      counts: { point: created.point.length, scene: created.scene.length, frame: created.frame.length },
      ids: created,
    };
  }

  private findBestParent(
    event: NarrativeEvent,
    candidates: Record<string, number>,
    fallback: number | null,
  ): number | null {
    const evTime = (event.time ?? '').toLowerCase();
    const evTitle = (event.title ?? '').toLowerCase();

    let bestId = fallback;
    let bestScore = 0;

    for (const [title, pid] of Object.entries(candidates)) {
      let score = 0;
      const titleLower = title.toLowerCase();
      // Score by word overlap between event time and candidate title
      const titleWords = new Set(titleLower.split(/\s+/));
      const timeWords = new Set(evTime.split(/\s+/));
      for (const w of titleWords) {
        if (timeWords.has(w)) score += 2;
      }

      // Score by word overlap between titles
      const evWords = new Set(evTitle.split(/\s+/));
      for (const w of titleWords) {
        if (evWords.has(w)) score += 1;
      }

      if (score > bestScore) {
        bestScore = score;
        bestId = pid;
      }
    }

    return bestId;
  }

  // ─── 2. PROSE PARSING ────────────────────────────────────────────────────

  /**
   * Split prose by /s/ /b/ /f/ markers into scene/beat/frame hierarchy.
   * Returns list of all created point IDs.
   */
  parseProseToGrain(text: string, parentPointId: number, sourceId: number): number[] {
    const created: number[] = [];

    // Split by scene markers
    const sceneBlocks = text.split(/\/s\//).map(b => b.trim()).filter(Boolean);

    for (let si = 0; si < sceneBlocks.length; si++) {
      const sceneText = sceneBlocks[si];

      // Extract scene title from first line if it looks like a heading
      const lines = sceneText.split('\n');
      const firstLine = lines[0]?.trim() ?? '';
      const sceneTitle = (firstLine && firstLine.length < 100) ? firstLine : `Scene ${si + 1}`;
      const sceneBody = lines.length > 1 ? lines.slice(1).join('\n') : sceneText;

      const sceneId = this.db.storePoint({
        sourceId,
        parentId: parentPointId,
        pointClass: 'grain',
        pointType: 'scene',
        grainLevel: 1,
        title: sceneTitle,
        prose: sceneText,
        ordinal: si,
      });
      created.push(sceneId);

      // Split by beat markers within scene
      let beatBlocks = sceneBody.split(/\/b\//).map(b => b.trim()).filter(Boolean);
      if (beatBlocks.length === 0) beatBlocks = [sceneBody];

      for (let bi = 0; bi < beatBlocks.length; bi++) {
        const beatText = beatBlocks[bi];
        const beatId = this.db.storePoint({
          sourceId,
          parentId: sceneId,
          pointClass: 'grain',
          pointType: 'beat',
          grainLevel: 2,
          title: `Beat ${bi + 1}`,
          prose: beatText,
          ordinal: bi,
        });
        created.push(beatId);

        // Split by frame markers within beat
        let frameBlocks = beatText.split(/\/f\//).map(f => f.trim()).filter(Boolean);
        if (frameBlocks.length === 0) frameBlocks = [beatText];

        for (let fi = 0; fi < frameBlocks.length; fi++) {
          const frameText = frameBlocks[fi];
          const frameId = this.db.storePoint({
            sourceId,
            parentId: beatId,
            pointClass: 'grain',
            pointType: 'frame',
            grainLevel: 3,
            title: `Frame ${fi + 1}`,
            prose: frameText,
            ordinal: fi,
          });
          created.push(frameId);

          // Extract fine-grain components
          this.extractFrameComponents(frameId, frameText);
        }
      }
    }

    // Rebuild breadcrumbs for all created
    for (const pid of created) {
      this.db.updateBreadcrumb(pid);
    }

    return created;
  }

  /**
   * Extract action/dialogue/visual from frame prose.
   * Dialogue: ALL CAPS name before colon or quoted speech.
   */
  extractFrameComponents(framePointId: number, frameText: string): void {
    let ordinal = 0;
    const lines = frameText.split('\n');

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;

      // Dialogue detection: ALL CAPS NAME followed by colon or parenthetical
      const dialogueMatch = line.match(/^([A-Z][A-Z\s]+?)(?:\s*\(.*?\))?\s*[:|\n](.+)/);
      if (dialogueMatch) {
        const speaker = dialogueMatch[1].trim();
        const speech = dialogueMatch[2].trim();
        if (speech) {
          this.db.storeFrameComponent(framePointId, 'dialogue', speech, { speaker, ordinal });
          ordinal++;
          continue;
        }
      }

      // Check for quoted speech
      const quoteMatch = line.match(/"([^"]+)"/);
      if (quoteMatch) {
        const beforeQuote = line.slice(0, line.indexOf(quoteMatch[0])).trim();
        const speakerMatch = beforeQuote.match(/([A-Z][A-Z\s]+)/);
        const speaker = speakerMatch ? speakerMatch[1].trim() : undefined;
        this.db.storeFrameComponent(framePointId, 'dialogue', quoteMatch[1], {
          speaker: speaker ?? undefined,
          ordinal,
        });
        ordinal++;
        continue;
      }

      // Visual descriptors (colors, lighting, spatial)
      const lower = line.toLowerCase();
      const isVisual = [
        'light', 'shadow', 'color', 'glow', 'dark', 'bright',
        'camera', 'close-up', 'wide', 'silhouette', 'dawn', 'dusk',
      ].some(kw => lower.includes(kw));

      if (isVisual) {
        this.db.storeFrameComponent(framePointId, 'visual', line, { ordinal });
        ordinal++;
        continue;
      }

      // Default: action
      this.db.storeFrameComponent(framePointId, 'action', line, { ordinal });
      ordinal++;
    }
  }

  // ─── 3. SUMMARY BUBBLING (bottom-up) ─────────────────────────────────────

  /**
   * For each tier point without a summary, generate one from children.
   * Processes bottom-up: tier 1 first, then 2, then 3.
   */
  async bubbleSummaries(sourceId: number): Promise<void> {
    const client = this.getGrokClient();

    for (const tier of [1, 2, 3]) {
      const tierPoints = this.db.getPointsBySource(sourceId, { pointClass: 'tier' });
      for (const pt of tierPoints) {
        if (pt.tier_level !== tier) continue;
        if (pt.summary) continue;

        const children = this.db.getPointChildren(pt.id);
        if (children.length === 0) continue;

        // Collect children summaries/prose
        const childTexts: string[] = [];
        for (const child of children) {
          const text = child.summary || child.prose || child.title || '';
          if (text) childTexts.push(`- ${child.title ?? '?'}: ${text}`);
        }
        if (childTexts.length === 0) continue;

        const childrenBlock = childTexts.join('\n');
        const prompt =
          `Summarize these story beats into a single 1-2 sentence overview ` +
          `for a ${pt.point_type}-level summary. Be concise and cinematic.\n\n` +
          `Title: ${pt.title ?? 'Untitled'}\n` +
          `Beats:\n${childrenBlock}\n\n` +
          `Return ONLY the summary text, no formatting.`;

        try {
          const response = await client.chat.completions.create({
            model: 'grok-4-1-fast',
            messages: [{ role: 'user', content: prompt }],
            max_tokens: 200,
          });
          const summary = response.choices[0]?.message?.content?.trim() ?? '';
          this.db.updateSummary(pt.id, summary);
          console.log(`[BUBBLE] ${pt.point_type} "${pt.title}": ${summary.slice(0, 80)}...`);
        } catch (e) {
          console.warn(`[WARN] Bubble failed for point ${pt.id}: ${e}`);
        }
      }
    }
  }

  // ─── 4. GLYPH MAPPING at frame level ─────────────────────────────────────

  /** Map frame fields to glyphs using auto_prompter tables. */
  mapFrameGlyphs(pointId: number): void {
    const point = this.db.getPoint(pointId);
    if (!point) return;

    let text = (point.prose ?? '') + ' ' + (point.title ?? '');
    const components = this.db.getFrameComponents(pointId);

    // Combine all component text
    for (const comp of components) {
      text += ' ' + (comp.content ?? '');
    }

    const lower = text.toLowerCase();

    const scan = (table: GlyphTable, domain: string, source: string): string | null => {
      for (const [keyword, glyph] of Object.entries(table)) {
        if (lower.includes(keyword)) {
          this.db.storePointGlyph(pointId, glyph, domain, source);
          return glyph;
        }
      }
      return null;
    };

    const scanAll = (table: GlyphTable, domain: string, source: string, limit = 3): string[] => {
      const found: string[] = [];
      const seen = new Set<string>();
      for (const [keyword, glyph] of Object.entries(table)) {
        if (lower.includes(keyword) && !seen.has(glyph)) {
          this.db.storePointGlyph(pointId, glyph, domain, source);
          found.push(glyph);
          seen.add(glyph);
          if (found.length >= limit) break;
        }
      }
      return found;
    };

    // Mood
    scan(MOOD_GLYPH, 'mood', 'frame_prose');
    // Environment
    scan(ENV_GLYPH, 'environment', 'frame_prose');
    // Time
    scan(TIME_GLYPH, 'time', 'frame_prose');
    // Action
    scanAll(ACTION_KEYWORDS, 'action', 'frame_prose', 2);
    // Scene event
    scan(SCENE_EVENT_KEYWORDS, 'scene_event', 'frame_prose');
    // Dynamics
    scan(DYNAMICS_KEYWORDS, 'dynamics', 'frame_prose');
    scan(DY_EMOTION_KEYWORDS, 'emotion', 'frame_prose');
    // Intensity
    scan(SCENE_INTENSITY_MAP, 'intensity', 'frame_prose');
    // Lighting
    scan(LIGHTING_KEYWORD_MAP, 'lighting', 'frame_prose');
    // Material
    scan(MATERIAL_MAP, 'material', 'frame_prose');
    // Color
    scan(COLOR_GLYPH, 'color', 'frame_prose');
    // Era
    scan(ERA_GLYPH, 'era', 'frame_prose');
    // Spatial
    scan(SPATIAL_POSITION_MAP, 'spatial', 'frame_prose');
    scan(SPATIAL_FOCAL_MAP, 'focal', 'frame_prose');
    // Narrative beat
    scan(NARRATIVE_BEAT_MAP, 'narrative', 'frame_prose');

    // Map character glyphs from linked entities
    const chars = this.db.getPointCharacters(pointId);
    for (const char of chars) {
      if (char.entity_id != null) {
        const entityGlyphs = this.db.getGlyphs(char.entity_id);
        for (const g of entityGlyphs) {
          this.db.storePointGlyph(pointId, g, 'character', char.character_name);
        }
      }
    }
  }

  /** Map glyphs for all frame points in a source. */
  mapAllFrameGlyphs(sourceId: number): void {
    const frames = this.db.getPointsBySource(sourceId, { pointType: 'frame' });
    for (const f of frames) {
      this.mapFrameGlyphs(f.id);
    }
  }

  /** Persist CompositionResult glyphs to point_glyphs with composition_* domains. */
  persistCompositionGlyphs(pointId: number, compositionResult: CompositionResult): void {
    const domainMap: Record<string, string> = {
      shot: 'composition_shot',
      angle: 'composition_angle',
      placement: 'composition_placement',
      grouping: 'composition_grouping',
      focus: 'composition_focus',
      movement: 'composition_movement',
      blocking: 'composition_blocking',
      transition: 'composition_transition',
      lens: 'composition_lens',
      rule: 'composition_rule',
    };

    for (const [field, domain] of Object.entries(domainMap)) {
      const glyph = (compositionResult as unknown as Record<string, string>)[field] ?? '';
      if (glyph) {
        this.db.storePointGlyph(pointId, glyph, domain, 'composition_engine');
      }
    }
  }

  // ─── 5. PROMPT ASSEMBLY ──────────────────────────────────────────────────

  /**
   * Full glyph prompt for a frame:
   * MEDIA_PRESET + inherited context glyphs + frame glyphs + character chains.
   */
  getFramePrompt(pointId: number): string {
    const glyphs = this.db.getPointGlyphChain(pointId, true);
    if (!glyphs || glyphs.length === 0) {
      return `${MEDIA_PRESET}\n\u25C9 frame:: [no glyphs mapped]`;
    }

    // Deduplicate preserving order
    const seen = new Set<string>();
    const unique: string[] = [];
    for (const g of glyphs) {
      if (!seen.has(g)) {
        unique.push(g);
        seen.add(g);
      }
    }

    const glyphString = unique.join(' \u2227 ');
    return `${MEDIA_PRESET}\n\u25C9 frame:: ${glyphString} \u21D2 \u25C8Pi`;
  }

  /**
   * Prompt for a scene — picks first child frame or uses scene's own glyphs.
   */
  getScenePrompt(pointId: number): string {
    // Find first frame child (may be nested under beats)
    const frameId = this.findFirstFrame(pointId);
    if (frameId != null) {
      return this.getFramePrompt(frameId);
    }

    // Fallback: use scene's own glyphs
    const glyphs = this.db.getPointGlyphChain(pointId, true);
    if (!glyphs || glyphs.length === 0) {
      return `${MEDIA_PRESET}\n\u25C9 scene:: [no glyphs mapped]`;
    }
    const glyphString = glyphs.join(' \u2227 ');
    return `${MEDIA_PRESET}\n\u25C9 scene:: ${glyphString} \u21D2 \u25C8Pi`;
  }

  private findFirstFrame(pointId: number): number | null {
    const children = this.db.getPointChildren(pointId);
    for (const child of children) {
      if (child.point_type === 'frame') return child.id;
      const found = this.findFirstFrame(child.id);
      if (found != null) return found;
    }
    return null;
  }

  // ─── CHARACTER LINKING ───────────────────────────────────────────────────

  /**
   * Link characters to points by fuzzy-matching names from event data
   * against entities in the DB.
   */
  linkCharactersFromEvents(
    events: NarrativeEvent[],
    pointIdMap: Record<string, number>,
    sourceId: number,
  ): void {
    // Load all entities for this source
    const entities = this.db.getEntities(sourceId);
    const entityMap: Record<string, number> = {};
    for (const e of entities) {
      entityMap[e.entity_name.toLowerCase()] = e.entity_id;
    }

    for (const ev of events) {
      const title = ev.title ?? '';
      const pid = pointIdMap[title];
      if (pid == null) continue;

      const chars = ev.characters_present ?? [];
      for (const charName of chars) {
        const eid = this.fuzzyMatchEntity(charName, entityMap);
        this.db.linkPointCharacter(pid, eid, charName);
      }
    }
  }

  private fuzzyMatchEntity(name: string, entityMap: Record<string, number>): number | null {
    const lower = name.toLowerCase();

    // Exact case-insensitive
    if (lower in entityMap) return entityMap[lower];

    // Partial match (name is substring of entity or vice versa)
    for (const [ename, eid] of Object.entries(entityMap)) {
      if (lower.includes(ename) || ename.includes(lower)) return eid;
    }

    // First name match
    const first = lower.includes(' ') ? lower.split(' ')[0] : lower;
    for (const [ename, eid] of Object.entries(entityMap)) {
      if (ename.startsWith(first) || ename.split(' ').includes(first)) return eid;
    }

    return null; // No match — store character_name as text fallback
  }

  // ─── HIERARCHY VISUALIZATION ─────────────────────────────────────────────

  /** Print the full point hierarchy tree. */
  printHierarchy(sourceId: number, rootId?: number): void {
    let roots: PointRecord[];
    if (rootId != null) {
      const root = this.db.getPoint(rootId);
      roots = root ? [root] : [];
    } else {
      const allPoints = this.db.getPointsBySource(sourceId);
      roots = allPoints.filter(p => p.parent_id == null);
    }

    for (const root of roots) {
      this.printNode(root, 0);
    }
  }

  private printNode(point: PointRecord, indent: number): void {
    const prefix = '  '.repeat(indent);
    const marker = indent > 0 ? '\u251C\u2500' : '\u25A0';
    const tierInfo = point.tier_level ? ` T${point.tier_level}` : '';
    const grainInfo = point.grain_level ? ` G${point.grain_level}` : '';
    const bc = point.breadcrumb ?? '';

    console.log(
      `${prefix}${marker} [${point.point_class.toUpperCase()}/${point.point_type}]` +
      `${tierInfo}${grainInfo} ${point.title ?? '?'}`,
    );
    if (bc) console.log(`${prefix}   BC: ${bc}`);

    const children = this.db.getPointChildren(point.id);
    for (const child of children) {
      this.printNode(child, indent + 1);
    }
  }

  // ─── EXPORT ──────────────────────────────────────────────────────────────

  /** Export all points for a source as a serializable list. */
  exportPoints(sourceId: number): Array<Record<string, unknown>> {
    const allPoints = this.db.getPointsBySource(sourceId);
    const result: Array<Record<string, unknown>> = [];

    for (const p of allPoints) {
      const entry: Record<string, unknown> = { ...p };
      entry.characters = this.db.getPointCharacters(p.id);
      entry.glyphs = this.db.getPointGlyphChain(p.id);
      if (p.point_type === 'frame') {
        entry.components = this.db.getFrameComponents(p.id);
      }
      result.push(entry);
    }

    return result;
  }
}
