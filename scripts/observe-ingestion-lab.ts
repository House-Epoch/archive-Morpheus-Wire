/**
 * Ingestion Observation Lab
 *
 * Runs deterministic phase-1 ingestion + graph projection across diverse
 * source materials, records observations, flags issues, and writes a
 * durable scorecard for iterate/validate/correct loops.
 *
 * Usage:
 *   npx tsx scripts/observe-ingestion-lab.ts
 *   npx tsx scripts/observe-ingestion-lab.ts --only=night-bus,ep1
 *   WRITE_OBSERVATION_MD=1 npx tsx scripts/observe-ingestion-lab.ts
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'fs';
import { basename, dirname, join } from 'path';
import { fileURLToPath } from 'url';

import { parseScriptAuto } from '../src/context_engine/extraction/scene-parser.js';
import { fastExtractEntities } from '../src/context_engine/extraction/fast-extract.js';
import { runResolve } from '../src/context_engine/extraction/resolve-pipeline.js';
import { gateEntitiesDeterministic } from '../src/context_engine/extraction/deterministic-entity-gate.js';
import { buildGraph } from '../src/context_engine/enrichment/graph-builder.js';
import {
  buildDeterministicStoryThreadCandidates,
  buildFallbackStoryThreads,
  type ThreadSynthesisEntity,
  type ThreadSynthesisScene,
} from '../src/services/thread-synthesis.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, '..');
const OUT_DIR = join(ROOT, 'test', 'extraction', 'output');
const OBS_DIR = join(OUT_DIR, 'observations');

// ─── Corpus ──────────────────────────────────────────────────────────────────

type MaterialKind =
  | 'fountain'
  | 'prose_chapter'
  | 'lore_bible'
  | 'character_bible'
  | 'pitch_md'
  | 'season_outline'
  | 'rough_notes'
  | 'screenplay_clean';

interface CorpusCase {
  id: string;
  kind: MaterialKind;
  path: string;
  projectTitle: string;
  gtChars: string[];
  gtLocs?: string[];
  gtFactions?: string[];
  mustNot?: string[];
  coreEdges?: [string, string][];
  /** Soft expectations — logged but not hard-scored as FN */
  softChars?: string[];
  softLocs?: string[];
  notes?: string;
}

const CORPUS: CorpusCase[] = [
  {
    id: 'meridian-fountain',
    kind: 'fountain',
    path: join(ROOT, 'test-scripts', 'master-seed-test.fountain'),
    projectTitle: 'Meridian',
    gtChars: ['Vasquez', 'Kessler', 'Rook', 'Tanaka', 'Osei'],
    gtLocs: ['Meridian Station', 'Underdeck', 'Southern Reach'],
    mustNot: ['Tonight', 'Options', 'Silence', 'Because', 'COMMANDER', 'FADE'],
    coreEdges: [
      ['Vasquez', 'Kessler'],
      ['Rook', 'Tanaka'],
      ['Rook', 'Osei'],
      ['Vasquez', 'Rook'],
    ],
    notes: 'Structured sci-fi fountain; ALL-CAPS props common',
  },
  {
    id: 'night-bus-fountain',
    kind: 'fountain',
    path: join(ROOT, 'test-scripts', 'short-night-bus.fountain'),
    projectTitle: 'Night Bus',
    gtChars: ['Maya', 'Jordan', 'Alvarez', 'Holt'],
    gtLocs: ['Harbor Station', 'Pike'],
    softLocs: ['City Bus', 'Pike Street'],
    mustNot: ['Tonight', 'Great', 'Thank', 'FADE', 'END'],
    coreEdges: [
      ['Maya', 'Jordan'],
      ['Maya', 'Holt'],
      ['Jordan', 'Holt'],
    ],
    notes: 'Short film fountain; dialogue-only locations',
  },
  {
    id: 'flower-courtesan-pitch',
    kind: 'pitch_md',
    path: join(ROOT, 'archived', 'poc', 'scripts', 'pitch-flower-courtesan.md'),
    projectTitle: 'Flower Courtesan',
    gtChars: ['Mei', 'Lin', 'Chou', 'Zhao', 'Min Zhu'],
    gtLocs: ['Lu Xian', 'Flower Shop'],
    mustNot: ['Tonight', 'Freedom', 'Brothel'],
    coreEdges: [
      ['Mei', 'Lin'],
      ['Mei', 'Min Zhu'],
    ],
    notes: 'Markdown pitch with character/location lists',
  },
  {
    id: 'inter-knotted-ep1',
    kind: 'prose_chapter',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/ep1.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey', 'Lyron', 'Masles', 'Ssiwo', 'Watanabe'],
    gtLocs: ['Earth', 'Japan', 'Tokyo'],
    gtFactions: ['Magla Coalition'],
    softLocs: ['Starlight Weaver'],
    mustNot: ['Tonight', 'Thirty', 'Wait', 'Japanese', 'LOOK', 'DIVER'],
    coreEdges: [
      ['Lyra', 'Lyron'],
      ['Lyra', 'Masles'],
      ['Lyra', 'Ssiwo'],
      ['Petey', 'Watanabe'],
    ],
    notes: 'Long prose chapter; primary quality fixture',
  },
  {
    id: 'inter-knotted-ep3',
    kind: 'prose_chapter',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/Ep3.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey', 'Lucy', 'Saber', 'Himawri'],
    softChars: ['Wanatabe', 'Watanabe'],
    mustNot: ['Tonight', 'During', 'Meanwhile'],
    coreEdges: [
      ['Lyra', 'Lucy'],
      ['Lyra', 'Petey'],
      ['Lucy', 'Saber'],
    ],
    notes: 'Short prose episode fragment',
  },
  {
    id: 'inter-knotted-lore',
    kind: 'lore_bible',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/lore.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey'],
    gtLocs: ['Earth'],
    gtFactions: ['Magla'],
    softChars: ['Lyron', 'Lucy', 'Suzu'],
    softLocs: ['Japan', 'Niagara'],
    mustNot: ['Tonight', 'Summary', 'Outline', 'Political'],
    notes: 'World bible — expect many true extras vs sparse GT',
  },
  {
    id: 'lyra-bible',
    kind: 'character_bible',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/Lyra_bible.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra'],
    softChars: ['Petey', 'Lyron'],
    softLocs: ['Earth'],
    mustNot: ['Tonight', 'Profile', 'Psychology'],
    notes: 'Single-character deep bible',
  },
  {
    id: 'petey-bible',
    kind: 'character_bible',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/Peteybible.txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Petey'],
    softChars: ['Lyra', 'Watanabe', 'Wanatabe'],
    softLocs: ['Earth', 'Japan'],
    mustNot: ['Tonight', 'Profile'],
    notes: 'Single-character deep bible',
  },
  {
    id: 'inter-knotted-s1-outline',
    kind: 'season_outline',
    path: join(ROOT, 'archived', 'poc', 'scripts', 'inter-knotted-s1.linted.txt'),
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey', 'Lucy', 'Suzu', 'Hitoshi', 'Guillian', 'Masles', 'Lyron'],
    gtLocs: ['Earth', 'Japan'],
    gtFactions: ['Magla Coalition', 'Saber Industries'],
    softChars: ['Wanatabe', 'Watanabe', 'Saber'],
    softLocs: ['Niagara Falls', 'Aqua Topia'],
    mustNot: ['Tonight', 'Outline', 'Birth', 'Grammar', 'Relay', 'Don'],
    coreEdges: [
      ['Lyra', 'Petey'],
      ['Lyra', 'Lyron'],
      ['Petey', 'Lucy'],
    ],
    notes: 'Full season outline (document format)',
  },
  {
    id: 'batman-begins-clean',
    kind: 'screenplay_clean',
    path: join(ROOT, 'archived', 'poc', 'output', 'batman-begins', 'batman-begins.clean.txt'),
    projectTitle: 'Batman Begins',
    gtChars: ['Bruce', 'Wayne', 'Alfred', 'Gordon', 'Rachel', 'Ducard', 'Falcone'],
    softChars: ['Batman', 'Earle', 'Crane', 'Flass'],
    gtLocs: ['Gotham'],
    softLocs: ['Wayne Manor', 'Arkham'],
    mustNot: ['Tonight', 'CUT', 'FADE', 'CONTINUED'],
    coreEdges: [
      ['Bruce', 'Alfred'],
      ['Bruce', 'Gordon'],
      ['Bruce', 'Rachel'],
    ],
    notes: 'Feature screenplay clean text — large',
  },
  {
    id: 'power-rangers-rough',
    kind: 'rough_notes',
    path: 'C:/Users/Nikoles/Dropbox/01.Nik/Power Rangers/rough draft.txt',
    projectTitle: 'Power Rangers Solstice',
    gtChars: ['Rita', 'Tommy'],
    softChars: ['Zane', 'Alex', 'Zordon'],
    mustNot: ['Tonight', 'Anyway', 'Okay', 'Sorry', 'Yeah'],
    notes: 'Conversational brainstorm notes — stress test for noise',
  },
  {
    id: 'power-rangers-formatted',
    kind: 'prose_chapter',
    path: 'C:/Users/Nikoles/Dropbox/01.Nik/Power Rangers/POWER_RANGERS_RISE_OF_SOLSTICE_FORMATTED.txt',
    projectTitle: 'Power Rangers Solstice',
    gtChars: ['Zane', 'Rita', 'Tommy'],
    softChars: ['Alex', 'Zordon', 'Jason'],
    mustNot: ['Tonight', 'Anyway', 'Okay'],
    notes: 'Formatted treatment — better structure than rough draft',
  },
  {
    id: 'inter-knotted-short-lore',
    kind: 'lore_bible',
    path: 'C:/Users/Nikoles/Dropbox/Inter_Knotted/Inter_Knotted (6).txt',
    projectTitle: 'Inter Knotted',
    gtChars: ['Lyra', 'Petey'],
    softLocs: ['Earth'],
    mustNot: ['Tonight', 'Summary'],
    notes: 'Short collab / lore fragment',
  },
];

// ─── Helpers ─────────────────────────────────────────────────────────────────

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

function hasEntity(
  seeds: { name: string; aliases?: string[] }[],
  target: string,
): boolean {
  const t = norm(target);
  return seeds.some((s) => {
    const forms = [s.name, ...(s.aliases ?? [])].map(norm);
    return forms.some((f) => f === t || f.includes(t) || t.includes(f));
  });
}

function pct(n: number): string {
  return `${(n * 100).toFixed(0)}%`;
}

const STRUCTURAL_LOC_RE =
  /\b(station|street|avenue|road|bridge|harbor|harbour|shop|park|deck|hold|bus|brothel|airport|hospital|temple|palace|market|plaza|square|manor|arkham|gotham)\b/i;

type Seed = {
  name: string;
  entityType: 'character' | 'location' | 'faction' | 'prop' | 'world';
  mentionCount: number;
  confidence: number;
  aliases: string[];
};

function buildSeeds(
  rawText: string,
  scenes: ReturnType<typeof parseScriptAuto>[1],
  projectTitle: string,
) {
  const t0 = Date.now();
  const fast = fastExtractEntities(scenes, rawText, projectTitle);
  const rawGraph = buildGraph(scenes);

  const graphEdges: Record<string, Set<string>> = {};
  for (const e of rawGraph.edges) {
    if (!graphEdges[e.source]) graphEdges[e.source] = new Set();
    if (!graphEdges[e.target]) graphEdges[e.target] = new Set();
    graphEdges[e.source].add(e.target);
    graphEdges[e.target].add(e.source);
  }

  const resolved = runResolve(
    fast.map((e) => ({
      name: e.name,
      mentionCount: e.mentionCount,
      contexts: [] as string[],
      entityType: e.suggestedType === 'unknown' ? 'character' : e.suggestedType,
    })),
    rawText,
    { minMentions: 2, confirmThreshold: 0.65, graphEdges },
  );

  const confirmed = resolved.confirmed.filter(
    (x) => x.deducedType !== 'noise' && x.deducedType !== 'partial',
  );

  const seedsIn: Seed[] = (confirmed.length > 0 ? confirmed : fast).map((x) => {
    const fastHit = fast.find((f) => f.name.toLowerCase() === x.name.toLowerCase());
    const t = 'deducedType' in x ? x.deducedType : (fastHit?.suggestedType ?? 'character');
    const entityType =
      t === 'location' || t === 'faction' || t === 'prop' || t === 'world' ? t : 'character';
    return {
      name: x.name,
      entityType: entityType as Seed['entityType'],
      mentionCount:
        fastHit?.mentionCount ??
        ('mentionCount' in x ? Number((x as { mentionCount?: number }).mentionCount ?? 2) : 2),
      confidence:
        'confidence' in x && typeof (x as { confidence?: number }).confidence === 'number'
          ? (x as { confidence: number }).confidence
          : (fastHit?.confidence ?? 0.7),
      aliases: fastHit?.aliases ?? [],
    };
  });

  // Mirror bootstrap: re-inject structural locations dropped by resolve
  const keys = new Set(seedsIn.map((s) => s.name.toLowerCase()));
  for (const e of fast) {
    if (e.suggestedType !== 'location') continue;
    if (keys.has(e.name.toLowerCase())) continue;
    if (!e.name.includes(' ') && !STRUCTURAL_LOC_RE.test(e.name)) continue;
    if (!STRUCTURAL_LOC_RE.test(e.name) && e.mentionCount < 2) continue;
    seedsIn.push({
      name: e.name,
      entityType: 'location',
      mentionCount: Math.max(e.mentionCount, 2),
      confidence: Math.max(e.confidence, 0.75),
      aliases: e.aliases ?? [],
    });
    keys.add(e.name.toLowerCase());
  }

  const gated = gateEntitiesDeterministic(rawText, seedsIn);
  return {
    fast,
    confirmed,
    seeds: gated.seeds as Seed[],
    decisions: gated.decisions,
    rawGraph,
    elapsedMs: Date.now() - t0,
  };
}

type Issue = {
  severity: 'high' | 'med' | 'low';
  code: string;
  message: string;
};

function observeCase(c: CorpusCase) {
  if (!existsSync(c.path)) {
    return {
      id: c.id,
      kind: c.kind,
      skipped: true as const,
      reason: `missing: ${c.path}`,
    };
  }

  const rawText = readFileSync(c.path, 'utf-8');
  const [format, scenes] = parseScriptAuto(rawText);
  const { fast, confirmed, seeds, decisions, rawGraph, elapsedMs } = buildSeeds(
    rawText,
    scenes,
    c.projectTitle,
  );

  const charFound = c.gtChars.filter((g) => hasEntity(seeds, g));
  const charMissed = c.gtChars.filter((g) => !hasEntity(seeds, g));
  const locFound = (c.gtLocs ?? []).filter((g) => hasEntity(seeds, g));
  const locMissed = (c.gtLocs ?? []).filter((g) => !hasEntity(seeds, g));
  const facFound = (c.gtFactions ?? []).filter((g) => hasEntity(seeds, g));
  const facMissed = (c.gtFactions ?? []).filter((g) => !hasEntity(seeds, g));
  const softCharMissed = (c.softChars ?? []).filter((g) => !hasEntity(seeds, g));
  const softLocMissed = (c.softLocs ?? []).filter((g) => !hasEntity(seeds, g));

  const gtAll = [...c.gtChars, ...(c.gtLocs ?? []), ...(c.gtFactions ?? [])];
  let tp = 0;
  let fp = 0;
  const fps: string[] = [];
  for (const s of seeds) {
    const hit =
      gtAll.length === 0
        ? true
        : gtAll.some(
            (g) =>
              norm(s.name).includes(norm(g)) ||
              norm(g).includes(norm(s.name)) ||
              (s.aliases ?? []).some((a) => norm(a).includes(norm(g)) || norm(g).includes(norm(a))),
          );
    // For sparse-GT materials (lore/bible/rough), only hard-score must-haves for recall;
    // precision uses soft set expansion.
    const softAll = [
      ...gtAll,
      ...(c.softChars ?? []),
      ...(c.softLocs ?? []),
    ];
    const softHit =
      softAll.length === 0
        ? false
        : softAll.some(
            (g) =>
              norm(s.name).includes(norm(g)) ||
              norm(g).includes(norm(s.name)) ||
              (s.aliases ?? []).some((a) => norm(a).includes(norm(g)) || norm(g).includes(norm(a))),
          );

    const scoreAsTp =
      c.kind === 'lore_bible' ||
      c.kind === 'character_bible' ||
      c.kind === 'rough_notes'
        ? softHit || hit
        : hit;

    if (scoreAsTp) tp += 1;
    else {
      fp += 1;
      fps.push(`${s.name} (${s.entityType}, m=${s.mentionCount})`);
    }
  }

  const fn = charMissed.length + locMissed.length + facMissed.length;
  const precision = seeds.length === 0 ? 0 : tp / seeds.length;
  const recall = gtAll.length === 0 ? 1 : (gtAll.length - fn) / gtAll.length;
  const f1 = precision + recall === 0 ? 0 : (2 * precision * recall) / (precision + recall);

  const noiseLeaked = (c.mustNot ?? []).filter((n) =>
    seeds.some((s) => norm(s.name) === norm(n)),
  );

  // Type sanity: known locations typed as character
  const typeMismatches: string[] = [];
  for (const loc of [...(c.gtLocs ?? []), ...(c.softLocs ?? [])]) {
    const seed = seeds.find(
      (s) =>
        norm(s.name).includes(norm(loc)) ||
        norm(loc).includes(norm(s.name)) ||
        (s.aliases ?? []).some((a) => norm(a).includes(norm(loc))),
    );
    if (seed && seed.entityType === 'character' && (c.gtLocs ?? []).some((g) => norm(g) === norm(loc) || norm(loc).includes(norm(g)))) {
      typeMismatches.push(`${seed.name} expected location, got ${seed.entityType}`);
    }
  }
  for (const ch of c.gtChars) {
    const seed = seeds.find(
      (s) =>
        norm(s.name).includes(norm(ch)) ||
        norm(ch).includes(norm(s.name)) ||
        (s.aliases ?? []).some((a) => norm(a).includes(norm(ch))),
    );
    if (seed && seed.entityType === 'location') {
      typeMismatches.push(`${seed.name} expected character, got location`);
    }
  }

  // Graph edges among gated seeds
  const edgeMap = new Map<string, { a: string; b: string; w: number }>();
  for (const scene of scenes) {
    const hay = [
      ...(scene.characters_present ?? []),
      scene.location ?? '',
      scene.action_description ?? '',
      scene.raw_text ?? '',
    ]
      .join(' ')
      .toLowerCase();
    const present = seeds.filter((s) =>
      [s.name, ...(s.aliases ?? [])].some((n) => hay.includes(n.toLowerCase())),
    );
    for (let i = 0; i < present.length; i++) {
      for (let j = i + 1; j < present.length; j++) {
        const key = [norm(present[i].name), norm(present[j].name)].sort().join('|');
        const prev = edgeMap.get(key);
        if (prev) prev.w += 1;
        else edgeMap.set(key, { a: present[i].name, b: present[j].name, w: 1 });
      }
    }
  }
  const edges = [...edgeMap.values()];

  let edgeHits = 0;
  const edgeMisses: string[] = [];
  for (const [a, b] of c.coreEdges ?? []) {
    const hit = edges.some((e) => {
      const forms = [norm(e.a), norm(e.b)];
      const ha = forms.some((f) => f.includes(norm(a)) || norm(a).includes(f));
      const hb = forms.some((f) => f.includes(norm(b)) || norm(b).includes(f));
      return ha && hb;
    });
    if (hit) edgeHits += 1;
    else edgeMisses.push(`${a}↔${b}`);
  }
  const edgeRecall =
    !c.coreEdges || c.coreEdges.length === 0 ? null : edgeHits / c.coreEdges.length;

  // Threads
  const synthScenes: ThreadSynthesisScene[] = scenes.map((scene, index) => {
    const hay = [scene.raw_text ?? '', scene.action_description ?? ''].join(' ').toLowerCase();
    const present = seeds.filter((s) =>
      [s.name, ...(s.aliases ?? [])].some((n) => hay.includes(n.toLowerCase())),
    );
    return {
      scenePointId: `s${index}`,
      sceneNumber: index + 1,
      title: scene.scene_heading || `Scene ${index + 1}`,
      summary: null,
      locationNames: present.filter((p) => p.entityType === 'location').map((p) => p.name),
      characterNames: present.filter((p) => p.entityType === 'character').map((p) => p.name),
      nonCharacterNames: present
        .filter((p) => p.entityType !== 'character' && p.entityType !== 'world')
        .map((p) => p.name),
      entityNames: present.map((p) => p.name),
      beatLines: [],
    };
  });
  const synthEntities: ThreadSynthesisEntity[] = seeds.map((s, i) => ({
    id: `e${i}`,
    name: s.name,
    entityType: s.entityType,
  }));
  const candidates = buildDeterministicStoryThreadCandidates(synthScenes, synthEntities, 8);
  const storyThreads = buildFallbackStoryThreads(candidates, 6);

  // Issues
  const issues: Issue[] = [];
  for (const m of charMissed) {
    issues.push({ severity: 'high', code: 'CHAR_MISS', message: `Missing GT character: ${m}` });
  }
  for (const m of locMissed) {
    issues.push({ severity: 'high', code: 'LOC_MISS', message: `Missing GT location: ${m}` });
  }
  for (const m of facMissed) {
    issues.push({ severity: 'med', code: 'FAC_MISS', message: `Missing GT faction: ${m}` });
  }
  for (const n of noiseLeaked) {
    issues.push({ severity: 'high', code: 'NOISE_LEAK', message: `Noise leaked: ${n}` });
  }
  for (const t of typeMismatches) {
    issues.push({ severity: 'med', code: 'TYPE_MISMATCH', message: t });
  }
  for (const e of edgeMisses) {
    issues.push({ severity: 'med', code: 'EDGE_MISS', message: `Missing core edge: ${e}` });
  }
  if (scenes.length === 0) {
    issues.push({ severity: 'high', code: 'NO_SCENES', message: 'Parser produced 0 scenes' });
  }
  if (seeds.length === 0) {
    issues.push({ severity: 'high', code: 'NO_ENTITIES', message: 'Gate produced 0 entities' });
  }
  if (c.kind === 'fountain' && seeds.filter((s) => s.entityType === 'location').length === 0) {
    issues.push({
      severity: 'med',
      code: 'NO_LOCATIONS',
      message: 'Fountain script has zero gated locations',
    });
  }
  // Truncated place names (e.g. Hokkaid)
  for (const s of seeds) {
    if (s.entityType === 'location' && s.name.length >= 5 && !s.name.includes(' ')) {
      const full = rawText.match(
        new RegExp(`\\b${s.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[a-z]{1,6}\\b`, 'i'),
      );
      if (full && full[0].length > s.name.length + 1) {
        issues.push({
          severity: 'low',
          code: 'TRUNCATED_NAME',
          message: `Possible truncation: ${s.name} → ${full[0]}`,
        });
      }
    }
  }
  // Rejected high-mention seeds (gate may be too aggressive)
  const rejectedHigh = decisions.filter(
    (d) => !d.valid && d.sampledMentions >= 8 && d.correctedType === 'noise',
  );
  for (const d of rejectedHigh.slice(0, 5)) {
    issues.push({
      severity: 'low',
      code: 'GATE_DROP_HIGH',
      message: `Gate dropped high-mention seed: ${d.name} (m≈${d.sampledMentions}) — ${d.reasoning}`,
    });
  }

  const overall =
    gtAll.length === 0
      ? Math.round(
          55 +
            Math.min(30, seeds.length * 1.5) -
            noiseLeaked.length * 12 -
            issues.filter((i) => i.severity === 'high').length * 8,
        )
      : Math.round(
          100 *
            (0.35 * f1 +
              0.25 * (charFound.length / Math.max(1, c.gtChars.length)) +
              0.15 * (edgeRecall ?? 0.75) +
              0.1 * (1 - Math.min(1, noiseLeaked.length / 3)) +
              0.1 * (locFound.length / Math.max(1, (c.gtLocs ?? []).length || 1)) +
              0.05 * Math.min(1, (storyThreads.length + seeds.filter((s) => s.entityType === 'character').length) / 8)),
        );

  return {
    id: c.id,
    kind: c.kind,
    skipped: false as const,
    file: basename(c.path),
    path: c.path,
    notes: c.notes,
    format,
    sceneCount: scenes.length,
    chars: rawText.length,
    elapsedMs,
    pipeline: {
      fast: fast.length,
      resolveConfirmed: confirmed.length,
      gated: seeds.length,
      rawGraphNodes: Object.keys(rawGraph.nodes).length,
      rawGraphEdges: rawGraph.edges.length,
      projectedEdges: edges.length,
      storyThreads: storyThreads.length,
      charArcs: seeds.filter((s) => s.entityType === 'character').length,
    },
    quality: {
      precision,
      recall,
      f1,
      charFound,
      charMissed,
      locFound,
      locMissed,
      facFound,
      facMissed,
      softCharMissed,
      softLocMissed,
      edgeRecall,
      edgeMisses,
      noiseLeaked,
      typeMismatches,
      falsePositives: fps.slice(0, 20),
      overall: Math.max(0, Math.min(100, overall)),
    },
    entities: seeds.map((s) => ({
      name: s.name,
      type: s.entityType,
      mentions: s.mentionCount,
      aliases: s.aliases,
    })),
    topEdges: edges
      .sort((a, b) => b.w - a.w)
      .slice(0, 12)
      .map((e) => ({ a: e.a, b: e.b, w: e.w })),
    storyThreads: storyThreads.map((t) => t.name),
    sceneSample: scenes.slice(0, 6).map((s) => ({
      n: s.scene_number,
      location: s.location,
      heading: (s.scene_heading || '').slice(0, 80),
      chars: (s.characters_present || []).slice(0, 8),
    })),
    issues,
  };
}

// ─── Main ────────────────────────────────────────────────────────────────────

function parseOnly(): Set<string> | null {
  const arg = process.argv.find((a) => a.startsWith('--only='));
  if (!arg) return null;
  return new Set(arg.slice('--only='.length).split(',').map((s) => s.trim()).filter(Boolean));
}

function main() {
  const only = parseOnly();
  const cases = only ? CORPUS.filter((c) => only.has(c.id)) : CORPUS;

  mkdirSync(OBS_DIR, { recursive: true });
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
  const results = cases.map(observeCase);

  const active = results.filter((r) => !r.skipped) as Array<
    Extract<ReturnType<typeof observeCase>, { skipped: false }>
  >;
  const skipped = results.filter((r) => r.skipped);

  // Aggregate
  const byKind: Record<string, { n: number; avgF1: number; avgScore: number; highIssues: number }> = {};
  for (const r of active) {
    if (!byKind[r.kind]) byKind[r.kind] = { n: 0, avgF1: 0, avgScore: 0, highIssues: 0 };
    byKind[r.kind].n += 1;
    byKind[r.kind].avgF1 += r.quality.f1;
    byKind[r.kind].avgScore += r.quality.overall;
    byKind[r.kind].highIssues += r.issues.filter((i) => i.severity === 'high').length;
  }
  for (const k of Object.keys(byKind)) {
    byKind[k].avgF1 /= byKind[k].n;
    byKind[k].avgScore /= byKind[k].n;
  }

  const allIssues = active.flatMap((r) =>
    r.issues.map((i) => ({ caseId: r.id, kind: r.kind, ...i })),
  );
  const issueTally: Record<string, number> = {};
  for (const i of allIssues) {
    issueTally[i.code] = (issueTally[i.code] ?? 0) + 1;
  }

  const avgScore =
    active.reduce((a, r) => a + r.quality.overall, 0) / Math.max(1, active.length);
  const avgF1 = active.reduce((a, r) => a + r.quality.f1, 0) / Math.max(1, active.length);
  const highCount = allIssues.filter((i) => i.severity === 'high').length;

  // Console report
  console.log('\n╔══════════════════════════════════════════════════════════════════╗');
  console.log('║           INGESTION OBSERVATION LAB — multi-material           ║');
  console.log('╚══════════════════════════════════════════════════════════════════╝\n');

  console.log(
    'ID'.padEnd(28) +
      'Kind'.padEnd(16) +
      'Fmt'.padEnd(12) +
      'Sc'.padStart(4) +
      ' Gat'.padStart(5) +
      '  F1'.padStart(5) +
      ' Score'.padStart(6) +
      ' Hi'.padStart(4),
  );
  console.log('─'.repeat(80));

  for (const r of results) {
    if (r.skipped) {
      console.log(`${r.id.padEnd(28)} SKIP — ${(r as { reason?: string }).reason}`);
      continue;
    }
    const hi = r.issues.filter((i) => i.severity === 'high').length;
    console.log(
      r.id.padEnd(28) +
        r.kind.padEnd(16) +
        String(r.format).padEnd(12) +
        String(r.sceneCount).padStart(4) +
        String(r.pipeline.gated).padStart(5) +
        pct(r.quality.f1).padStart(5) +
        String(r.quality.overall).padStart(6) +
        String(hi).padStart(4),
    );
  }

  console.log('\n── By material kind ──\n');
  for (const [k, v] of Object.entries(byKind).sort((a, b) => b[1].avgScore - a[1].avgScore)) {
    console.log(
      `  ${k.padEnd(18)} n=${v.n}  avgF1=${pct(v.avgF1)}  avgScore=${v.avgScore.toFixed(0)}  highIssues=${v.highIssues}`,
    );
  }

  console.log('\n── Issue tally ──\n');
  const sortedCodes = Object.entries(issueTally).sort((a, b) => b[1] - a[1]);
  if (sortedCodes.length === 0) console.log('  (none)');
  for (const [code, n] of sortedCodes) {
    console.log(`  ${code.padEnd(18)} ${n}`);
  }

  console.log('\n── Per-case detail ──\n');
  for (const r of active) {
    console.log(`▸ ${r.id}  [${r.kind}] ${r.file}`);
    console.log(
      `  format=${r.format} scenes=${r.sceneCount} chars=${r.chars} elapsed=${r.elapsedMs}ms`,
    );
    console.log(
      `  pipeline: fast=${r.pipeline.fast} → resolve=${r.pipeline.resolveConfirmed} → gated=${r.pipeline.gated} | edges=${r.pipeline.projectedEdges} threads=${r.pipeline.storyThreads}`,
    );
    console.log(
      `  chars ${r.quality.charFound.length}/${r.quality.charFound.length + r.quality.charMissed.length}` +
        (r.quality.charMissed.length ? ` miss=[${r.quality.charMissed.join(', ')}]` : ''),
    );
    if ((r.quality.locFound.length + r.quality.locMissed.length) > 0) {
      console.log(
        `  locs  ${r.quality.locFound.length}/${r.quality.locFound.length + r.quality.locMissed.length}` +
          (r.quality.locMissed.length ? ` miss=[${r.quality.locMissed.join(', ')}]` : ''),
      );
    }
    if (r.quality.noiseLeaked.length) console.log(`  NOISE: ${r.quality.noiseLeaked.join(', ')}`);
    if (r.quality.typeMismatches.length) {
      console.log(`  types: ${r.quality.typeMismatches.join('; ')}`);
    }
    if (r.quality.edgeMisses.length) console.log(`  edges miss: ${r.quality.edgeMisses.join(' | ')}`);
    console.log(
      `  entities: ${r.entities
        .slice(0, 12)
        .map((e) => `${e.name}[${e.type}]`)
        .join(', ')}${r.entities.length > 12 ? '…' : ''}`,
    );
    if (r.topEdges.length) {
      console.log(
        `  top edges: ${r.topEdges
          .slice(0, 6)
          .map((e) => `${e.a}↔${e.b}(w=${e.w})`)
          .join(' · ')}`,
      );
    }
    if (r.issues.length) {
      for (const i of r.issues.slice(0, 8)) {
        console.log(`  ! [${i.severity}/${i.code}] ${i.message}`);
      }
      if (r.issues.length > 8) console.log(`  ! … +${r.issues.length - 8} more`);
    }
    console.log(`  score=${r.quality.overall}/100 F1=${pct(r.quality.f1)}\n`);
  }

  // Priority fix list (high first, then by frequency)
  const highIssues = allIssues
    .filter((i) => i.severity === 'high')
    .slice()
    .sort((a, b) => a.code.localeCompare(b.code));

  console.log('══════════════════════════════════════════════════════════════════');
  console.log(
    `  CORPUS: ${active.length} active / ${skipped.length} skipped | avgScore=${avgScore.toFixed(1)} avgF1=${pct(avgF1)} highIssues=${highCount}`,
  );
  console.log('══════════════════════════════════════════════════════════════════\n');

  if (highIssues.length) {
    console.log('PRIORITY FIXES (high severity):');
    for (const i of highIssues.slice(0, 25)) {
      console.log(`  • [${i.caseId}] ${i.code}: ${i.message}`);
    }
    console.log('');
  }

  const report = {
    generatedAt: new Date().toISOString(),
    stamp,
    summary: {
      active: active.length,
      skipped: skipped.length,
      avgScore,
      avgF1,
      highIssues: highCount,
      totalIssues: allIssues.length,
      byKind,
      issueTally,
    },
    results,
    priorityFixes: highIssues,
  };

  const jsonPath = join(OBS_DIR, `lab-${stamp}.json`);
  const latestPath = join(OBS_DIR, 'lab-latest.json');
  writeFileSync(jsonPath, JSON.stringify(report, null, 2), 'utf-8');
  writeFileSync(latestPath, JSON.stringify(report, null, 2), 'utf-8');

  // Markdown observation log
  const md = [
    `# Ingestion Observation Lab`,
    ``,
    `Generated: ${report.generatedAt}`,
    ``,
    `## Summary`,
    ``,
    `- Active materials: **${active.length}** (skipped ${skipped.length})`,
    `- Average score: **${avgScore.toFixed(1)}/100**`,
    `- Average F1: **${pct(avgF1)}**`,
    `- High-severity issues: **${highCount}**`,
    ``,
    `## By material kind`,
    ``,
    `| Kind | N | Avg F1 | Avg score | High issues |`,
    `|------|--:|-------:|----------:|------------:|`,
    ...Object.entries(byKind)
      .sort((a, b) => b[1].avgScore - a[1].avgScore)
      .map(
        ([k, v]) =>
          `| ${k} | ${v.n} | ${pct(v.avgF1)} | ${v.avgScore.toFixed(0)} | ${v.highIssues} |`,
      ),
    ``,
    `## Scoreboard`,
    ``,
    `| ID | Kind | Format | Scenes | Gated | F1 | Score | High |`,
    `|----|------|--------|-------:|------:|---:|------:|-----:|`,
    ...active.map(
      (r) =>
        `| ${r.id} | ${r.kind} | ${r.format} | ${r.sceneCount} | ${r.pipeline.gated} | ${pct(r.quality.f1)} | ${r.quality.overall} | ${r.issues.filter((i) => i.severity === 'high').length} |`,
    ),
    ``,
    `## Issue tally`,
    ``,
    ...sortedCodes.map(([code, n]) => `- **${code}**: ${n}`),
    sortedCodes.length === 0 ? `- (none)` : '',
    ``,
    `## Priority fixes`,
    ``,
    ...(highIssues.length
      ? highIssues.map((i) => `- **[${i.caseId}]** \`${i.code}\`: ${i.message}`)
      : ['- None']),
    ``,
    `## Per-case observations`,
    ``,
  ];

  for (const r of active) {
    md.push(`### ${r.id}`, ``);
    if (r.notes) md.push(`> ${r.notes}`, ``);
    md.push(
      `- File: \`${r.file}\` (${r.chars} chars)`,
      `- Format: **${r.format}** · scenes: **${r.sceneCount}** · elapsed: ${r.elapsedMs}ms`,
      `- Pipeline: fast ${r.pipeline.fast} → resolve ${r.pipeline.resolveConfirmed} → gated **${r.pipeline.gated}** · edges ${r.pipeline.projectedEdges} · threads ${r.pipeline.storyThreads}`,
      `- Quality: F1 **${pct(r.quality.f1)}** (P=${pct(r.quality.precision)} R=${pct(r.quality.recall)}) · score **${r.quality.overall}/100**`,
      `- Characters: ${r.quality.charFound.join(', ') || '—'}`,
    );
    if (r.quality.charMissed.length) md.push(`- **Missed chars**: ${r.quality.charMissed.join(', ')}`);
    if (r.quality.locFound.length || r.quality.locMissed.length) {
      md.push(
        `- Locations: found [${r.quality.locFound.join(', ') || '—'}] missed [${r.quality.locMissed.join(', ') || '—'}]`,
      );
    }
    if (r.quality.noiseLeaked.length) md.push(`- **Noise leaked**: ${r.quality.noiseLeaked.join(', ')}`);
    if (r.quality.typeMismatches.length) {
      md.push(`- Type mismatches: ${r.quality.typeMismatches.join('; ')}`);
    }
    md.push(
      `- Entities: ${r.entities.map((e) => `\`${e.name}\`[${e.type}]`).join(', ')}`,
      `- Top edges: ${r.topEdges.map((e) => `${e.a}↔${e.b}(w=${e.w})`).join(' · ') || '—'}`,
      `- Story threads: ${r.storyThreads.join('; ') || '—'}`,
    );
    if (r.issues.length) {
      md.push(``, `Issues:`, ...r.issues.map((i) => `- \`[${i.severity}/${i.code}]\` ${i.message}`));
    }
    md.push(``, `---`, ``);
  }

  md.push(
    `## Iterate protocol`,
    ``,
    `1. Fix highest-severity issues first (CHAR_MISS, LOC_MISS, NOISE_LEAK).`,
    `2. Re-run: \`npx tsx scripts/observe-ingestion-lab.ts\``,
    `3. Compare \`lab-latest.json\` summary.avgScore / issueTally.`,
    `4. Keep macro F1 stable across fountain + prose + pitch before chasing rough notes.`,
    ``,
  );

  const mdPath = join(OBS_DIR, 'lab-latest.md');
  writeFileSync(mdPath, md.join('\n'), 'utf-8');
  writeFileSync(join(OBS_DIR, `lab-${stamp}.md`), md.join('\n'), 'utf-8');

  console.log(`Wrote ${latestPath}`);
  console.log(`Wrote ${mdPath}`);
  console.log(`Snapshot ${jsonPath}`);

  // Exit non-zero if too many high issues (CI-friendly)
  if (highCount > 8) process.exitCode = 2;
}

main();
