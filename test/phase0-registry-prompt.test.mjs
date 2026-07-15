import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildSystemPrompt } from '../src/agent.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import {
  generatePromptArtifacts,
  generatedSystemPrompt,
  registrySha256,
  renderPromptModule,
  writePromptArtifacts,
} from '../src/prompt/generator.mjs';
import { PROMPT_REGISTRY_CONFIG } from '../src/prompt/registry-config.mjs';
import {
  editDistance,
  fixtureSha256,
  validateRegistryCandidate,
  validateStagingDirectory,
} from '../src/registry/staging-validator.mjs';

const registry = await loadRegistry();
const rawRegistry = JSON.parse(
  await readFile(new URL('../spec/spatiallang-core.registry.json', import.meta.url), 'utf8'),
);

const SHA256 = /^sha256:[0-9a-f]{64}$/u;

function chooseCandidateCode(category = 'prop') {
  const alphabet = 'abcdefghijklmnopqrstuvwxyz';
  const allCodes = new Set([
    ...registry.materials,
    ...registry.relations,
    ...registry.poses,
    ...registry.cameras,
    ...registry.rules,
    ...registry.entries,
  ].map((item) => item.code));
  const categoryCodes = registry.entries.filter((entry) => entry.category === category).map((entry) => entry.code);
  for (const a of alphabet) {
    for (const b of alphabet) {
      for (const c of alphabet) {
        const code = a + b + c;
        if (!allCodes.has(code) && categoryCodes.every((existing) => editDistance(code, existing) >= 2)) return code;
      }
    }
  }
  throw new Error('Could not choose an isolated candidate code');
}

function chooseNearCode(entry) {
  const allCodes = new Set([
    ...registry.materials,
    ...registry.relations,
    ...registry.poses,
    ...registry.cameras,
    ...registry.rules,
    ...registry.entries,
  ].map((item) => item.code));
  const alphabet = 'abcdefghijklmnopqrstuvwxyz';
  for (let index = 0; index < entry.code.length; index += 1) {
    for (const letter of alphabet) {
      const code = entry.code.slice(0, index) + letter + entry.code.slice(index + 1);
      if (!allCodes.has(code) && editDistance(code, entry.code) === 1) return code;
    }
  }
  throw new Error('Could not choose a near candidate code');
}

async function candidateWithFixture(stagingDirectory, overrides = {}) {
  const fixtureDirectory = join(stagingDirectory, 'fixtures');
  await mkdir(fixtureDirectory, { recursive: true });
  const fixtureBytes = Buffer.from(
    JSON.stringify({ format: 'spatiallang-determinism-fixture', seed: 4471, expectedEntityIds: ['candidate.1'] }) + '\n',
    'utf8',
  );
  await writeFile(join(fixtureDirectory, 'candidate.fixture.json'), fixtureBytes);
  const code = chooseCandidateCode();
  return {
    format: 'spatiallang-registry-candidate',
    formatVersion: '1.0.0',
    version: '1.0.0',
    code,
    id: 'prop.candidate.' + code,
    kind: 'prop',
    tier: 'C',
    category: 'prop',
    contexts: ['world'],
    affordances: ['HOLD'],
    placement: {
      footprint: [0.2, 0.2],
      frontClearance: [0.25, 0.25],
      mount: 'floor',
      wallAffinity: 0,
      cornerAffinity: 0,
      orient: 'seeded',
    },
    anchorSets: [],
    semantics: 'A deterministic staging-only hand prop candidate.',
    preview: { shape: 'box', size: [0.2, 0.2, 0.2], color: '#778899' },
    deterministicFixture: {
      path: 'fixtures/candidate.fixture.json',
      seed: 4471,
      sha256: fixtureSha256(fixtureBytes),
    },
    ...overrides,
  };
}

test('canonical registry publishes the complete v3.8 module inventory and fixed profiles', () => {
  assert.equal(registry.prompt.designVersion, PROMPT_REGISTRY_CONFIG.designVersion);
  assert.deepEqual(registry.prompt, PROMPT_REGISTRY_CONFIG);
  assert.deepEqual(
    registry.prompt.modules.map((module) => module.id),
    ['M0', 'M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9'],
  );
  for (const id of ['M0', 'M7', 'M8', 'M9']) {
    const module = registry.prompt.modules.find((item) => item.id === id);
    assert.equal(module.kind, 'authored');
    assert.match(module.version, /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$/u);
    assert.ok(module.lines.length >= 4);
  }
  for (const id of ['M1', 'M2', 'M3', 'M4', 'M5', 'M6']) {
    assert.equal(registry.prompt.modules.find((item) => item.id === id).kind, 'generated');
  }
  const profiles = Object.fromEntries(registry.prompt.profiles.map((profile) => [profile.id, profile]));
  assert.deepEqual(profiles.BUILD.composition.map((part) => part.slot ?? part.module), [
    'M0',
    'M1',
    'M2',
    'M3',
    'M5',
    'M8',
    'M4',
    'M7',
  ]);
  assert.deepEqual(profiles.ACTS.composition.map((part) => part.slot ?? part.module), [
    'M0',
    'M1',
    'M2',
    'M5',
    'M9',
    'M6',
    'M7',
  ]);
});

test('registry, module, and fixed-profile stamps are deterministic SHA-256 values', () => {
  const first = generatePromptArtifacts(registry);
  const second = generatePromptArtifacts(registry);
  assert.equal(first.registryStamp, registrySha256(rawRegistry));
  assert.match(first.registryStamp, SHA256);
  assert.deepEqual(first.manifest, second.manifest);
  assert.equal(first.profiles.BUILD.text, second.profiles.BUILD.text);
  assert.equal(first.profiles.ACTS.text, second.profiles.ACTS.text);
  for (const module of Object.values(first.manifest.modules)) {
    for (const stamp of Object.values(module.variants)) assert.match(stamp, SHA256);
  }
  assert.match(first.profiles.BUILD.stamp, SHA256);
  assert.match(first.profiles.ACTS.stamp, SHA256);
  assert.doesNotMatch(JSON.stringify(first.manifest), /generatedAt|timestamp/iu);
});

test('M2 full/slim rendering is distinct and append-stable', async () => {
  const full = renderPromptModule(registry, 'M2', 'full').text;
  const slim = renderPromptModule(registry, 'M2', 'slim').text;
  assert.match(full, / id=primitive\.cube /u);
  assert.match(full, / placement=/u);
  assert.doesNotMatch(slim, / id=/u);
  assert.match(slim, /object ch affordances=SIT/u);

  const staging = await mkdtemp(join(tmpdir(), 'spatiallang-append-'));
  try {
    const candidate = await candidateWithFixture(staging);
    const appended = structuredClone(rawRegistry);
    appended.entries.push(candidate);
    const nextFull = renderPromptModule(appended, 'M2', 'full').text;
    const nextSlim = renderPromptModule(appended, 'M2', 'slim').text;
    assert.ok(nextFull.startsWith(full + '\n'));
    assert.ok(nextSlim.startsWith(slim + '\n'));
  } finally {
    await rm(staging, { recursive: true, force: true });
  }
});

test('BUILD prompt publishes visual-completeness policy and machine-readable assembly metadata', () => {
  const build = generatedSystemPrompt(registry, 'BUILD');
  const assemblies = renderPromptModule(registry, 'M3').text;
  const m8 = PROMPT_REGISTRY_CONFIG.modules.find((module) => module.id === 'M8');
  const m9 = PROMPT_REGISTRY_CONFIG.modules.find((module) => module.id === 'M9');
  const buildProfile = PROMPT_REGISTRY_CONFIG.profiles.find((profile) => profile.id === 'BUILD');
  const actsProfile = PROMPT_REGISTRY_CONFIG.profiles.find((profile) => profile.id === 'ACTS');
  assert.equal(PROMPT_REGISTRY_CONFIG.designVersion, '3.11.0');
  assert.equal(m8.version, '3.11.0');
  assert.equal(m9.version, '3.8.1');
  assert.equal(buildProfile.version, '3.11.0');
  assert.equal(actsProfile.version, '3.9.0');
  assert.match(build, /Full scene activation is the default/u);
  assert.match(build, /at least 402\.336 m \(one quarter mile\)/u);
  assert.match(build, /keyed details as explicit stable-ID entities/u);
  assert.match(build, /PCG is supporting context, never a substitute/u);
  assert.match(build, /nested hs\/sty assemblies are protected disclosures/u);
  assert.match(build, /Never point every camera at the settlement root/u);
  assert.match(build, /relations face\[ANCHOR\]/u);
  assert.match(build, /at least one square mile/u);
  assert.match(build, /1609\.344 m on both X and Z/u);
  assert.match(build, /scope=region controls solve depth and does not itself establish physical extent/u);
  assert.match(build, /terrain, vegetation bands, street bends, junction choices/u);
  assert.match(build, /population as demand and dn= as land-use intensity/u);
  assert.match(build, /fill=0\.\.3 is an optional bounded background-fabric control/u);
  assert.match(build, /morph=auto\|rural\|suburban\|urban/u);
  assert.match(build, /barren and vacant space/u);
  assert.match(build, /Cluster occupied parcels/u);
  assert.match(build, /regional or arterial access, collectors, local streets or lanes/u);
  assert.match(build, /roads and paths are connected movement graphs/u);
  assert.match(build, /at least two useful prop families/u);
  assert.match(build, /Solid X\/Y\/Z envelopes may not interpenetrate/u);
  assert.match(build, /wood\/timber=wd, metal\/steel=mt/u);
  assert.match(build, /complete grammar, object\/material catalog, assembly catalog/u);
  assert.match(build, /uniform grid, repeated ring, or evenly scattered n= field/u);
  assert.match(build, /without driving road centerlines through footprints/u);
  assert.match(build, /R hs\(rm=0\.\.24,kit=0\.\.4,liv=0\.\.4,bth=0\.\.8/u);
  assert.match(build, /R rom\(type=kit\|liv\|bth\|off\|rm\)/u);
  assert.match(build, /Never stack multiple heterogeneous P furniture or props/u);
  assert.match(build, /four to eight purposeful K shots/u);
  assert.match(build, /Granular richness contract/u);
  assert.match(build, /never thin a scene to save output/u);
  assert.match(build, /at most 12 total people/u);
  assert.match(build, /Never copy a few-shot seed by habit/u);
  assert.match(build, /default generated room envelope is 5 m with the v3\.8 3 m storey/u);
  assert.match(build, /never use a prop-sized P shell as a substitute for a usable building/u);
  assert.doesNotMatch(build, /Do not write A, K, or D lines during build/u);
  assert.match(assemblies, /assembly hs id=rule\.building\.shared kind=building shell=hs required=rm/u);
  assert.match(assemblies, /assembly rom id=assembly\.room\.furnished kind=room shell=rm required=type/u);
});

test('BUILD few-shots are legal, varied, camera-covered, and use supported room types', () => {
  const examples = registry.prompt.examples.build;
  const seeds = new Set();
  assert.ok(examples.length >= 6);
  for (const example of examples) {
    const source = example.output.join('\n');
    assert.doesNotMatch(source, /type=(?:kitchen|living|bathroom|office|bedroom|reading)\b/u, example.id);
    assert.doesNotMatch(source, /^P\s+\w+\s+\S+\s+@[A-Za-z][A-Za-z0-9_.-]*$/mu, example.id);
    assert.ok((source.match(/^K\b/gmu) ?? []).length >= 2, example.id + ' camera coverage');
    assert.ok((source.match(/^M\b/gmu) ?? []).length >= 1, example.id + ' material coverage');
    const seed = /^W\b[^\n]*\bseed=(\d+)/mu.exec(source)?.[1];
    assert.ok(seed, example.id + ' seed');
    assert.equal(seeds.has(seed), false, example.id + ' unique seed');
    seeds.add(seed);
    const compiled = compileSpatialLang(source, registry);
    assert.ok(compiled.scene.cameras.length >= 2, example.id + ' compiled cameras');
    assert.ok(compiled.scene.stats.people <= 12, example.id + ' low-RAM people');
  }
});

test('the live agent consumes only generated fixed-profile prompt text', () => {
  const build = generatedSystemPrompt(registry, 'BUILD');
  const acts = generatedSystemPrompt(registry, 'ACTS');
  assert.equal(buildSystemPrompt(registry), build);
  assert.equal(buildSystemPrompt(registry, 'ACTS'), acts);
  assert.match(build, /=== M8 BUILD-INSTRUCT/u);
  assert.match(build, /Explicit functional-focus contract/u);
  assert.match(build, /MUST instantiate it as a distinct P entity/u);
  assert.match(build, /supplies ANCHOR, use face=<that emitted prop id> on C/u);
  assert.match(build, /never add an unrequested entity solely to satisfy face=/u);
  assert.doesNotMatch(build, /=== M9 ACTS-INSTRUCT/u);
  assert.match(acts, /=== M2 CATALOG/u);
  assert.match(acts, / id=primitive\.cube /u);
  assert.match(acts, /=== M9 ACTS-INSTRUCT/u);
  assert.doesNotMatch(acts, /=== M8 BUILD-INSTRUCT/u);
  assert.doesNotMatch(acts, /at least one square mile/u);
});

test('artifact writer emits deterministic stamped BUILD, ACTS, and manifest files', async () => {
  const output = await mkdtemp(join(tmpdir(), 'spatiallang-prompts-'));
  try {
    const first = await writePromptArtifacts(registry, output);
    const before = await Promise.all(first.written.map((filename) => readFile(join(output, filename), 'utf8')));
    const second = await writePromptArtifacts(registry, output);
    const after = await Promise.all(second.written.map((filename) => readFile(join(output, filename), 'utf8')));
    assert.deepEqual(first.written.sort(), [
      'spatiallang-acts.prompt.txt',
      'spatiallang-build.prompt.txt',
      'spatiallang-prompts.manifest.json',
    ]);
    assert.deepEqual(after, before);
    const manifest = JSON.parse(await readFile(join(output, 'spatiallang-prompts.manifest.json'), 'utf8'));
    assert.equal(manifest.registry.stamp, registrySha256(registry));
    assert.match(manifest.profiles.BUILD.stamp, SHA256);
    assert.match(manifest.profiles.ACTS.stamp, SHA256);
  } finally {
    await rm(output, { recursive: true, force: true });
  }
});

test('staging validator accepts a complete isolated candidate and its deterministic fixture', async () => {
  const staging = await mkdtemp(join(tmpdir(), 'spatiallang-staging-'));
  try {
    const candidate = await candidateWithFixture(staging);
    const result = await validateRegistryCandidate(candidate, { registry, stagingDirectory: staging, target: 'valid.candidate.json' });
    assert.equal(result.ok, true, result.repairLines.join('\n'));
    await writeFile(join(staging, 'valid.candidate.json'), JSON.stringify(candidate, null, 2) + '\n');
    const directory = await validateStagingDirectory({ registry, stagingDirectory: staging });
    assert.equal(directory.ok, true, directory.repairLines.join('\n'));
    assert.equal(directory.files, 1);
    assert.equal(directory.valid, 1);
  } finally {
    await rm(staging, { recursive: true, force: true });
  }
});

test('staging failures use E! repairs for semver, uniqueness, placement, fixture, and edit distance', async () => {
  const staging = await mkdtemp(join(tmpdir(), 'spatiallang-staging-bad-'));
  try {
    const duplicate = await candidateWithFixture(staging, {
      version: 'v1',
      code: registry.entries[0].code,
      id: registry.entries[0].id,
      placement: null,
      deterministicFixture: {
        path: 'fixtures/missing.fixture.json',
        seed: 1,
        sha256: 'sha256:' + '0'.repeat(64),
      },
    });
    const failed = await validateRegistryCandidate(duplicate, {
      registry,
      stagingDirectory: staging,
      target: 'broken.candidate.json',
    });
    assert.equal(failed.ok, false);
    const codes = new Set(failed.issues.map((item) => item.code));
    for (const code of ['REG101', 'REG104', 'REG105', 'REG107', 'REG108']) assert.ok(codes.has(code), code);
    assert.ok(failed.repairLines.every((line) => line.startsWith('E! REG')));

    const reference = registry.entries.find((entry) => entry.category === 'interior' && entry.code.length === 2);
    const nearCode = chooseNearCode(reference);
    const near = await candidateWithFixture(staging, {
      code: nearCode,
      id: 'mesh.candidate.' + nearCode,
      category: reference.category,
    });
    const nearResult = await validateRegistryCandidate(near, {
      registry,
      stagingDirectory: staging,
      target: 'near.candidate.json',
    });
    assert.ok(nearResult.issues.some((item) => item.code === 'REG106'));
  } finally {
    await rm(staging, { recursive: true, force: true });
  }
});
