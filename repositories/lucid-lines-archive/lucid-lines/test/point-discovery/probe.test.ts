/**
 * Point Discovery Probe — Inter Knotted S1
 *
 * 7 sampling points diagnosing the full point extraction pipeline:
 *   SP1 — Scene parser granularity + ground truth coverage
 *   SP2 — Raw text structure detection (headers, markers, paragraph blocks)
 *   SP3 — Point hierarchy from scene parser output (coarse + grain)
 *   SP4 — Prose marker parsing (/s/ /b/ /f/) + synthetic test
 *   SP5 — Character-point association
 *   SP6 — Breadcrumb chain integrity
 *   SP7 — Event inference structure (no API call — format validation only)
 *
 * Output:
 *   test/point-discovery/output/point-report.json
 *   docs/point-discovery-report.md
 */

import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { readFileSync, existsSync, mkdirSync, writeFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

import {
  parseScriptAuto,
  detectFormat,
  extractProperNames,
  extractLocationsFromText,
  extractDialogueFromQuotes,
} from '../../src/context_engine/extraction/scene-parser.js';

import {
  PointEngine,
  COARSE_TYPES,
  GRAIN_TYPES,
} from '../../src/context_engine/structure/point-engine.js';
import { resolveInterKnottedFixturePath } from '../../src/lib/dev-fixtures.js';

import type {
  SceneFrame,
  ScriptFormat,
  PointRecord,
  FrameComponent,
  PointCharacter,
  PointDB,
  NarrativeEvent,
  IngestResult,
} from '../../src/context_engine/types.js';

// ─── Paths ────────────────────────────────────────────────────────────────────

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const FIXTURE_PATH = resolveInterKnottedFixturePath('linted');
const OUTPUT_DIR = join(__dirname, 'output');
const REPORT_JSON = join(OUTPUT_DIR, 'point-report.json');
const DOCS_DIR = join(__dirname, '../../docs');
const REPORT_MD = join(DOCS_DIR, 'point-discovery-report.md');

// ─── Ground Truth ─────────────────────────────────────────────────────────────

const GROUND_TRUTH = [
  {
    id: 'GT1',
    label: "Earth's first off-world communication",
    keywords: ['wanatabe', 'saber', 'off-world', 'communication', 'relay', 'coalition'],
  },
  {
    id: 'GT2',
    label: 'Lyra launches pod, lands in Japan',
    keywords: ['pod', 'japan', 'launch', 'landing'],
  },
  {
    id: 'GT3',
    label: 'Petey hired as personal tailor',
    keywords: ['petey', 'tailor', 'dress', 'commission', 'clothes'],
  },
  {
    id: 'GT4',
    label: 'Lyra meets Guillian at charity auction',
    keywords: ['guillian', 'auction', 'charity'],
  },
  {
    id: 'GT5',
    label: "Lucy's obsession with Lyra",
    keywords: ['lucy', 'obsess', 'fixat'],
  },
  {
    id: 'GT6',
    label: "Suzu's freedom from Lucy",
    keywords: ['suzu', 'free', 'escape', 'lucy'],
  },
  {
    id: 'GT7',
    label: 'Concert appearance',
    keywords: ['concert', 'perform', 'stage', 'show', 'music'],
  },
  {
    id: 'GT8',
    label: 'Choker/tracker scene',
    keywords: ['choker', 'tracker', 'tracking', 'collar'],
  },
  {
    id: 'GT9',
    label: 'Masles deployed as bodyguard',
    keywords: ['masles', 'bodyguard'],
  },
];

// ─── In-Memory PointDB ────────────────────────────────────────────────────────

class InMemoryPointDB implements PointDB {
  private points: PointRecord[] = [];
  private nextId = 1;
  private frameComponents: Array<FrameComponent & { id: number }> = [];
  private pointGlyphs: Array<{
    pointId: number;
    glyph: string;
    domain: string;
    source: string;
  }> = [];
  private pointCharacters: PointCharacter[] = [];
  private sourcesMap: Map<string, number> = new Map();
  private nextSourceId = 1;

  // Not in PointDB interface — used by tests directly
  registerSource(name: string): number {
    if (this.sourcesMap.has(name)) return this.sourcesMap.get(name)!;
    const id = this.nextSourceId++;
    this.sourcesMap.set(name, id);
    return id;
  }

  rebuildBreadcrumbs(sourceId: number): void {
    const all = this.getPointsBySource(sourceId);
    for (const p of all) {
      this.updateBreadcrumb(p.id);
    }
  }

  getAllPoints(): PointRecord[] {
    return [...this.points];
  }

  getAllGlyphs(): Array<{ pointId: number; glyph: string; domain: string; source: string }> {
    return [...this.pointGlyphs];
  }

  getAllCharacters(): PointCharacter[] {
    return [...this.pointCharacters];
  }

  // ── PointDB interface ──────────────────────────────────────────────────────

  storePoint(opts: {
    sourceId: number;
    parentId: number | null;
    pointClass: 'coarse' | 'grain';
    pointType: string;
    coarseLevel?: number;
    grainLevel?: number;
    title: string;
    summary?: string;
    prose?: string;
    ordinal: number;
  }): number {
    const id = this.nextId++;
    const record: PointRecord = {
      id,
      source_id: opts.sourceId,
      parent_id: opts.parentId,
      point_class: opts.pointClass,
      point_type: opts.pointType,
      coarse_level: opts.coarseLevel,
      grain_level: opts.grainLevel,
      title: opts.title,
      summary: opts.summary,
      prose: opts.prose,
      ordinal: opts.ordinal,
      breadcrumb: '',
    };
    this.points.push(record);
    return id;
  }

  getPoint(id: number): PointRecord | null {
    return this.points.find(p => p.id === id) ?? null;
  }

  getPointChildren(id: number): PointRecord[] {
    return this.points
      .filter(p => p.parent_id === id)
      .sort((a, b) => a.ordinal - b.ordinal);
  }

  getPointsBySource(
    sourceId: number,
    opts?: { pointClass?: string; pointType?: string },
  ): PointRecord[] {
    return this.points.filter(p => {
      if (p.source_id !== sourceId) return false;
      if (opts?.pointClass && p.point_class !== opts.pointClass) return false;
      if (opts?.pointType && p.point_type !== opts.pointType) return false;
      return true;
    });
  }

  updateBreadcrumb(id: number): void {
    const point = this.getPoint(id);
    if (!point) return;
    const chain: string[] = [];
    let current: PointRecord | null = point;
    while (current) {
      chain.unshift(current.title);
      current = current.parent_id != null ? this.getPoint(current.parent_id) : null;
    }
    point.breadcrumb = chain.join(' > ');
  }

  updateSummary(id: number, summary: string): void {
    const p = this.getPoint(id);
    if (p) p.summary = summary;
  }

  storeFrameComponent(
    pointId: number,
    componentType: string,
    content: string,
    opts?: { speaker?: string; ordinal?: number },
  ): void {
    this.frameComponents.push({
      id: this.frameComponents.length + 1,
      point_id: pointId,
      component_type: componentType as 'action' | 'dialogue' | 'signals',
      content,
      speaker: opts?.speaker ?? null,
      ordinal: opts?.ordinal ?? 0,
    });
  }

  getFrameComponents(pointId: number): FrameComponent[] {
    return this.frameComponents.filter(c => c.point_id === pointId);
  }

  storePointGlyph(pointId: number, glyph: string, domain: string, source: string): void {
    if (!this.pointGlyphs.find(g => g.pointId === pointId && g.glyph === glyph)) {
      this.pointGlyphs.push({ pointId, glyph, domain, source });
    }
  }

  getPointGlyphChain(pointId: number, inherit = false): string[] {
    if (!inherit) {
      return this.pointGlyphs.filter(g => g.pointId === pointId).map(g => g.glyph);
    }
    const chain: string[] = [];
    const seen = new Set<string>();
    let current: PointRecord | null = this.getPoint(pointId);
    while (current) {
      const glyphs = this.pointGlyphs
        .filter(g => g.pointId === current!.id)
        .map(g => g.glyph);
      for (const g of glyphs) {
        if (!seen.has(g)) {
          chain.push(g);
          seen.add(g);
        }
      }
      current = current.parent_id != null ? this.getPoint(current.parent_id) : null;
    }
    return chain;
  }

  getPointCharacters(pointId: number): PointCharacter[] {
    return this.pointCharacters.filter(c => c.point_id === pointId);
  }

  linkPointCharacter(
    pointId: number,
    entityId: number | null,
    characterName: string,
  ): void {
    if (
      !this.pointCharacters.find(
        c => c.point_id === pointId && c.character_name === characterName,
      )
    ) {
      this.pointCharacters.push({ point_id: pointId, entity_id: entityId, character_name: characterName });
    }
  }

  getGlyphs(_entityId: number): string[] {
    return [];
  }

  getEntities(_sourceId: number): Array<{ entity_id: number; entity_name: string }> {
    return [];
  }
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function scoreGroundTruth(
  scenes: SceneFrame[],
): Array<{ gt: (typeof GROUND_TRUTH)[number]; found: boolean; sceneNumbers: number[] }> {
  return GROUND_TRUTH.map(gt => {
    const matchingScenes: number[] = [];
    for (const scene of scenes) {
      const text = ((scene.action_description ?? '') + ' ' + (scene.raw_text ?? '')).toLowerCase();
      const matched = gt.keywords.some(kw => text.includes(kw));
      if (matched) matchingScenes.push(scene.scene_number);
    }
    return { gt, found: matchingScenes.length > 0, sceneNumbers: matchingScenes };
  });
}

function sceneToEvent(s: SceneFrame): NarrativeEvent {
  return {
    type: 'scene',
    title: s.scene_heading || `Scene ${s.scene_number}`,
    description: ((s.action_description ?? '') || (s.raw_text ?? '')).slice(0, 300),
    characters_present: s.characters_present.slice(0, 10),
    location: s.location,
    mood: s.mood_keywords[0] ?? '',
    time: s.time_of_day,
  };
}

// ─── Shared State ─────────────────────────────────────────────────────────────

let fixtureText = '';
let format: ScriptFormat;
let scenes: SceneFrame[] = [];
let db: InMemoryPointDB;
let engine: PointEngine;
let groundTruthScores: ReturnType<typeof scoreGroundTruth> = [];
let sourceId = 0;
let seriesId = 0;
let seasonId = 0;
let ingestResult: IngestResult | null = null;

type SamplingPoints = {
  SP2?: Record<string, unknown>;
  SP3?: Record<string, unknown>;
  SP4?: Record<string, unknown>;
  SP5?: Record<string, unknown>;
  SP6?: Record<string, unknown>;
  SP7?: Record<string, unknown>;
};
const sp: SamplingPoints = {};

// ─── Suite ────────────────────────────────────────────────────────────────────

describe('Point Discovery Probe — Inter Knotted S1', () => {
  beforeAll(() => {
    fixtureText = readFileSync(FIXTURE_PATH, 'utf-8');
    [format, scenes] = parseScriptAuto(fixtureText);
    db = new InMemoryPointDB();
    engine = new PointEngine(db);
    groundTruthScores = scoreGroundTruth(scenes);

    // Register source and build coarse structure immediately so all SPs share state
    sourceId = db.registerSource('Inter Knotted');

    seriesId = db.storePoint({
      sourceId,
      parentId: null,
      pointClass: 'coarse',
      pointType: 'series',
      coarseLevel: 3,
      title: 'Inter Knotted',
      summary:
        'Interspecies love story between Lyra (Lyran alien) and Petey (Earth tailor) across the cosmos.',
      ordinal: 0,
    });

    seasonId = db.storePoint({
      sourceId,
      parentId: seriesId,
      pointClass: 'coarse',
      pointType: 'season',
      coarseLevel: 2,
      title: 'Season 1',
      summary:
        "Earth joins the Magla Coalition. Lyra lands in Japan, meets Petey, navigates celebrity and Lucy's manipulation.",
      ordinal: 0,
    });

    // Ingest parsed scenes as grain events under Season 1
    const events = scenes.map(sceneToEvent);
    ingestResult = engine.ingestEvents(events, sourceId, seasonId);

    // Build breadcrumbs for coarse anchors + all grain points
    db.updateBreadcrumb(seriesId);
    db.updateBreadcrumb(seasonId);
    db.rebuildBreadcrumbs(sourceId);

    // Link characters from scene parser output to grain points
    const scenePoints = db.getPointsBySource(sourceId, { pointType: 'scene' });
    const pointIdMap: Record<string, number> = {};
    for (const sp of scenePoints) {
      pointIdMap[sp.title] = sp.id;
    }
    const eventsWithChars = scenes.map(sceneToEvent);
    engine.linkCharactersFromEvents(eventsWithChars, pointIdMap, sourceId);
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP1 — Scene Parser Granularity
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP1 — Scene Parser Granularity', () => {
    it('detects format as prose/lore/document (not screenplay)', () => {
      console.log(`\n  ► Detected format: "${format}"`);
      expect(['prose', 'lore', 'document']).toContain(format);
    });

    it('detectFormat() is consistent with parseScriptAuto()', () => {
      expect(detectFormat(fixtureText)).toBe(format);
    });

    it('produces at least 3 SceneFrame objects', () => {
      console.log(`  ► Total scenes: ${scenes.length}`);
      expect(scenes.length).toBeGreaterThanOrEqual(3);
    });

    it('logs full scene inventory', () => {
      console.log('\n  ─── Scene Inventory ───────────────────────────────────');
      for (const s of scenes) {
        const chars = s.characters_present.slice(0, 5).join(', ') || '—';
        const mood = s.mood_keywords.slice(0, 3).join(', ') || '—';
        const action = ((s.action_description ?? '') || (s.raw_text ?? '')).slice(0, 100);
        console.log(
          `  [${String(s.scene_number).padStart(2)}] ` +
            `loc="${(s.scene_heading ?? '').slice(0, 45)}" ` +
            `chars=[${chars}] mood=[${mood}]`,
        );
        console.log(`       → ${action}`);
      }
      expect(scenes.length).toBeGreaterThan(0);
    });

    it('detects episode boundaries', () => {
      const episodeRe = /episode\s+\d+/i;
      const episodeScenes = scenes.filter(
        s =>
          episodeRe.test(s.scene_heading ?? '') ||
          episodeRe.test(s.action_description ?? ''),
      );
      console.log(`\n  ► Episode boundary scenes found: ${episodeScenes.length}`);
      for (const s of episodeScenes) {
        console.log(`    Scene ${s.scene_number}: "${s.scene_heading}"`);
      }
      // Raw text scan for episodes
      const rawEpisodeLines = fixtureText
        .split('\n')
        .filter(l => episodeRe.test(l))
        .slice(0, 15);
      console.log(`  ► Raw text episode lines: ${rawEpisodeLines.length}`);
      for (const l of rawEpisodeLines) {
        console.log(`    → "${l.trim().slice(0, 80)}"`);
      }
      expect(scenes.length).toBeGreaterThan(0);
    });

    it('scores ground truth story point coverage', () => {
      console.log('\n  ─── Ground Truth Coverage ─────────────────────────────');
      let found = 0;
      for (const { gt, found: f, sceneNumbers } of groundTruthScores) {
        const status = f ? '✓' : '✗';
        const scenes_str = sceneNumbers.length > 0 ? `scenes [${sceneNumbers.join(', ')}]` : 'NOT FOUND';
        console.log(`  [${status}] ${gt.id}: ${gt.label}`);
        console.log(`       → ${scenes_str}`);
        if (f) found++;
      }
      const pct = Math.round((found / GROUND_TRUTH.length) * 100);
      console.log(`\n  ► Coverage: ${found}/${GROUND_TRUTH.length} (${pct}%)`);
      expect(found).toBeGreaterThanOrEqual(0); // diagnostic
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP2 — Raw Text Structure Detection
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP2 — Raw Text Structure Detection', () => {
    it('scans for all structural marker types', () => {
      const lines = fixtureText.split('\n');
      const nonEmpty = lines.filter(l => l.trim().length > 0);

      const episodeHeaders = nonEmpty.filter(l => /episode\s+\d+/i.test(l));
      const numberedSections = nonEmpty.filter(l => /^\s*\d+[.)]\s/.test(l));
      const allCapsLines = nonEmpty.filter(l => {
        const t = l.trim();
        return (
          t.length > 3 &&
          t.length < 80 &&
          t === t.toUpperCase() &&
          /[A-Z]{3,}/.test(t) &&
          !/[.!?]$/.test(t)
        );
      });
      const transitionPhrases = nonEmpty.filter(l =>
        /\b(meanwhile|the\s+next\s+day|later\s+that|following\s+(?:day|week|morning)|some\s+time\s+later)\b/i.test(
          l,
        ),
      );
      const paragraphBlocks = fixtureText.split(/\n\s*\n/).filter(b => b.trim()).length;
      const tripleNewlineBlocks = fixtureText
        .split(/\n\s*\n\s*\n/)
        .filter(b => b.trim()).length;

      // Detect "Episode N" or "Ep N" in raw fixture
      const epPattern = /(?:episode|ep\.?)\s*\d+/gi;
      const allEpMatches: string[] = [];
      let m: RegExpExecArray | null;
      const re = new RegExp(epPattern.source, 'gi');
      while ((m = re.exec(fixtureText)) !== null) {
        allEpMatches.push(m[0]);
      }
      const uniqueEps = [...new Set(allEpMatches.map(e => e.toLowerCase()))];

      console.log('\n  ─── Raw Text Structure ────────────────────────────────');
      console.log(`  Total lines:             ${lines.length}`);
      console.log(`  Non-empty lines:         ${nonEmpty.length}`);
      console.log(`  Episode header lines:    ${episodeHeaders.length}`);
      if (episodeHeaders.length > 0) {
        for (const l of episodeHeaders.slice(0, 10)) {
          console.log(`    → "${l.trim().slice(0, 80)}"`);
        }
      }
      console.log(`  Episode refs in text:    ${uniqueEps.length} unique: [${uniqueEps.slice(0, 10).join(', ')}]`);
      console.log(`  Numbered sections:       ${numberedSections.length}`);
      console.log(`  ALL-CAPS short lines:    ${allCapsLines.length}`);
      if (allCapsLines.length > 0 && allCapsLines.length <= 20) {
        for (const l of allCapsLines.slice(0, 10)) {
          console.log(`    → "${l.trim()}"`);
        }
      }
      console.log(`  Transition phrases:      ${transitionPhrases.length}`);
      console.log(`  Paragraph blocks (\\n\\n): ${paragraphBlocks}`);
      console.log(`  Triple-newline blocks:   ${tripleNewlineBlocks}`);
      console.log(`\n  Scene parser found:      ${scenes.length} scenes`);
      console.log(
        `  Gap: ${paragraphBlocks} para blocks vs ${scenes.length} parser scenes ` +
          `(ratio: ${(paragraphBlocks / Math.max(scenes.length, 1)).toFixed(1)}x)`,
      );

      sp.SP2 = {
        totalLines: lines.length,
        nonEmptyLines: nonEmpty.length,
        episodeHeaderLines: episodeHeaders.length,
        episodeRefsUnique: uniqueEps,
        numberedSections: numberedSections.length,
        allCapsLines: allCapsLines.length,
        allCapsExamples: allCapsLines.slice(0, 5).map(l => l.trim()),
        transitionPhrases: transitionPhrases.length,
        paragraphBlocks,
        tripleNewlineBlocks,
        parserSceneCount: scenes.length,
      };

      expect(nonEmpty.length).toBeGreaterThan(10);
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP3 — Point Hierarchy from Scene Parser Output
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP3 — Point Hierarchy', () => {
    it('builds coarse structure correctly', () => {
      const seriesPoint = db.getPoint(seriesId);
      const seasonPoint = db.getPoint(seasonId);

      expect(seriesPoint?.point_type).toBe('series');
      expect(seriesPoint?.coarse_level).toBe(3);
      expect(seasonPoint?.point_type).toBe('season');
      expect(seasonPoint?.coarse_level).toBe(2);

      console.log('\n  ─── Coarse Structure ──────────────────────────────────');
      console.log(`  CP3 Series: "${seriesPoint?.title}" (id=${seriesId})`);
      console.log(`  CP2 Season: "${seasonPoint?.title}" (id=${seasonId})`);
    });

    it('ingests scene parser output as grain points', () => {
      console.log(`\n  Ingest result: ${JSON.stringify(ingestResult?.counts)}`);
      expect(ingestResult?.counts?.scene ?? 0).toBeGreaterThanOrEqual(0);
    });

    it('logs full hierarchy tree with counts and samples', () => {
      const allPoints = db.getPointsBySource(sourceId);
      const coarsePoints = allPoints.filter(p => p.point_class === 'coarse');
      const grainPoints = allPoints.filter(p => p.point_class === 'grain');
      const scenePoints = grainPoints.filter(p => p.point_type === 'scene');
      const beatPoints = grainPoints.filter(p => p.point_type === 'beat');
      const framePoints = grainPoints.filter(p => p.point_type === 'frame');

      console.log('\n  ─── Point Hierarchy Stats ─────────────────────────────');
      console.log(`  Total points:  ${allPoints.length}`);
      console.log(`  ├─ Coarse:     ${coarsePoints.length}`);
      console.log(`  └─ Grain:      ${grainPoints.length}`);
      console.log(`       ├─ Scenes: ${scenePoints.length}`);
      console.log(`       ├─ Beats:  ${beatPoints.length}`);
      console.log(`       └─ Frames: ${framePoints.length}`);

      console.log('\n  ─── Coarse Details ────────────────────────────────────');
      for (const tp of coarsePoints) {
        const children = db.getPointChildren(tp.id);
        console.log(
          `  [COARSE/${tp.point_type}] CP${tp.coarse_level} id=${tp.id} ` +
            `"${tp.title}" → ${children.length} children`,
        );
        console.log(`    BC: ${tp.breadcrumb}`);
      }

      console.log('\n  ─── Sample Grain Points (first 10) ───────────────────');
      for (const gp of grainPoints.slice(0, 10)) {
        const chars = db.getPointCharacters(gp.id);
        const charStr = chars
          .slice(0, 3)
          .map(c => c.character_name)
          .join(', ');
        console.log(
          `  [${gp.point_type.toUpperCase()}] GP${gp.grain_level} id=${gp.id} ` +
            `"${gp.title.slice(0, 55)}"`,
        );
        if (charStr) console.log(`    chars: [${charStr}]`);
        if (gp.breadcrumb) console.log(`    BC: ${gp.breadcrumb}`);
      }

      sp.SP3 = {
        totalPoints: allPoints.length,
        coarsePoints: coarsePoints.length,
        grainPoints: grainPoints.length,
        scenePoints: scenePoints.length,
        beatPoints: beatPoints.length,
        framePoints: framePoints.length,
        ingestCounts: ingestResult?.counts,
      };

      expect(allPoints.length).toBeGreaterThanOrEqual(2);
    });

    it('validates COARSE_TYPES and GRAIN_TYPES constants', () => {
      console.log('\n  ─── Point Type Constants ──────────────────────────────');
      console.log('  COARSE_TYPES:', JSON.stringify(COARSE_TYPES));
      console.log('  GRAIN_TYPES:', JSON.stringify(GRAIN_TYPES));

      expect(COARSE_TYPES[3]).toContain('series');  // CP3
      expect(COARSE_TYPES[2]).toContain('season');  // CP2
      expect(COARSE_TYPES[1]).toContain('episode'); // CP1
      expect(GRAIN_TYPES[1]).toBe('scene');  // GP1
      expect(GRAIN_TYPES[2]).toBe('beat');   // GP2
      expect(GRAIN_TYPES[3]).toBe('frame');  // GP3
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP4 — Prose Marker Parsing (/s/ /b/ /f/)
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP4 — Prose Marker Parsing', () => {
    it('checks fixture for /s/ /b/ /f/ markers', () => {
      const hasS = fixtureText.includes('/s/');
      const hasB = fixtureText.includes('/b/');
      const hasF = fixtureText.includes('/f/');
      const countS = (fixtureText.match(/\/s\//g) ?? []).length;
      const countB = (fixtureText.match(/\/b\//g) ?? []).length;
      const countF = (fixtureText.match(/\/f\//g) ?? []).length;

      console.log('\n  ─── Prose Marker Scan ─────────────────────────────────');
      console.log(
        `  /s/ scene markers: ${countS} — ${hasS ? 'PRESENT' : 'ABSENT'}`,
      );
      console.log(
        `  /b/ beat markers:  ${countB} — ${hasB ? 'PRESENT' : 'ABSENT'}`,
      );
      console.log(
        `  /f/ frame markers: ${countF} — ${hasF ? 'PRESENT' : 'ABSENT'}`,
      );

      if (!hasS) {
        console.log('\n  ► ASSESSMENT: No prose markers in fixture.');
        console.log(
          '    parseProseToGrain() requires /s/ markers to split scenes.',
        );
        console.log(
          '    TRANSFORM NEEDED: Inject /s/ at scene boundaries detected by the parser.',
        );
        console.log(
          '    STRATEGY: Use scene_heading or double-newlines as /s/ injection points.',
        );
      } else {
        console.log('\n  ► Prose markers present — parseProseToGrain() is applicable.');
      }

      sp.SP4 = {
        hasSceneMarkers: hasS,
        hasBeatMarkers: hasB,
        hasFrameMarkers: hasF,
        sceneMarkerCount: countS,
        beatMarkerCount: countB,
        frameMarkerCount: countF,
        assessment: hasS ? 'ready-for-prose-parse' : 'markers-absent-transform-required',
      };

      expect(typeof hasS).toBe('boolean'); // diagnostic only
    });

    it('tests parseProseToGrain with synthetic /s/ /b/ /f/ text', () => {
      const syntheticText = [
        '/s/',
        'Lyra Lands in Japan',
        'Lyra emerges from her pod in a Japanese field, disoriented and exhilarated. /b/',
        'She gazes at the city skyline cutting against the dark sky. /f/',
        'Extreme close on her wide violet eyes reflecting the city lights. /f/',
        'She takes her first steps on Earth. /b/',
        'Police vehicles converge on the field from every direction. /f/',
        'Sirens wail in the predawn silence.',
        '/s/',
        "Petey's Tailor Shop",
        "Petey stitches a dress late at night under warm lamp light. /b/",
        'He holds up the fabric. Light catches the thread. /f/',
        'The fabric shimmers with a gold undertone.',
      ].join('\n');

      const syntheticDb = new InMemoryPointDB();
      const syntheticEngine = new PointEngine(syntheticDb);
      const syntheticSource = 1;

      const parentId = syntheticDb.storePoint({
        sourceId: syntheticSource,
        parentId: null,
        pointClass: 'coarse',
        pointType: 'season',
        coarseLevel: 2,
        title: 'Test Season',
        ordinal: 0,
      });

      const created = syntheticEngine.parseProseToGrain(syntheticText, parentId, syntheticSource);

      const scenePoints = syntheticDb.getPointsBySource(syntheticSource, { pointType: 'scene' });
      const beatPoints = syntheticDb.getPointsBySource(syntheticSource, { pointType: 'beat' });
      const framePoints = syntheticDb.getPointsBySource(syntheticSource, { pointType: 'frame' });

      console.log('\n  ─── Synthetic Prose Parse ─────────────────────────────');
      console.log(`  Total created: ${created.length}`);
      console.log(`  Scenes: ${scenePoints.length}`);
      console.log(`  Beats:  ${beatPoints.length}`);
      console.log(`  Frames: ${framePoints.length}`);

      for (const s of scenePoints) {
        console.log(`  [SCENE] id=${s.id} "${s.title}"`);
        const beats = syntheticDb.getPointChildren(s.id);
        for (const b of beats) {
          console.log(`    [BEAT] "${b.title}"`);
          const frames = syntheticDb.getPointChildren(b.id);
          for (const f of frames) {
            const comps = syntheticDb.getFrameComponents(f.id);
            console.log(
              `      [FRAME] "${f.title}" → ${comps.length} components | prose: "${(f.prose ?? '').slice(0, 60)}"`,
            );
          }
        }
      }

      expect(scenePoints.length).toBeGreaterThanOrEqual(1);
      expect(beatPoints.length).toBeGreaterThanOrEqual(1);
      expect(framePoints.length).toBeGreaterThanOrEqual(1);
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP5 — Character-Point Association
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP5 — Character-Point Association', () => {
    it('reports character frequency across scene points', () => {
      const allChars = db.getAllCharacters();
      const charFrequency: Record<string, number> = {};
      for (const c of allChars) {
        charFrequency[c.character_name] = (charFrequency[c.character_name] ?? 0) + 1;
      }

      const sorted = Object.entries(charFrequency).sort(([, a], [, b]) => b - a);

      console.log('\n  ─── Character-Point Associations ──────────────────────');
      console.log(`  Total character links: ${allChars.length}`);
      console.log(`  Unique character names: ${sorted.length}`);
      console.log('\n  Top 20 characters by scene frequency:');
      for (const [name, count] of sorted.slice(0, 20)) {
        const bar = '█'.repeat(Math.min(count, 20));
        console.log(`  ${String(count).padStart(3)} ${bar} ${name}`);
      }

      const mainChars = ['Lyra', 'Petey', 'Lucy', 'Suzu', 'Guillian', 'Masles', 'Lyron', 'Wanatabe'];
      console.log('\n  Main character presence check:');
      for (const mc of mainChars) {
        const entry = sorted.find(([n]) => n.toLowerCase() === mc.toLowerCase());
        const status = entry ? `✓ found in ${entry[1]} scene(s)` : '✗ not linked';
        console.log(`  ${mc.padEnd(12)}: ${status}`);
      }

      sp.SP5 = {
        totalLinks: allChars.length,
        uniqueCharacters: sorted.length,
        characterFrequency: Object.fromEntries(sorted.slice(0, 30)),
      };

      expect(allChars.length).toBeGreaterThanOrEqual(0);
    });

    it('shows point→character table for first 8 scene points', () => {
      const scenePoints = db.getPointsBySource(sourceId, { pointType: 'scene' });

      console.log('\n  ─── Point → Characters (first 8) ─────────────────────');
      for (const sp of scenePoints.slice(0, 8)) {
        const chars = db.getPointCharacters(sp.id);
        const charStr = chars.map(c => c.character_name).join(', ') || '—';
        console.log(`  [${sp.id}] "${sp.title.slice(0, 50)}"`);
        console.log(`       → [${charStr}]`);
      }

      expect(true).toBe(true);
    });

    it('checks proper name extraction directly from raw text', () => {
      const names = extractProperNames(fixtureText, 2);
      const locations = extractLocationsFromText(fixtureText);
      const dialogues = extractDialogueFromQuotes(fixtureText);

      console.log('\n  ─── Direct Text Extraction ────────────────────────────');
      console.log(`  Proper names (min 2 mentions): ${names.length}`);
      console.log(`  Top 20: [${names.slice(0, 20).join(', ')}]`);
      console.log(`  Location settings: ${locations.length}`);
      console.log(`  First 10: [${locations.slice(0, 10).join(', ')}]`);
      console.log(`  Quoted dialogue lines: ${dialogues.length}`);
      for (const d of dialogues.slice(0, 5)) {
        console.log(
          `    ${d.character ?? '?'}: "${d.text.slice(0, 60)}" [${d.emotion}]`,
        );
      }

      expect(names.length).toBeGreaterThanOrEqual(0);
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP6 — Breadcrumb Chain Integrity
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP6 — Breadcrumb Chain Integrity', () => {
    it('verifies all points have breadcrumbs', () => {
      const allPoints = db.getPointsBySource(sourceId);
      const withBC = allPoints.filter(p => p.breadcrumb && p.breadcrumb.length > 0);
      const withoutBC = allPoints.filter(p => !p.breadcrumb || p.breadcrumb.length === 0);

      console.log('\n  ─── Breadcrumb Integrity ──────────────────────────────');
      console.log(`  Total points:        ${allPoints.length}`);
      console.log(`  With breadcrumb:     ${withBC.length}`);
      console.log(`  Without breadcrumb:  ${withoutBC.length}`);

      if (withoutBC.length > 0) {
        console.log('\n  Points missing breadcrumbs (first 5):');
        for (const p of withoutBC.slice(0, 5)) {
          console.log(
            `    [${p.id}] ${p.point_type} "${p.title.slice(0, 50)}" parent_id=${p.parent_id}`,
          );
        }
      }

      console.log('\n  Sample breadcrumb chains (first 5):');
      for (const p of withBC.slice(0, 5)) {
        console.log(`  [${p.id}] ${p.breadcrumb}`);
      }

      sp.SP6 = {
        totalPoints: allPoints.length,
        withBreadcrumb: withBC.length,
        withoutBreadcrumb: withoutBC.length,
        sampleBreadcrumbs: withBC.slice(0, 5).map(p => p.breadcrumb),
      };

      // All points should have a breadcrumb after rebuildBreadcrumbs
      expect(withoutBC.length).toBe(0);
    });

    it('verifies no orphaned points (missing parents)', () => {
      const allPoints = db.getPointsBySource(sourceId);
      const allIds = new Set(allPoints.map(p => p.id));

      const orphans = allPoints.filter(
        p => p.parent_id != null && !allIds.has(p.parent_id),
      );

      console.log(
        `\n  Parent-child integrity: ${allPoints.length} points, ${orphans.length} orphaned`,
      );
      if (orphans.length > 0) {
        for (const p of orphans.slice(0, 5)) {
          console.log(
            `    ORPHAN [${p.id}] ${p.point_type} "${p.title.slice(0, 50)}" missing parent=${p.parent_id}`,
          );
        }
      }

      expect(orphans.length).toBe(0);
    });

    it('validates breadcrumb depth is consistent', () => {
      const allPoints = db.getPointsBySource(sourceId);
      const depthMap: Record<number, string[]> = {};

      for (const p of allPoints) {
        const depth = (p.breadcrumb ?? '').split(' > ').length;
        if (!depthMap[depth]) depthMap[depth] = [];
        depthMap[depth].push(`[${p.id}] ${p.point_type}`);
      }

      console.log('\n  Breadcrumb depth distribution:');
      for (const [depth, pts] of Object.entries(depthMap).sort(
        (a, b) => Number(a[0]) - Number(b[0]),
      )) {
        console.log(`  Depth ${depth}: ${pts.length} points (e.g. ${pts[0]})`);
      }

      expect(Object.keys(depthMap).length).toBeGreaterThanOrEqual(1);
    });
  });

  // ══════════════════════════════════════════════════════════════════════════
  // SP7 — Event Inference Structure
  // ══════════════════════════════════════════════════════════════════════════

  describe('SP7 — Event Inference Structure', () => {
    it('shows Grok event inference prompt format', () => {
      const systemPrompt =
        "You are a narrative analyst and cinematographer's assistant. " +
        'You extract structured story beats, scenes, and camera-ready frames ' +
        'from source material for pre-production planning.';

      const userPromptTemplate =
        'Analyze this narrative source material and extract:\n\n' +
        '1. STORY POINTS - key plot beats and turning points\n' +
        '2. SCENES - distinct visual scenes that could be illustrated\n' +
        '3. FRAMES - specific camera-ready moments within scenes\n\n' +
        'For each item return:\n' +
        '- type: point/scene/frame\n' +
        '- title: short descriptive title\n' +
        '- description: 1-2 sentence visual description\n' +
        '- characters_present: list of character names involved\n' +
        '- location: where it takes place\n' +
        '- mood: emotional tone\n' +
        '- time: when in the story timeline\n\n' +
        'Return as a JSON array. Return ONLY valid JSON — no markdown fences, no commentary.\n\n' +
        'SOURCE MATERIAL:\n[FULL TEXT]';

      const estimatedPromptLen = userPromptTemplate.length + fixtureText.length;

      const exampleOutput: NarrativeEvent[] = [
        {
          type: 'point',
          title: "Earth's First Off-World Contact",
          description:
            'Dr. Wanatabe of Saber Industries makes history establishing the first off-world communication, connecting Earth to the Magla Coalition relay network.',
          characters_present: ['Dr. Wanatabe', 'Lyra', 'Captain Lyron'],
          location: 'Saber Industries HQ',
          mood: 'epic',
          time: 'Season 1 Opening',
        },
        {
          type: 'scene',
          title: 'Lyra Leaps from the Armada Ship',
          description:
            "Lyra, overwhelmed by anxiety, launches ahead of schedule in a small pod, streaking through Earth's atmosphere toward Japan.",
          characters_present: ['Lyra'],
          location: 'Earth orbit → Japan',
          mood: 'dramatic',
          time: 'Episode 1',
        },
        {
          type: 'frame',
          title: 'Pod Impact',
          description:
            'The pod slams into a Japanese rice field at dawn, steam rising from the crater as Lyra climbs out.',
          characters_present: ['Lyra'],
          location: 'Rural Japan',
          mood: 'mysterious',
          time: 'Episode 1',
        },
      ];

      console.log('\n  ─── Grok Event Inference Prompt ───────────────────────');
      console.log(`  System: "${systemPrompt.slice(0, 100)}..."`);
      console.log(`  Prompt length estimate: ~${estimatedPromptLen.toLocaleString()} chars`);
      console.log(`  Fixture length: ${fixtureText.length.toLocaleString()} chars`);
      console.log('\n  Example expected output (3 events):');
      for (const ev of exampleOutput) {
        console.log(
          `  [${ev.type!.toUpperCase()}] "${ev.title}" | mood: ${ev.mood} | chars: [${(ev.characters_present ?? []).join(', ')}]`,
        );
      }

      sp.SP7 = {
        systemPromptLength: systemPrompt.length,
        estimatedPromptLength: estimatedPromptLen,
        fixtureLengthChars: fixtureText.length,
        exampleEventCount: exampleOutput.length,
      };

      expect(estimatedPromptLen).toBeGreaterThan(0);
    });

    it('scans for prior Grok JSON output files', () => {
      const candidatePaths = [
        join(
          __dirname,
          '../../reference/glyphic_rag/output/event_inference/inter_knotted_events.json',
        ),
        join(
          __dirname,
          '../../reference/output/event_inference/inter_knotted_events.json',
        ),
        join(__dirname, '../../output/event_inference/inter_knotted_events.json'),
        join(__dirname, '../../reference/glyphic_rag/inter_knotted_events.json'),
      ];

      let priorEvents: NarrativeEvent[] | null = null;
      let foundPath = '';

      for (const p of candidatePaths) {
        if (existsSync(p)) {
          console.log(`\n  ► Found prior Grok output: ${p}`);
          try {
            priorEvents = JSON.parse(readFileSync(p, 'utf-8')) as NarrativeEvent[];
            foundPath = p;
          } catch (e) {
            console.log(`    Parse error: ${e}`);
          }
          break;
        }
      }

      console.log('\n  ─── Prior Grok Output Search ──────────────────────────');
      if (priorEvents && Array.isArray(priorEvents)) {
        const typeCounts: Record<string, number> = {};
        for (const ev of priorEvents) {
          const t = ev.type ?? 'unknown';
          typeCounts[t] = (typeCounts[t] ?? 0) + 1;
        }
        console.log(`  Found at: ${foundPath}`);
        console.log(`  Total events: ${priorEvents.length}`);
        console.log(`  By type: ${JSON.stringify(typeCounts)}`);
        console.log('\n  Sample events:');
        for (const ev of priorEvents.slice(0, 5)) {
          console.log(
            `    [${(ev.type ?? '?').toUpperCase()}] "${ev.title}" | chars: [${(ev.characters_present ?? []).join(', ')}]`,
          );
        }

        (sp.SP7 as Record<string, unknown>).priorGrokOutputFound = true;
        (sp.SP7 as Record<string, unknown>).priorGrokEventCount = priorEvents.length;
        (sp.SP7 as Record<string, unknown>).priorGrokTypeCounts = typeCounts;
      } else {
        console.log(
          '  No prior Grok output found. Expected at:\n' +
            candidatePaths.map(p => `    ${p}`).join('\n'),
        );
        console.log(
          '\n  ► To generate: run reference/glyphic_rag/grok_event_inference_test.py',
        );
        (sp.SP7 as Record<string, unknown>).priorGrokOutputFound = false;
        (sp.SP7 as Record<string, unknown>).priorGrokEventCount = null;
      }

      // Compare parser vs expected Grok output
      console.log('\n  ─── Parser vs Grok Gap Analysis ───────────────────────');
      console.log(`  Scene parser scenes:    ${scenes.length}`);
      console.log(`  Expected Grok scenes:   ~10–30 (reference test baseline)`);
      console.log(`  Expected Grok frames:   ~30–80 (reference test baseline)`);
      if (priorEvents) {
        const priorScenes = priorEvents.filter(e => e.type === 'scene').length;
        const priorFrames = priorEvents.filter(e => e.type === 'frame').length;
        const priorPoints = priorEvents.filter(e => e.type === 'point').length;
        console.log(`  Actual Grok points:     ${priorPoints}`);
        console.log(`  Actual Grok scenes:     ${priorScenes}`);
        console.log(`  Actual Grok frames:     ${priorFrames}`);
      }

      expect(true).toBe(true);
    });
  });

  // ──────────────────────────────────────────────────────────────────────────
  // Output: Write JSON + Markdown Reports
  // ──────────────────────────────────────────────────────────────────────────

  afterAll(() => {
    mkdirSync(OUTPUT_DIR, { recursive: true });
    mkdirSync(DOCS_DIR, { recursive: true });

    const allPoints = db.getPointsBySource(sourceId);
    const gtFound = groundTruthScores.filter(s => s.found).length;

    // ── JSON Report ──────────────────────────────────────────────────────────
    const jsonReport = {
      source: 'inter-knotted-s1.linted.txt',
      fixture: FIXTURE_PATH,
      generated: new Date().toISOString(),
      format,
      sceneCount: scenes.length,
      groundTruth: {
        total: GROUND_TRUTH.length,
        found: gtFound,
        coveragePct: Math.round((gtFound / GROUND_TRUTH.length) * 100),
        details: groundTruthScores.map(({ gt, found, sceneNumbers }) => ({
          id: gt.id,
          label: gt.label,
          found,
          sceneNumbers,
        })),
      },
      hierarchy: {
        totalPoints: allPoints.length,
        tierPoints: allPoints.filter(p => p.point_class === 'coarse').length,
        grainPoints: allPoints.filter(p => p.point_class === 'grain').length,
        scenePoints: allPoints.filter(p => p.point_type === 'scene').length,
        beatPoints: allPoints.filter(p => p.point_type === 'beat').length,
        framePoints: allPoints.filter(p => p.point_type === 'frame').length,
        ingestCounts: ingestResult?.counts,
      },
      samplingPoints: sp,
      sceneInventory: scenes.map(s => ({
        number: s.scene_number,
        heading: s.scene_heading,
        location: s.location,
        time: s.time_of_day,
        characters: s.characters_present,
        mood: s.mood_keywords,
        actionSummary: (s.action_description ?? '').slice(0, 100),
      })),
      pointTree: allPoints.map(p => ({
        id: p.id,
        parentId: p.parent_id,
        class: p.point_class,
        type: p.point_type,
        coarseLevel: p.coarse_level,
        grain: p.grain_level,
        title: p.title,
        breadcrumb: p.breadcrumb,
        characters: db.getPointCharacters(p.id).map(c => c.character_name),
        glyphs: db.getPointGlyphChain(p.id),
      })),
    };

    writeFileSync(REPORT_JSON, JSON.stringify(jsonReport, null, 2), 'utf-8');
    console.log(`\n  ► JSON report → ${REPORT_JSON}`);

    // ── Markdown Report ──────────────────────────────────────────────────────
    const sp2 = (sp.SP2 ?? {}) as Record<string, unknown>;
    const sp3 = (sp.SP3 ?? {}) as Record<string, unknown>;
    const sp4 = (sp.SP4 ?? {}) as Record<string, unknown>;
    const sp5 = (sp.SP5 ?? {}) as Record<string, unknown>;
    const sp6 = (sp.SP6 ?? {}) as Record<string, unknown>;
    const sp7 = (sp.SP7 ?? {}) as Record<string, unknown>;

    const gtTable = groundTruthScores
      .map(
        ({ gt, found, sceneNumbers }) =>
          `| ${gt.id} | ${gt.label} | ${found ? '✓' : '✗'} | ${sceneNumbers.join(', ') || '—'} |`,
      )
      .join('\n');

    const sceneTable = scenes
      .map(
        s =>
          `| ${s.scene_number} | ${(s.scene_heading ?? '').slice(0, 40)} | ${s.location.slice(0, 25)} | ${s.characters_present.slice(0, 3).join(', ')} | ${s.mood_keywords.slice(0, 2).join(', ')} | ${(s.action_description ?? '').slice(0, 70).replace(/\|/g, '/')} |`,
      )
      .join('\n');

    const charFreqObj = (sp5.characterFrequency ?? {}) as Record<string, number>;
    const charRows = Object.entries(charFreqObj)
      .sort(([, a], [, b]) => b - a)
      .slice(0, 20)
      .map(([name, count]) => `| ${name} | ${count} |`)
      .join('\n');

    const md = `# Point Discovery Report — Inter Knotted S1

Generated: ${new Date().toISOString()}
Fixture: \`${FIXTURE_PATH}\`

---

## Executive Summary

| Metric | Value |
|---|---|
| Format Detected | \`${format}\` |
| Scenes Parsed | ${scenes.length} |
| Total Points Created | ${allPoints.length} |
| Coarse Points (CP3/CP2/CP1) | ${allPoints.filter(p => p.point_class === 'coarse').length} |
| Grain Points (GP1/GP2/GP3) | ${allPoints.filter(p => p.point_class === 'grain').length} |
| Ground Truth Coverage | ${gtFound}/${GROUND_TRUTH.length} (${Math.round((gtFound / GROUND_TRUTH.length) * 100)}%) |
| Orphaned Points | ${sp6.orphanedPoints ?? 0} |
| Points w/ Breadcrumb | ${sp6.withBreadcrumb ?? 0}/${sp6.totalPoints ?? allPoints.length} |

---

## SP1 — Scene Parser Granularity

Format detected: **${format}**
Total scenes parsed: **${scenes.length}**

### Scene Inventory

| # | Heading | Location | Characters | Mood | Action (first 70 chars) |
|---|---|---|---|---|---|
${sceneTable}

### Ground Truth Coverage

| ID | Story Point | Found | Scene Numbers |
|---|---|---|---|
${gtTable}

**Coverage: ${gtFound}/${GROUND_TRUTH.length} (${Math.round((gtFound / GROUND_TRUTH.length) * 100)}%)**

---

## SP2 — Raw Text Structure Detection

| Marker Type | Count |
|---|---|
| Total lines | ${sp2.totalLines ?? '?'} |
| Non-empty lines | ${sp2.nonEmptyLines ?? '?'} |
| Episode header lines | ${sp2.episodeHeaderLines ?? '?'} |
| Episode refs (unique) | ${((sp2.episodeRefsUnique ?? []) as string[]).length} |
| ALL-CAPS short lines | ${sp2.allCapsLines ?? '?'} |
| Transition phrases | ${sp2.transitionPhrases ?? '?'} |
| Paragraph blocks (\\n\\n) | ${sp2.paragraphBlocks ?? '?'} |
| Triple-newline blocks | ${sp2.tripleNewlineBlocks ?? '?'} |
| Scene parser scenes | ${sp2.parserSceneCount ?? scenes.length} |

Episode references found: \`${((sp2.episodeRefsUnique ?? []) as string[]).join(', ') || 'none'}\`

---

## SP3 — Point Hierarchy

| Level | Type | Count |
|---|---|---|
| CP3 | Series | 1 |
| CP2 | Season | 1 |
| GP1 | Scenes | ${sp3.scenePoints ?? 0} |
| GP2 | Beats | ${sp3.beatPoints ?? 0} |
| GP3 | Frames | ${sp3.framePoints ?? 0} |
| **Total** | | **${sp3.totalPoints ?? allPoints.length}** |

Ingest result: \`${JSON.stringify(ingestResult?.counts ?? {})}\`

---

## SP4 — Prose Markers (/s/ /b/ /f/)

| Marker | Count | Status |
|---|---|---|
| /s/ scene | ${sp4.sceneMarkerCount ?? 0} | ${sp4.hasSceneMarkers ? '✓ PRESENT' : '✗ ABSENT'} |
| /b/ beat | ${sp4.beatMarkerCount ?? 0} | ${sp4.hasBeatMarkers ? '✓ PRESENT' : '✗ ABSENT'} |
| /f/ frame | ${sp4.frameMarkerCount ?? 0} | ${sp4.hasFrameMarkers ? '✓ PRESENT' : '✗ ABSENT'} |

**Assessment:** ${sp4.assessment}

${!sp4.hasSceneMarkers ? '> **Transform required**: Inject `/s/` markers at scene boundaries before calling `parseProseToGrain()`.' : '> Prose markers present — `parseProseToGrain()` can process this text directly.'}

---

## SP5 — Character-Point Association

Total character-point links: **${sp5.totalLinks ?? 0}**
Unique characters: **${sp5.uniqueCharacters ?? 0}**

### Top 20 Characters by Scene Frequency

| Character | Scenes |
|---|---|
${charRows || '| — | — |'}

---

## SP6 — Breadcrumb Chain Integrity

| Metric | Count |
|---|---|
| Total points | ${sp6.totalPoints ?? allPoints.length} |
| With breadcrumb | ${sp6.withBreadcrumb ?? 0} |
| Without breadcrumb | ${sp6.withoutBreadcrumb ?? 0} |
| Orphaned points | ${sp6.orphanedPoints ?? 0} |

Sample breadcrumbs:
${((sp6.sampleBreadcrumbs ?? []) as string[]).map(b => `- \`${b}\``).join('\n') || '- (none yet)'}

---

## SP7 — Event Inference Structure

| Metric | Value |
|---|---|
| Fixture length | ${sp7.fixtureLengthChars?.toLocaleString() ?? fixtureText.length.toLocaleString()} chars |
| Estimated Grok prompt | ~${(sp7.estimatedPromptLength as number)?.toLocaleString() ?? '?'} chars |
| Prior Grok output found | ${sp7.priorGrokOutputFound ? 'Yes' : 'No'} |
| Prior Grok event count | ${sp7.priorGrokEventCount ?? 'N/A'} |

${sp7.priorGrokOutputFound ? `Prior Grok events by type: \`${JSON.stringify(sp7.priorGrokTypeCounts)}\`` : '> No prior Grok output found. Run `reference/glyphic_rag/grok_event_inference_test.py` to generate.'}

### Expected Event Schema

\`\`\`json
{
  "type": "point | scene | frame",
  "title": "Short descriptive title",
  "description": "1-2 sentence visual description",
  "characters_present": ["CharA", "CharB"],
  "location": "Where it takes place",
  "mood": "dramatic | epic | mysterious | ...",
  "time": "Episode N / Season position"
}
\`\`\`

---

_Generated by \`test/point-discovery/probe.test.ts\`_
`;

    writeFileSync(REPORT_MD, md, 'utf-8');
    console.log(`  ► Markdown report → ${REPORT_MD}`);
  });
});
