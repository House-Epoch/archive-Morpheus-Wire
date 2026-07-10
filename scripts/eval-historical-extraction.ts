/**
 * Historical extraction quality comparison.
 *
 * Materializes extraction modules from meaningful git milestones into
 * isolated sandboxes, runs the same fixtures + ground truth, and writes
 * a scorecard so we can train/improve current ingestion.
 *
 * Usage: npx tsx scripts/eval-historical-extraction.ts
 *
 * Optional: HIST_COMMITS=sha1,sha2  to override the default milestone set.
 */
import { execSync } from 'child_process';
import {
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath, pathToFileURL } from 'url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, '..');
const SANDBOX_ROOT = join(ROOT, 'test', 'extraction', 'historical', '_sandboxes');
const OUT_DIR = join(ROOT, 'test', 'extraction', 'output');

// ─── Milestone versions with meaningful extraction diffs ────────────────────

interface Milestone {
  /** Short label for reports */
  id: string;
  /** git rev (sha or HEAD) */
  rev: string;
  /** Human summary of what changed */
  note: string;
}

const DEFAULT_MILESTONES: Milestone[] = [
  {
    id: 'v1-context-engine',
    rev: '0ef0e3c',
    note: 'Initial context_engine + two-phase bootstrap (baseline fast-extract)',
  },
  {
    id: 'v2-pipeline-overhaul',
    rev: '8b55d51',
    note: 'Entity gate in UI, scene regex fixes, script-linter, scene-normalizer',
  },
  {
    id: 'v3-pre-rehaul-checkpoint',
    rev: 'ee80fc0',
    note: 'Checkpoint before extraction rehaul + grok consensus + pronoun normalizer',
  },
  {
    id: 'v4-phase-e-extract',
    rev: '3528ec5',
    note: 'Phase E extraction improvements + expanded graph-builder',
  },
  {
    id: 'v5-document-harden',
    rev: 'cae9256',
    note: 'Harden entity extraction for document scripts (major fast-extract growth)',
  },
  {
    id: 'v6-grok-verifier',
    rev: 'edf7efc',
    note: 'Grok validation pass for entity extraction (LLM path; deterministic still available)',
  },
  {
    id: 'v7-deterministic-gate',
    rev: '178b924',
    note: 'Restore deterministic gate + prose stoplist + chapter-aware parser',
  },
  {
    id: 'v8-worktree',
    rev: 'worktree',
    note: 'Current working tree (including uncommitted extraction fixes)',
  },
];

// Files needed for pure deterministic ingest (no LLM).
const CORE_FILES = [
  'src/context_engine/types.ts',
  'src/context_engine/extraction/scene-parser.ts',
  'src/context_engine/extraction/fast-extract.ts',
  'src/context_engine/extraction/resolve-pipeline.ts',
  'src/context_engine/enrichment/graph-builder.ts',
];

const OPTIONAL_FILES = [
  'src/context_engine/extraction/deterministic-entity-gate.ts',
  'src/context_engine/extraction/patterns.ts',
  'src/context_engine/extraction/dialogue-parser.ts',
];

// ─── Ground truth cases ──────────────────────────────────────────────────────

interface GtCase {
  id: string;
  path: string;
  projectTitle: string;
  characters: string[];
  locations: string[];
  factions: string[];
  mustNot: string[];
}

function resolvePath(...candidates: string[]): string | null {
  for (const p of candidates) {
    if (existsSync(p)) return p;
  }
  return null;
}

function buildCases(): GtCase[] {
  const cases: GtCase[] = [];

  const ep1 = resolvePath(
    'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
    join(ROOT, 'test-scripts', 'ep1.txt'),
    join(ROOT, 'archived', 'poc', 'testscripts', 'ep1.txt'),
  );
  if (ep1) {
    cases.push({
      id: 'ep1-prose',
      path: ep1,
      projectTitle: 'Inter Knotted',
      characters: ['Lyra', 'Petey', 'Lyron', 'Masles', 'Ssiwo', 'Watanabe'],
      locations: ['Earth', 'Japan', 'Tokyo', 'Starlight Weaver'],
      factions: ['Magla Coalition'],
      mustNot: [
        'Tonight', 'Thirty', 'Wait', 'Three', 'Six', 'Hello', 'World',
        'Japanese', 'Thank', 'Yes', 'Can', 'Way', 'Well', 'Though',
      ],
    });
  }

  const meridian = join(ROOT, 'test-scripts', 'master-seed-test.fountain');
  if (existsSync(meridian)) {
    cases.push({
      id: 'meridian-fountain',
      path: meridian,
      projectTitle: 'Meridian',
      characters: ['Vasquez', 'Kessler', 'Rook', 'Tanaka', 'Osei'],
      locations: ['Meridian Station', 'Underdeck', 'Southern Reach'],
      factions: [],
      mustNot: ['Tonight', 'Options', 'Silence', 'Because'],
    });
  }

  const nightBus = join(ROOT, 'test-scripts', 'short-night-bus.fountain');
  if (existsSync(nightBus)) {
    cases.push({
      id: 'night-bus-fountain',
      path: nightBus,
      projectTitle: 'Night Bus',
      characters: ['Maya', 'Jordan', 'Alvarez', 'Holt'],
      locations: ['Harbor Station', 'Pike'],
      factions: [],
      mustNot: ['Tonight', 'Great', 'Thank'],
    });
  }

  const flower = join(ROOT, 'archived', 'poc', 'scripts', 'pitch-flower-courtesan.md');
  if (existsSync(flower)) {
    cases.push({
      id: 'flower-courtesan-pitch',
      path: flower,
      projectTitle: 'Flower Courtesan',
      characters: ['Mei', 'Lin', 'Chou', 'Zhao', 'Min Zhu'],
      locations: ['Lu Xian', 'Flower Shop'],
      factions: [],
      mustNot: ['Tonight', 'Freedom'],
    });
  }

  const lore = resolvePath(
    'C:/Users/Nikoles/Dropbox/Inter_Knotted/lore.txt',
    join(ROOT, 'test-scripts', 'lore.txt'),
  );
  if (lore) {
    cases.push({
      id: 'inter-knotted-lore',
      path: lore,
      projectTitle: 'Inter Knotted',
      characters: ['Lyra', 'Petey'],
      locations: ['Earth'],
      factions: ['Magla'],
      mustNot: ['Tonight', 'Summary', 'Outline'],
    });
  }

  return cases;
}

// ─── Scoring helpers ─────────────────────────────────────────────────────────

function norm(s: string): string {
  return s
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function matchName(
  target: string,
  entities: { name: string; aliases?: string[] }[],
): { hit: boolean; as?: string } {
  const t = norm(target);
  for (const e of entities) {
    const surfaces = [e.name, ...(e.aliases ?? [])].map(norm);
    if (surfaces.includes(t)) return { hit: true, as: e.name };
    if (surfaces.some((s) => s.includes(t) || t.includes(s))) return { hit: true, as: e.name };
  }
  return { hit: false };
}

function isGtMatch(
  entity: { name: string; aliases?: string[] },
  gtAll: string[],
): boolean {
  const surfaces = [entity.name, ...(entity.aliases ?? [])].map(norm);
  for (const g of gtAll) {
    const gn = norm(g);
    if (surfaces.some((s) => s === gn || s.includes(gn) || gn.includes(s))) return true;
  }
  return false;
}

interface CaseScore {
  caseId: string;
  format: string;
  sceneCount: number;
  fastCount: number;
  finalCount: number;
  pathUsed: 'gated' | 'resolve' | 'fast';
  charRecall: number;
  locRecall: number;
  factionRecall: number;
  overallRecall: number;
  precision: number;
  f1: number;
  foundChars: string[];
  missedChars: string[];
  foundLocs: string[];
  missedLocs: string[];
  foundFactions: string[];
  missedFactions: string[];
  noiseLeaked: string[];
  falsePositives: string[];
  elapsedMs: number;
  error?: string;
  finalEntities: { name: string; type: string; mentions: number }[];
}

interface VersionReport {
  id: string;
  rev: string;
  resolvedRev: string;
  note: string;
  hasGate: boolean;
  cases: CaseScore[];
  macro: {
    avgF1: number;
    avgPrecision: number;
    avgRecall: number;
    avgCharRecall: number;
    totalNoiseLeaks: number;
    casesOk: number;
    casesFailed: number;
  };
  error?: string;
}

// ─── Materialize historical sandboxes ────────────────────────────────────────

function gitShow(rev: string, path: string): string | null {
  // Working tree / uncommitted improvements: read from disk, not last commit.
  if (rev === 'HEAD' || rev === 'worktree' || rev === 'WORKING') {
    const abs = join(ROOT, path);
    if (existsSync(abs)) return readFileSync(abs, 'utf-8');
    return null;
  }
  try {
    return execSync(`git show ${rev}:${path}`, {
      cwd: ROOT,
      encoding: 'utf-8',
      maxBuffer: 20 * 1024 * 1024,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
  } catch {
    return null;
  }
}

function gitRevParse(rev: string): string {
  if (rev === 'worktree' || rev === 'WORKING') {
    try {
      const head = execSync('git rev-parse HEAD', { cwd: ROOT, encoding: 'utf-8' }).trim();
      return `${head}+worktree`;
    } catch {
      return 'worktree';
    }
  }
  return execSync(`git rev-parse ${rev}`, { cwd: ROOT, encoding: 'utf-8' }).trim();
}

function materialize(milestone: Milestone): { dir: string; hasGate: boolean } {
  const dir = join(SANDBOX_ROOT, milestone.id);
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(join(dir, 'src', 'context_engine', 'extraction'), { recursive: true });
  mkdirSync(join(dir, 'src', 'context_engine', 'enrichment'), { recursive: true });

  for (const rel of CORE_FILES) {
    const content = gitShow(milestone.rev, rel);
    if (!content) throw new Error(`Missing required ${rel} at ${milestone.rev}`);
    writeFileSync(join(dir, rel), content, 'utf-8');
  }

  let hasGate = false;
  for (const rel of OPTIONAL_FILES) {
    const content = gitShow(milestone.rev, rel);
    if (content) {
      writeFileSync(join(dir, rel), content, 'utf-8');
      if (rel.includes('deterministic-entity-gate')) hasGate = true;
    }
  }

  // Minimal package marker so tooling is less confused; imports are relative.
  writeFileSync(
    join(dir, 'package.json'),
    JSON.stringify({ type: 'module', name: `hist-${milestone.id}` }, null, 2),
    'utf-8',
  );

  return { dir, hasGate };
}

// ─── Run one version on one case ─────────────────────────────────────────────

type ExtractModule = {
  parseScriptAuto: (text: string) => [string, Array<{
    scene_number: number;
    characters_present?: string[];
    location?: string;
    raw_text?: string;
    action_description?: string;
  }>];
  fastExtractEntities: (
    scenes: unknown[],
    rawText: string,
    projectTitle?: string,
  ) => Array<{
    name: string;
    suggestedType: string;
    mentionCount: number;
    confidence: number;
    scenes: number[];
    aliases?: string[];
  }>;
  runResolve: (
    candidates: Array<{
      name: string;
      mentionCount: number;
      contexts: string[];
      entityType: string;
    }>,
    rawText: string,
    opts: { minMentions: number; confirmThreshold: number; graphEdges: Record<string, Set<string>> },
  ) => {
    confirmed: Array<{ name: string; deducedType: string; confidence?: number; mentionCount?: number }>;
  };
  buildGraph: (scenes: unknown[]) => { edges: Array<{ source: string; target: string }> };
  gateEntitiesDeterministic?: (
    rawText: string,
    seeds: Array<{
      name: string;
      entityType: 'character' | 'location' | 'faction' | 'prop' | 'world';
      mentionCount: number;
      confidence: number;
      aliases?: string[];
    }>,
  ) => {
    seeds: Array<{
      name: string;
      entityType: string;
      mentionCount: number;
      confidence: number;
      aliases?: string[];
    }>;
  };
};

async function loadModules(dir: string, hasGate: boolean): Promise<ExtractModule> {
  const sceneParser = await import(
    pathToFileURL(join(dir, 'src/context_engine/extraction/scene-parser.ts')).href + `?t=${Date.now()}`
  );
  const fastExtract = await import(
    pathToFileURL(join(dir, 'src/context_engine/extraction/fast-extract.ts')).href + `?t=${Date.now()}`
  );
  const resolve = await import(
    pathToFileURL(join(dir, 'src/context_engine/extraction/resolve-pipeline.ts')).href + `?t=${Date.now()}`
  );
  const graph = await import(
    pathToFileURL(join(dir, 'src/context_engine/enrichment/graph-builder.ts')).href + `?t=${Date.now()}`
  );

  let gate: ExtractModule['gateEntitiesDeterministic'];
  if (hasGate) {
    const gateMod = await import(
      pathToFileURL(join(dir, 'src/context_engine/extraction/deterministic-entity-gate.ts')).href +
        `?t=${Date.now()}`
    );
    gate = gateMod.gateEntitiesDeterministic;
  }

  return {
    parseScriptAuto: sceneParser.parseScriptAuto,
    fastExtractEntities: fastExtract.fastExtractEntities,
    runResolve: resolve.runResolve,
    buildGraph: graph.buildGraph,
    gateEntitiesDeterministic: gate,
  };
}

async function scoreCase(mod: ExtractModule, c: GtCase, hasGate: boolean): Promise<CaseScore> {
  const t0 = Date.now();
  const rawText = readFileSync(c.path, 'utf-8');
  const [format, scenes] = mod.parseScriptAuto(rawText);
  const fast = mod.fastExtractEntities(scenes, rawText, c.projectTitle);

  let pathUsed: CaseScore['pathUsed'] = 'fast';
  let final: Array<{ name: string; entityType: string; mentionCount: number; confidence: number; aliases?: string[] }> = [];

  try {
    const rawGraph = mod.buildGraph(scenes);
    const graphEdges: Record<string, Set<string>> = {};
    for (const edge of rawGraph.edges) {
      if (!graphEdges[edge.source]) graphEdges[edge.source] = new Set();
      if (!graphEdges[edge.target]) graphEdges[edge.target] = new Set();
      graphEdges[edge.source].add(edge.target);
      graphEdges[edge.target].add(edge.source);
    }

    const resolveResult = mod.runResolve(
      fast.map((e) => ({
        name: e.name,
        mentionCount: e.mentionCount,
        contexts: [] as string[],
        entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
      })),
      rawText,
      { minMentions: 2, confirmThreshold: 0.65, graphEdges },
    );

    const confirmed = resolveResult.confirmed.filter(
      (x) => x.deducedType !== 'noise' && x.deducedType !== 'partial',
    );

    const seeds = (confirmed.length > 0 ? confirmed : fast).map((item) => {
      const name = item.name;
      const fastHit = fast.find((f) => f.name.toLowerCase() === name.toLowerCase());
      const typeRaw =
        'deducedType' in item && typeof (item as { deducedType?: string }).deducedType === 'string'
          ? (item as { deducedType: string }).deducedType
          : (fastHit?.suggestedType ?? 'character');
      const entityType =
        typeRaw === 'location' || typeRaw === 'faction' || typeRaw === 'prop' || typeRaw === 'world'
          ? typeRaw
          : 'character';
      return {
        name,
        entityType: entityType as 'character' | 'location' | 'faction' | 'prop' | 'world',
        mentionCount:
          fastHit?.mentionCount ??
          ('mentionCount' in item ? Number((item as { mentionCount?: number }).mentionCount ?? 2) : 2),
        confidence:
          'confidence' in item && typeof (item as { confidence?: number }).confidence === 'number'
            ? (item as { confidence: number }).confidence
            : (fastHit?.confidence ?? 0.7),
        aliases: fastHit?.aliases ?? [],
      };
    });

    // Re-inject structural locations from fast-extract (mirrors bootstrap stability fix)
    const seedKeys = new Set(seeds.map((s) => s.name.toLowerCase()));
    const structuralLocRe =
      /\b(station|street|avenue|road|bridge|harbor|harbour|shop|park|deck|hold|bus|brothel|airport|hospital|temple|palace|market|plaza|square)\b/i;
    for (const e of fast) {
      if (e.suggestedType !== 'location') continue;
      if (seedKeys.has(e.name.toLowerCase())) continue;
      if (!e.name.includes(' ') && !structuralLocRe.test(e.name)) continue;
      if (!structuralLocRe.test(e.name) && e.mentionCount < 2) continue;
      seeds.push({
        name: e.name,
        entityType: 'location',
        mentionCount: Math.max(e.mentionCount, 2),
        confidence: Math.max(e.confidence, 0.75),
        aliases: e.aliases ?? [],
      });
      seedKeys.add(e.name.toLowerCase());
    }

    if (hasGate && mod.gateEntitiesDeterministic) {
      const gated = mod.gateEntitiesDeterministic(rawText, seeds);
      final = gated.seeds.map((s) => ({
        name: s.name,
        entityType: s.entityType,
        mentionCount: s.mentionCount,
        confidence: s.confidence,
        aliases: s.aliases,
      }));
      pathUsed = 'gated';
    } else {
      final = seeds;
      pathUsed = confirmed.length > 0 ? 'resolve' : 'fast';
    }
  } catch (err) {
    // Fall back to raw fast entities if resolve/graph fails on older shapes
    final = fast.map((e) => ({
      name: e.name,
      entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
      mentionCount: e.mentionCount,
      confidence: e.confidence,
      aliases: e.aliases,
    }));
    pathUsed = 'fast';
    const elapsedMs = Date.now() - t0;
    return finishScore(c, format, scenes.length, fast.length, final, pathUsed, elapsedMs, String(err));
  }

  const elapsedMs = Date.now() - t0;
  return finishScore(c, format, scenes.length, fast.length, final, pathUsed, elapsedMs);
}

function finishScore(
  c: GtCase,
  format: string,
  sceneCount: number,
  fastCount: number,
  final: Array<{ name: string; entityType: string; mentionCount: number; confidence: number; aliases?: string[] }>,
  pathUsed: CaseScore['pathUsed'],
  elapsedMs: number,
  error?: string,
): CaseScore {
  const foundChars: string[] = [];
  const missedChars: string[] = [];
  for (const ch of c.characters) {
    const m = matchName(ch, final);
    if (m.hit) foundChars.push(ch);
    else missedChars.push(ch);
  }
  const foundLocs: string[] = [];
  const missedLocs: string[] = [];
  for (const loc of c.locations) {
    const m = matchName(loc, final);
    if (m.hit) foundLocs.push(loc);
    else missedLocs.push(loc);
  }
  const foundFactions: string[] = [];
  const missedFactions: string[] = [];
  for (const f of c.factions) {
    const m = matchName(f, final);
    if (m.hit) foundFactions.push(f);
    else missedFactions.push(f);
  }

  const gtAll = [...c.characters, ...c.locations, ...c.factions];
  const foundAll = new Set([...foundChars, ...foundLocs, ...foundFactions]);
  let tp = 0;
  let fp = 0;
  const falsePositives: string[] = [];
  for (const e of final) {
    if (isGtMatch(e, gtAll)) tp += 1;
    else {
      fp += 1;
      falsePositives.push(`${e.name} (${e.entityType}, m=${e.mentionCount})`);
    }
  }
  // precision/recall against unique GT coverage (recall) + entity-level precision
  const precision = tp + fp === 0 ? 0 : tp / (tp + fp);
  const overallRecall = gtAll.length === 0 ? 1 : foundAll.size / gtAll.length;
  const f1 = precision + overallRecall === 0 ? 0 : (2 * precision * overallRecall) / (precision + overallRecall);

  const noiseLeaked = c.mustNot.filter((n) =>
    final.some((e) => norm(e.name) === norm(n)),
  );

  return {
    caseId: c.id,
    format,
    sceneCount,
    fastCount,
    finalCount: final.length,
    pathUsed,
    charRecall: c.characters.length === 0 ? 1 : foundChars.length / c.characters.length,
    locRecall: c.locations.length === 0 ? 1 : foundLocs.length / c.locations.length,
    factionRecall: c.factions.length === 0 ? 1 : foundFactions.length / c.factions.length,
    overallRecall,
    precision,
    f1,
    foundChars,
    missedChars,
    foundLocs,
    missedLocs,
    foundFactions,
    missedFactions,
    noiseLeaked,
    falsePositives: falsePositives.slice(0, 25),
    elapsedMs,
    error,
    finalEntities: final.map((e) => ({
      name: e.name,
      type: e.entityType,
      mentions: e.mentionCount,
    })),
  };
}

// ─── Main ────────────────────────────────────────────────────────────────────

async function main() {
  const milestones = process.env.HIST_COMMITS
    ? process.env.HIST_COMMITS.split(',').map((rev, i) => ({
        id: `custom-${i + 1}-${rev.slice(0, 7)}`,
        rev: rev.trim(),
        note: `Custom rev ${rev.trim()}`,
      }))
    : DEFAULT_MILESTONES;

  const cases = buildCases();
  if (cases.length === 0) {
    throw new Error('No ground-truth cases found (fixtures missing)');
  }

  mkdirSync(OUT_DIR, { recursive: true });
  mkdirSync(SANDBOX_ROOT, { recursive: true });

  console.log(`Historical extraction eval — ${milestones.length} versions × ${cases.length} cases\n`);
  console.log('Cases:');
  for (const c of cases) console.log(`  - ${c.id}: ${c.path}`);
  console.log('');

  const reports: VersionReport[] = [];

  for (const m of milestones) {
    console.log(`\n═══ ${m.id} (${m.rev}) ═══`);
    console.log(`    ${m.note}`);
    let resolvedRev = m.rev;
    try {
      resolvedRev = gitRevParse(m.rev);
    } catch {
      /* keep as-is for worktree HEAD */
    }

    try {
      const { dir, hasGate } = materialize(m);
      console.log(`    sandbox: ${dir}  gate=${hasGate}`);
      const mod = await loadModules(dir, hasGate);

      const caseScores: CaseScore[] = [];
      for (const c of cases) {
        process.stdout.write(`    → ${c.id} ... `);
        try {
          const score = await scoreCase(mod, c, hasGate);
          caseScores.push(score);
          console.log(
            `f1=${score.f1.toFixed(3)} P=${score.precision.toFixed(2)} R=${score.overallRecall.toFixed(2)} ` +
              `chars=${score.foundChars.length}/${c.characters.length} ` +
              `noise=${score.noiseLeaked.length} path=${score.pathUsed} (${score.elapsedMs}ms)` +
              (score.error ? ` [fallback: ${score.error.slice(0, 80)}]` : ''),
          );
        } catch (err) {
          const msg = err instanceof Error ? err.message : String(err);
          console.log(`ERROR: ${msg}`);
          caseScores.push({
            caseId: c.id,
            format: 'error',
            sceneCount: 0,
            fastCount: 0,
            finalCount: 0,
            pathUsed: 'fast',
            charRecall: 0,
            locRecall: 0,
            factionRecall: 0,
            overallRecall: 0,
            precision: 0,
            f1: 0,
            foundChars: [],
            missedChars: c.characters,
            foundLocs: [],
            missedLocs: c.locations,
            foundFactions: [],
            missedFactions: c.factions,
            noiseLeaked: [],
            falsePositives: [],
            elapsedMs: 0,
            error: msg,
            finalEntities: [],
          });
        }
      }

      const ok = caseScores.filter((s) => !s.error || s.finalCount > 0);
      const macro = {
        avgF1: avg(ok.map((s) => s.f1)),
        avgPrecision: avg(ok.map((s) => s.precision)),
        avgRecall: avg(ok.map((s) => s.overallRecall)),
        avgCharRecall: avg(ok.map((s) => s.charRecall)),
        totalNoiseLeaks: caseScores.reduce((n, s) => n + s.noiseLeaked.length, 0),
        casesOk: ok.length,
        casesFailed: caseScores.length - ok.length,
      };

      reports.push({
        id: m.id,
        rev: m.rev,
        resolvedRev,
        note: m.note,
        hasGate,
        cases: caseScores,
        macro,
      });

      console.log(
        `    MACRO f1=${macro.avgF1.toFixed(3)} P=${macro.avgPrecision.toFixed(2)} ` +
          `R=${macro.avgRecall.toFixed(2)} charR=${macro.avgCharRecall.toFixed(2)} noise=${macro.totalNoiseLeaks}`,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      console.log(`    VERSION ERROR: ${msg}`);
      reports.push({
        id: m.id,
        rev: m.rev,
        resolvedRev,
        note: m.note,
        hasGate: false,
        cases: [],
        macro: {
          avgF1: 0,
          avgPrecision: 0,
          avgRecall: 0,
          avgCharRecall: 0,
          totalNoiseLeaks: 0,
          casesOk: 0,
          casesFailed: cases.length,
        },
        error: msg,
      });
    }
  }

  // Rank by composite: F1 primary, then lower noise, then higher char recall
  const ranked = [...reports]
    .filter((r) => !r.error)
    .sort((a, b) => {
      if (b.macro.avgF1 !== a.macro.avgF1) return b.macro.avgF1 - a.macro.avgF1;
      if (a.macro.totalNoiseLeaks !== b.macro.totalNoiseLeaks) {
        return a.macro.totalNoiseLeaks - b.macro.totalNoiseLeaks;
      }
      return b.macro.avgCharRecall - a.macro.avgCharRecall;
    });

  const guidance = buildGuidance(reports, ranked);

  const out = {
    generatedAt: new Date().toISOString(),
    cases: cases.map((c) => ({ id: c.id, path: c.path, projectTitle: c.projectTitle })),
    versions: reports,
    ranking: ranked.map((r, i) => ({
      rank: i + 1,
      id: r.id,
      rev: r.resolvedRev.slice(0, 7),
      avgF1: r.macro.avgF1,
      avgPrecision: r.macro.avgPrecision,
      avgRecall: r.macro.avgRecall,
      avgCharRecall: r.macro.avgCharRecall,
      totalNoiseLeaks: r.macro.totalNoiseLeaks,
      hasGate: r.hasGate,
    })),
    guidance,
  };

  const outPath = join(OUT_DIR, 'historical-extraction-comparison.json');
  writeFileSync(outPath, JSON.stringify(out, null, 2), 'utf-8');

  const mdPath = join(OUT_DIR, 'historical-extraction-guidance.md');
  writeFileSync(mdPath, guidance.markdown, 'utf-8');

  console.log('\n══════════════════════════════════════════════════');
  console.log('RANKING (best → worst by F1)');
  console.log('══════════════════════════════════════════════════');
  for (const row of out.ranking) {
    console.log(
      `  #${row.rank} ${row.id.padEnd(28)} f1=${row.avgF1.toFixed(3)} ` +
        `P=${row.avgPrecision.toFixed(2)} R=${row.avgRecall.toFixed(2)} ` +
        `charR=${row.avgCharRecall.toFixed(2)} noise=${row.totalNoiseLeaks} gate=${row.hasGate}`,
    );
  }
  console.log(`\nWrote ${outPath}`);
  console.log(`Wrote ${mdPath}`);
}

function avg(nums: number[]): number {
  if (nums.length === 0) return 0;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

function buildGuidance(reports: VersionReport[], ranked: VersionReport[]) {
  const best = ranked[0];
  const head = reports.find((r) => r.id === 'v8-head' || r.rev === 'HEAD');
  const lessons: string[] = [];

  if (best) {
    lessons.push(
      `Best overall version: **${best.id}** (${best.resolvedRev.slice(0, 7)}) — F1=${best.macro.avgF1.toFixed(3)}, ` +
        `P=${best.macro.avgPrecision.toFixed(2)}, R=${best.macro.avgRecall.toFixed(2)}, noise=${best.macro.totalNoiseLeaks}.`,
    );
  }

  // Per-case winners
  const caseIds = new Set<string>();
  for (const r of reports) for (const c of r.cases) caseIds.add(c.caseId);

  const perCaseWinners: Record<string, { version: string; f1: number; notes: string }> = {};
  for (const caseId of caseIds) {
    let winner: { version: string; f1: number; notes: string } | null = null;
    for (const r of reports) {
      const cs = r.cases.find((c) => c.caseId === caseId);
      if (!cs || cs.error) continue;
      if (!winner || cs.f1 > winner.f1) {
        winner = {
          version: r.id,
          f1: cs.f1,
          notes: `P=${cs.precision.toFixed(2)} R=${cs.overallRecall.toFixed(2)} missedChars=${cs.missedChars.join('|') || '—'} noise=${cs.noiseLeaked.join('|') || '—'}`,
        };
      }
    }
    if (winner) perCaseWinners[caseId] = winner;
  }

  // Diff HEAD vs best on each case
  const headGaps: string[] = [];
  if (head && best && head.id !== best.id) {
    for (const caseId of caseIds) {
      const h = head.cases.find((c) => c.caseId === caseId);
      const b = best.cases.find((c) => c.caseId === caseId);
      if (!h || !b) continue;
      if (b.f1 - h.f1 > 0.05) {
        headGaps.push(
          `${caseId}: HEAD f1=${h.f1.toFixed(3)} vs best(${best.id}) f1=${b.f1.toFixed(3)} ` +
            `(HEAD missed chars: ${h.missedChars.join(', ') || 'none'}; best missed: ${b.missedChars.join(', ') || 'none'}; ` +
            `HEAD FP sample: ${h.falsePositives.slice(0, 5).join('; ') || 'none'})`,
        );
      }
      if (h.noiseLeaked.length > b.noiseLeaked.length) {
        headGaps.push(
          `${caseId}: HEAD leaks noise [${h.noiseLeaked.join(', ')}] vs best [${b.noiseLeaked.join(', ') || 'none'}]`,
        );
      }
    }
  }

  // Stable patterns across high-scoring versions
  const topHalf = ranked.slice(0, Math.max(1, Math.ceil(ranked.length / 2)));
  if (topHalf.every((r) => r.hasGate)) {
    lessons.push('All top-ranked versions use the deterministic entity gate — keep it as the default phase-1 path.');
  } else if (topHalf.some((r) => r.hasGate)) {
    lessons.push('Deterministic gate appears in top performers; prefer gated seeds over raw resolve output for user review.');
  }

  const lowNoise = ranked.filter((r) => r.macro.totalNoiseLeaks === 0);
  if (lowNoise.length) {
    lessons.push(
      `Zero noise-leak versions: ${lowNoise.map((r) => r.id).join(', ')}. Preserve expanded prose stoplists + ethnonym filters.`,
    );
  }

  // Document vs fountain specialization
  const proseIds = ['ep1-prose', 'inter-knotted-lore', 'flower-courtesan-pitch'];
  const fountainIds = ['meridian-fountain', 'night-bus-fountain'];
  for (const [label, ids] of [
    ['prose/document', proseIds],
    ['fountain/screenplay', fountainIds],
  ] as const) {
    let bestFor = '';
    let bestScore = -1;
    for (const r of ranked) {
      const subset = r.cases.filter((c) => ids.includes(c.caseId) && !c.error);
      if (!subset.length) continue;
      const score = avg(subset.map((c) => c.f1));
      if (score > bestScore) {
        bestScore = score;
        bestFor = r.id;
      }
    }
    if (bestFor) {
      lessons.push(`Best on ${label} fixtures: **${bestFor}** (avg F1=${bestScore.toFixed(3)}).`);
    }
  }

  const recommendations: string[] = [
    'Keep dual-path ingestion: deterministic (default) for stability; optional LLM verifier only as an enrichment/confirm assist.',
    'Never let project-title tokens or ethnonym adjectives become entities; unit-test mustNot lists per format.',
    'Score phase-1 on multi-script macro F1 (prose + fountain + pitch), not a single fixture — regressions hide on format switches.',
    'Prefer whole-token fragment merges over character-substring merges (avoid Japan↔Japanese style collapses).',
    'Gate should preserve high-mention characters even when type is uncertain; type fixes can be a second pass.',
    'When a historical version wins on a format, diff its fast-extract stoplist + resolve thresholds against HEAD and port the stricter filters.',
  ];

  if (headGaps.length) {
    recommendations.unshift(
      'Close HEAD gaps vs historical best (see per-case gaps below) before adding new LLM stages.',
    );
  }

  const md = [
    '# Historical Extraction Guidance',
    '',
    `Generated: ${new Date().toISOString()}`,
    '',
    '## Ranking',
    '',
    '| Rank | Version | F1 | Precision | Recall | Char recall | Noise leaks | Gate |',
    '|-----:|---------|---:|----------:|-------:|------------:|------------:|:----:|',
    ...ranked.map((r, i) =>
      `| ${i + 1} | ${r.id} | ${r.macro.avgF1.toFixed(3)} | ${r.macro.avgPrecision.toFixed(2)} | ${r.macro.avgRecall.toFixed(2)} | ${r.macro.avgCharRecall.toFixed(2)} | ${r.macro.totalNoiseLeaks} | ${r.hasGate ? 'yes' : 'no'} |`,
    ),
    '',
    '## Lessons',
    '',
    ...lessons.map((l) => `- ${l}`),
    '',
    '## Per-case winners',
    '',
    ...Object.entries(perCaseWinners).map(
      ([k, v]) => `- **${k}**: ${v.version} (F1=${v.f1.toFixed(3)}) — ${v.notes}`,
    ),
    '',
    '## HEAD gaps vs historical best',
    '',
    ...(headGaps.length ? headGaps.map((g) => `- ${g}`) : ['- None significant (ΔF1 ≤ 0.05 on all cases).']),
    '',
    '## Recommendations for stable ingestion',
    '',
    ...recommendations.map((r, i) => `${i + 1}. ${r}`),
    '',
    '## Milestone notes',
    '',
    ...reports.map((r) => `- **${r.id}** (\`${r.resolvedRev.slice(0, 7)}\`): ${r.note}`),
    '',
  ].join('\n');

  return {
    lessons,
    perCaseWinners,
    headGaps,
    recommendations,
    markdown: md,
  };
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
