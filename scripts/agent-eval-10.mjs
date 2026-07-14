/**
 * Live agent eval: 10 diverse prompts → generate, storyboard PNG, match review.
 * Writes evidence under evidence/agent-eval/<timestamp>/.
 * Does not print API keys.
 */
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPrivateEnv } from '../src/env.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { generateValidatedScene } from '../src/agent-pipeline.mjs';
import { buildStoryboard } from '../src/render/softpng.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
loadPrivateEnv(ROOT);

const CASES = [
  {
    id: '01-kitchen-dusk',
    prompt: 'A compact kitchen at dusk with a sink, stove, fridge, a table, and two chairs. Named cook: Mira.',
    expect: { codes: ['sk', 'sv', 'fr', 'tb', 'ch'], cast: ['mira'], tod: 'dusk', minPrimitives: 4, materialsMin: 2 },
  },
  {
    id: '02-reading-nook',
    prompt: 'A quiet reading room with a chair, table, bookshelf, floor lamp, and a named reader called Beth.',
    expect: { codes: ['ch', 'tb', 'sh'], cast: ['beth'], minPrimitives: 3, materialsMin: 1 },
  },
  {
    id: '03-two-story-house',
    prompt: 'A two-story house with a kitchen, living room, and bathroom. Put Ada in the kitchen and Mark in the living room.',
    expect: { assemblies: ['hs'], cast: ['ada', 'mark'], minPrimitives: 5 },
  },
  {
    id: '04-gas-station-night',
    prompt: 'A gas station at night with a named attendant Kai and eight background travelers.',
    expect: { codes: ['gs'], cast: ['kai'], extras: true, tod: 'night', extrasMin: 8 },
  },
  {
    id: '05-bedroom-set',
    prompt: 'A bedroom with a bed, two end tables, a wardrobe, and a window. Resident: Nora.',
    expect: { codes: ['bd', 'et', 'wr', 'wd'], cast: ['nora'], minPrimitives: 4, materialsMin: 1 },
  },
  {
    id: '06-city-plaza',
    prompt: 'A small town plaza for about 150 people with a central plaza and some crowd extras.',
    expect: { assemblies: ['stl', 'city'], codes: ['pz'], extras: true, minPrimitives: 3, extrasMin: 2 },
  },
  {
    id: '07-office-desk',
    prompt: 'A simple office with a desk, office chair, monitor, and laptop. Worker named Sam.',
    expect: { codes: ['dk', 'ch', 'mn', 'lt'], cast: ['sam'], minPrimitives: 3, materialsMin: 1 },
  },
  {
    id: '08-park-trees',
    prompt: 'An outdoor lot at dawn with three trees, a bench, a lamp post, and a short fence.',
    expect: { codes: ['tr', 'bn', 'lp', 'fn'], tod: 'dawn', minPrimitives: 4 },
  },
  {
    id: '09-dining-scene',
    prompt: 'A dining arrangement with a table and four chairs. Host named Leo sits at the table.',
    expect: { codes: ['tb', 'ch'], cast: ['leo'], minPrimitives: 3, materialsMin: 1 },
  },
  {
    id: '10-village-tower',
    prompt: 'A small village for 200 people with one unusually tall tower that must stay where it is placed.',
    expect: { assemblies: ['stl', 'city'], codes: ['sy'], minPrimitives: 2 },
  },
];

function selectedCases(argv) {
  const ids = argv
    .filter((argument) => argument.startsWith('--case='))
    .flatMap((argument) => argument.slice('--case='.length).split(','))
    .map((id) => id.trim())
    .filter(Boolean);
  if (!ids.length) return CASES;
  const requested = new Set(ids);
  const selected = CASES.filter((testCase) => requested.has(testCase.id));
  const missing = ids.filter((id) => !selected.some((testCase) => testCase.id === id));
  if (missing.length) throw new Error('Unknown agent eval case: ' + missing.join(', '));
  return selected;
}

function sourceCodes(source) {
  const codes = new Set();
  for (const line of String(source).split(/\r?\n/)) {
    const p = /^\s*P\s+([a-z][a-z0-9]*)\b/u.exec(line);
    if (p) codes.add(p[1]);
    const r = /^\s*R\s+([a-z][a-z0-9]*)\s*\(/u.exec(line);
    if (r) codes.add(r[1]);
  }
  return codes;
}

function sourceCast(source) {
  const names = new Set();
  for (const line of String(source).split(/\r?\n/)) {
    const m = /^\s*C\s+([A-Za-z][A-Za-z0-9_-]*)\b/u.exec(line);
    if (m) names.add(m[1].toLowerCase());
  }
  return names;
}

function hasExtras(source) {
  return /^\s*X\b/mu.test(source);
}

function worldTod(source) {
  const m = /^\s*W\b[^\n]*\btod=([a-z]+)/mu.exec(source);
  return m?.[1] ?? null;
}

// Object pixel coverage floors per shot type: below these, the frame reads as
// empty and the case loses render-quality score even if the source is valid.
const FRAME_COVERAGE_FLOORS = Object.freeze({
  high: 0.03,
  wide: 0.03,
  orbit: 0.05,
  close: 0.15,
  cut: 0.1,
  low: 0.05,
});
// Render-quality diagnostics cost 8 points; brief-fidelity failures cost 15.
const SOFT_CHECK_IDS = new Set(['render-coverage', 'render-notices', 'camera-variety', 'materials']);

function evaluateCase(c, result) {
  const source = result.agent?.source ?? '';
  const scene = result.compiled?.scene;
  const primitives = scene?.primitives ?? [];
  const labels = scene?.labels ?? [];
  const codes = sourceCodes(source);
  const cast = sourceCast(source);
  const checks = [];

  const startsWithW = /^\s*W\b/m.test(source);
  checks.push({ id: 'starts-with-W', pass: startsWithW, detail: startsWithW ? 'ok' : 'missing W header' });

  if (c.expect.codes) {
    const missing = c.expect.codes.filter((code) => !codes.has(code));
    // also accept if scene entity codes cover intent
    const sceneCodes = new Set(primitives.map((p) => p.entityCode).filter(Boolean));
    const missingAfterScene = missing.filter((code) => !sceneCodes.has(code));
    checks.push({
      id: 'expected-codes',
      pass: missingAfterScene.length === 0,
      detail: missingAfterScene.length ? 'missing ' + missingAfterScene.join(',') : 'ok',
      observed: [...codes],
    });
  }

  if (c.expect.assemblies) {
    const hit = c.expect.assemblies.some((a) => codes.has(a));
    checks.push({ id: 'assembly', pass: hit, detail: hit ? 'ok' : 'none of ' + c.expect.assemblies.join('|') });
  }

  if (c.expect.cast) {
    const missing = c.expect.cast.filter((n) => !cast.has(n));
    checks.push({
      id: 'cast',
      pass: missing.length === 0,
      detail: missing.length ? 'missing ' + missing.join(',') : 'ok',
      observed: [...cast],
    });
  }

  if (c.expect.extras) {
    checks.push({ id: 'extras', pass: hasExtras(source), detail: hasExtras(source) ? 'ok' : 'no X line' });
  }

  if (c.expect.tod) {
    const tod = worldTod(source);
    checks.push({ id: 'tod', pass: tod === c.expect.tod, detail: 'tod=' + String(tod) });
  }

  if (c.expect.minPrimitives) {
    const ok = primitives.length >= c.expect.minPrimitives;
    checks.push({
      id: 'min-primitives',
      pass: ok,
      detail: 'count=' + primitives.length,
    });
  }

  const labelText = labels.map((l) => String(l.text ?? l.label ?? '').toLowerCase()).join(' ');
  const promptTokens = c.prompt
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((t) => t.length > 3);
  const keywordHits = promptTokens.filter(
    (t) =>
      labelText.includes(t) ||
      source.toLowerCase().includes(t) ||
      (result.agent?.summary ?? '').toLowerCase().includes(t) ||
      (result.agent?.title ?? '').toLowerCase().includes(t),
  );
  const keywordRatio = promptTokens.length ? keywordHits.length / promptTokens.length : 0;
  checks.push({
    id: 'description-overlap',
    pass: keywordRatio >= 0.25,
    detail: 'ratio=' + keywordRatio.toFixed(2) + ' hits=' + keywordHits.slice(0, 12).join(','),
  });

  // --- render-quality benchmarks, measured on the storyboard raster ---
  const frames = result.frames ?? [];
  if (frames.length) {
    const weak = frames.filter((frame) => {
      const floor = FRAME_COVERAGE_FLOORS[frame.operation] ?? 0.03;
      return frame.snapshotAudit.objectPixelWriteRatio < floor;
    });
    checks.push({
      id: 'render-coverage',
      pass: weak.length === 0,
      detail: weak.length
        ? weak.map((frame) => frame.operation + '@' + frame.snapshotAudit.objectPixelWriteRatio.toFixed(3)).join(',')
        : 'ok',
    });
    const notices = [...new Set(frames.flatMap((frame) => frame.snapshotAudit.notices))];
    checks.push({ id: 'render-notices', pass: notices.length === 0, detail: notices.length ? notices.join(',') : 'ok' });
    const operations = new Set(frames.map((frame) => frame.operation));
    const hasEstablishing = ['wide', 'high', 'orbit'].some((operation) => operations.has(operation));
    // Focal coverage per the M59 camera readability contract: an interior or
    // person close/cut, or any shot aimed at a keyed descendant rather than
    // the context root.
    const hasFocal = ['close', 'cut'].some((operation) => operations.has(operation))
      || frames.some((frame) => String(frame.target ?? '').includes('.'));
    checks.push({
      id: 'camera-variety',
      pass: hasEstablishing && hasFocal,
      detail: 'ops=' + [...operations].join('+'),
    });
  }
  if (worldTod(source) === 'night') {
    const lightEntityIds = new Set(primitives
      .filter((p) => p.entityCode === 'lp' || /(?:lamp|lantern|light)/u.test(String(p.semanticId ?? '')))
      .map((p) => p.entityId ?? p.id));
    checks.push({ id: 'night-lighting', pass: lightEntityIds.size >= 1, detail: 'lights=' + lightEntityIds.size });
  }
  if (c.expect.extrasMin) {
    const extrasCount = new Set(primitives
      .filter((p) => /^Xt\d+$/u.test(String(p.entityId ?? '')) || String(p.semanticId ?? '') === 'actor.person.extra')
      .map((p) => p.entityId)).size;
    checks.push({
      id: 'extras-count',
      pass: extrasCount >= c.expect.extrasMin,
      detail: 'extras=' + extrasCount + '/' + c.expect.extrasMin,
    });
  }
  if (c.expect.materialsMin) {
    const materialLines = String(source).split(/\r?\n/).filter((line) => /^\s*M\s+\S+/u.test(line)).length;
    checks.push({
      id: 'materials',
      pass: materialLines >= c.expect.materialsMin,
      detail: 'M-lines=' + materialLines + '/' + c.expect.materialsMin,
    });
  }

  const failed = checks.filter((x) => !x.pass);
  const score = Math.max(0, 100 - failed.reduce(
    (penalty, check) => penalty + (SOFT_CHECK_IDS.has(check.id) ? 8 : 15),
    0,
  ));
  return {
    match: failed.length === 0 ? 'pass' : failed.length <= 1 ? 'partial' : 'fail',
    checks,
    failed: failed.map((f) => f.id),
    stats: {
      score,
      primitives: primitives.length,
      labels: labels.length,
      sourceLines: source.split(/\r?\n/).filter(Boolean).length,
      worldHash: result.compiled?.worldHash ?? null,
      generationAttempts: result.agent?.generationAttempts ?? null,
      warnings: result.agent?.warnings ?? [],
    },
  };
}

async function main() {
  if (!process.env.XAI_API_KEY) {
    console.error('XAI_API_KEY is required');
    process.exit(2);
  }
  const registry = await loadRegistry();
  const cases = selectedCases(process.argv.slice(2));
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const outDir = resolve(ROOT, 'evidence/agent-eval', stamp);
  await mkdir(outDir, { recursive: true });

  const rows = [];
  for (const c of cases) {
    const started = Date.now();
    const row = {
      id: c.id,
      prompt: c.prompt,
      ok: false,
      error: null,
      durationMs: 0,
      agent: null,
      evaluation: null,
      png: null,
      pngs: [],
    };
    try {
      const generated = await generateValidatedScene({
        apiKey: process.env.XAI_API_KEY,
        prompt: c.prompt,
        registry,
        traceId: 'eval-' + c.id,
      });
      // Prefer compiled scene; recompile canonical for storyboard safety.
      const compiled = compileSpatialLang(generated.agent.source, registry);
      const board = buildStoryboard(compiled.scene, { width: 480, height: 270, maxShots: 8 });
      const pngNames = [];
      for (const [index, frame] of board.frames.entries()) {
        const suffix = `${String(index + 1).padStart(2, '0')}-${frame.operation}-${frame.target ?? 'world'}`
          .replace(/[^a-zA-Z0-9._-]/gu, '_');
        const pngName = c.id + '-' + suffix + '.png';
        const pngBuffer = frame.png
          ? frame.png
          : Buffer.from(String(frame.pngBase64 ?? ''), 'base64');
        if (!pngBuffer.length) throw new Error('Storyboard frame PNG missing');
        await writeFile(resolve(outDir, pngName), pngBuffer);
        pngNames.push(pngName);
      }
      await writeFile(
        resolve(outDir, c.id + '.source.mcg'),
        generated.agent.source + '\n',
        'utf8',
      );
      await writeFile(
        resolve(outDir, c.id + '.meta.json'),
        JSON.stringify(
          {
            title: generated.agent.title,
            summary: generated.agent.summary,
            warnings: generated.agent.warnings,
            usage: generated.agent.usage,
            generationAttempts: generated.agent.generationAttempts,
            worldHash: compiled.worldHash,
            primitiveCount: compiled.scene.primitives.length,
            labelCount: compiled.scene.labels.length,
            entityCodes: [...new Set(compiled.scene.primitives.map((p) => p.entityCode).filter(Boolean))],
            labels: compiled.scene.labels.map((l) => l.text ?? l.label).slice(0, 40),
          },
          null,
          2,
        ),
        'utf8',
      );

      row.ok = true;
      row.agent = {
        title: generated.agent.title,
        summary: generated.agent.summary,
        source: generated.agent.source,
        warnings: generated.agent.warnings,
        generationAttempts: generated.agent.generationAttempts,
        usage: generated.agent.usage,
      };
      row.evaluation = evaluateCase(c, { agent: generated.agent, compiled, frames: board.frames });
      row.png = pngNames[0] ?? null;
      row.pngs = pngNames;
      row.durationMs = Date.now() - started;
      console.log(
        JSON.stringify({
          id: c.id,
          ok: true,
          match: row.evaluation.match,
          score: row.evaluation.stats.score,
          failed: row.evaluation.failed,
          durationMs: row.durationMs,
          primitives: row.evaluation.stats.primitives,
        }),
      );
    } catch (error) {
      row.ok = false;
      row.error = {
        code: error.code ?? null,
        message: String(error.message ?? error).slice(0, 500),
        repairLine: error.repairLine ?? null,
        generationAttempts: error.agent?.generationAttempts ?? null,
        sourceHead: String(error.agent?.source ?? '').slice(0, 240),
      };
      row.durationMs = Date.now() - started;
      console.log(JSON.stringify({ id: c.id, ok: false, error: row.error, durationMs: row.durationMs }));
    }
    rows.push(row);
  }

  const summary = {
    generatedAt: new Date().toISOString(),
    model: 'grok-4.3',
    outDir,
    total: rows.length,
    succeeded: rows.filter((r) => r.ok).length,
    failed: rows.filter((r) => !r.ok).length,
    matchPass: rows.filter((r) => r.evaluation?.match === 'pass').length,
    matchPartial: rows.filter((r) => r.evaluation?.match === 'partial').length,
    matchFail: rows.filter((r) => r.evaluation?.match === 'fail').length,
    scoreAvg: rows.length ? Math.round(rows.reduce((sum, r) => sum + (r.evaluation?.stats.score ?? 0), 0) / rows.length * 10) / 10 : 0,
    scoreMin: rows.length ? Math.min(...rows.map((r) => r.evaluation?.stats.score ?? 0)) : 0,
    cases: rows,
  };
  await writeFile(resolve(outDir, 'report.json'), JSON.stringify(summary, null, 2), 'utf8');

  const md = [];
  md.push('# Agent eval report');
  md.push('');
  md.push('Generated: ' + summary.generatedAt);
  md.push('');
  md.push(
    `Results: ${summary.succeeded}/${summary.total} generated · match pass ${summary.matchPass} · partial ${summary.matchPartial} · fail ${summary.matchFail} · score avg ${summary.scoreAvg} min ${summary.scoreMin}`,
  );
  md.push('');
  for (const row of rows) {
    md.push('## ' + row.id);
    md.push('');
    md.push('**Prompt:** ' + row.prompt);
    md.push('');
    if (!row.ok) {
      md.push('**Status:** ERROR `' + (row.error?.code ?? 'unknown') + '` — ' + row.error?.message);
      if (row.error?.sourceHead) md.push('');
      if (row.error?.sourceHead) md.push('Source head: `' + row.error.sourceHead.replace(/\n/g, ' | ') + '`');
      md.push('');
      continue;
    }
    md.push('**Title:** ' + row.agent.title);
    md.push('');
    md.push('**Summary:** ' + row.agent.summary);
    md.push('');
    md.push(
      `**Match:** ${row.evaluation.match} · score ${row.evaluation.stats.score} · primitives ${row.evaluation.stats.primitives} · labels ${row.evaluation.stats.labels} · attempts ${row.evaluation.stats.generationAttempts} · ${row.durationMs}ms`,
    );
    md.push('');
    md.push('**Checks:**');
    for (const check of row.evaluation.checks) {
      md.push(`- ${check.pass ? 'PASS' : 'FAIL'} \`${check.id}\` — ${check.detail}`);
    }
    md.push('');
    md.push('**Source:**');
    md.push('```');
    md.push(row.agent.source);
    md.push('```');
    md.push('');
    md.push('**PNGs:** ' + row.pngs.map((name) => '`' + name + '`').join(', '));
    md.push('');
  }
  await writeFile(resolve(outDir, 'REPORT.md'), md.join('\n'), 'utf8');
  console.log(JSON.stringify({ report: resolve(outDir, 'report.json'), summary: {
    succeeded: summary.succeeded,
    failed: summary.failed,
    matchPass: summary.matchPass,
    matchPartial: summary.matchPartial,
    matchFail: summary.matchFail,
  } }));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
