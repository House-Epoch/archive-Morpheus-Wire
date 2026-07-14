import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const PROFILE_FILES = {
  BUILD: 'spatiallang-build.prompt.txt',
  ACTS: 'spatiallang-acts.prompt.txt',
};

const RUNTIME_REGISTRY_KEYS = new Set([
  'byCode',
  'byGlyph',
  'byId',
  'statementsByPrefix',
  'materialsByCode',
  'relationsByCode',
  'posesByCode',
  'camerasByCode',
  'rulesByCode',
]);

function normalizeStable(value) {
  if (Array.isArray(value)) return value.map(normalizeStable);
  if (!value || typeof value !== 'object') return value;
  const out = {};
  for (const key of Object.keys(value).sort()) {
    const child = value[key];
    if (child !== undefined && typeof child !== 'function') out[key] = normalizeStable(child);
  }
  return out;
}

export function stableStringify(value) {
  return JSON.stringify(normalizeStable(value));
}

export function sha256Stamp(value) {
  const bytes = typeof value === 'string' ? value : stableStringify(value);
  return 'sha256:' + createHash('sha256').update(bytes, 'utf8').digest('hex');
}

/** Remove loader-only Maps so raw JSON and a loaded registry receive one stamp. */
export function canonicalRegistryPayload(registry) {
  const payload = {};
  for (const [key, value] of Object.entries(registry ?? {})) {
    if (!RUNTIME_REGISTRY_KEYS.has(key)) payload[key] = value;
  }
  return payload;
}

export function registrySha256(registry) {
  return sha256Stamp(canonicalRegistryPayload(registry));
}

function promptConfig(registry) {
  const prompt = registry?.prompt;
  if (!prompt || prompt.format !== 'spatiallang-prompt-registry') {
    const error = new Error('Registry does not contain the SpatialLang prompt module inventory');
    error.code = 'PROMPT_REGISTRY_MISSING';
    throw error;
  }
  return prompt;
}

function moduleById(registry, id) {
  const module = promptConfig(registry).modules.find((item) => item.id === id);
  if (!module) {
    const error = new Error('Unknown prompt module ' + id);
    error.code = 'PROMPT_MODULE_UNKNOWN';
    throw error;
  }
  return module;
}

function compactTags(tags) {
  return Array.isArray(tags) && tags.length ? tags.join(',') : '-';
}

function compactPlacement(entry) {
  if (!entry.placement) return 'pending';
  return stableStringify(entry.placement);
}

function compactAnchors(entry) {
  const anchors = entry.anchorSets ?? entry.anchors;
  if (!Array.isArray(anchors) || anchors.length === 0) return '-';
  return anchors
    .map((anchor) => (typeof anchor === 'string' ? anchor : anchor.id ?? anchor.name ?? stableStringify(anchor)))
    .join(',');
}

function renderGrammar(registry, module) {
  const lines = [];
  for (const statement of registry.statements) {
    lines.push('statement ' + statement.prefix + ' ' + statement.id + ' — ' + statement.semantics);
  }
  lines.push(...(module.policy ?? []));
  return lines;
}

/**
 * M2 keeps fixed namespaces first and the append-only object catalog last.
 * Appending an entry therefore appends bytes without rewriting the old M2 text.
 */
function renderCatalog(registry, variant) {
  const slim = variant === 'slim';
  const lines = [
    'materials ' + registry.materials.map((item) => item.code + '=' + item.id).join(' '),
  ];
  for (const entry of registry.entries) {
    if (slim) {
      lines.push('object ' + entry.code + ' affordances=' + compactTags(entry.affordances));
    } else {
      lines.push(
        [
          'object',
          entry.code,
          'id=' + entry.id,
          'kind=' + entry.kind,
          'category=' + entry.category,
          'affordances=' + compactTags(entry.affordances),
          'placement=' + compactPlacement(entry),
          'anchors=' + compactAnchors(entry),
        ].join(' '),
      );
    }
  }
  return lines;
}

function renderAssemblies(registry, module) {
  const lines = [...(module.policy ?? [])];
  for (const rule of registry.rules) {
    lines.push(
      [
        'assembly',
        rule.code,
        'id=' + rule.id,
        'kind=' + (rule.kind ?? 'unknown'),
        'shell=' + (rule.shellCode ?? '-'),
        'required=' + (rule.mandatoryModifier ?? '-'),
        '—',
        rule.semantics,
      ].join(' '),
    );
  }
  return lines;
}

function renderActs(registry, module) {
  const lines = [
    'relations ' +
      registry.relations
        .map((item) => item.code + (item.targetAffordance ? '[' + item.targetAffordance + ']' : ''))
        .join(' '),
    'poses ' + registry.poses.map((item) => item.code).join(' '),
    'cameras ' + registry.cameras.map((item) => item.code).join(' '),
  ];
  lines.push(...(module.policy ?? []));
  return lines;
}

function renderExamples(registry, module) {
  const examples = promptConfig(registry).examples?.[module.exampleSet];
  if (!Array.isArray(examples) || examples.length === 0) {
    throw new Error('Prompt example set is missing: ' + module.exampleSet);
  }
  const lines = [];
  for (const example of examples) {
    lines.push('NL [' + example.id + '] ' + example.input);
    lines.push(...example.output);
    lines.push('END [' + example.id + ']');
  }
  return lines;
}

export function renderPromptModule(registry, id, variant = 'full') {
  const module = moduleById(registry, id);
  let lines;
  if (module.kind === 'authored') {
    lines = module.lines;
  } else {
    switch (module.renderer) {
      case 'grammar':
        lines = renderGrammar(registry, module);
        break;
      case 'catalog':
        if (!module.variants?.includes(variant)) throw new Error('Unsupported ' + id + ' variant ' + variant);
        lines = renderCatalog(registry, variant);
        break;
      case 'assemblies':
        lines = renderAssemblies(registry, module);
        break;
      case 'acts':
        lines = renderActs(registry, module);
        break;
      case 'examples':
        lines = renderExamples(registry, module);
        break;
      default:
        throw new Error('Prompt module ' + id + ' has no supported renderer');
    }
  }
  const normalizedVariant = module.variants ? variant : 'default';
  const text = lines.join('\n');
  return Object.freeze({
    id: module.id,
    name: module.name,
    version: module.version,
    variant: normalizedVariant,
    text,
    stamp: sha256Stamp({ id: module.id, version: module.version, variant: normalizedVariant, text }),
  });
}

function renderProfile(registry, profile, registryStamp) {
  const modules = profile.composition.map((part) => {
    const rendered = renderPromptModule(registry, part.module, part.variant ?? 'full');
    return Object.freeze({ ...rendered, slot: part.slot ?? part.module });
  });
  const body = modules
    .map(
      (module) =>
        '=== ' +
        module.slot +
        ' ' +
        module.name +
        ' version=' +
        module.version +
        ' stamp=' +
        module.stamp +
        ' ===\n' +
        module.text,
    )
    .join('\n\n');
  const stamp = sha256Stamp({
    id: profile.id,
    version: profile.version,
    registryStamp,
    composition: modules.map((module) => ({
      slot: module.slot,
      id: module.id,
      version: module.version,
      variant: module.variant,
      stamp: module.stamp,
    })),
    body,
  });
  const moduleLine = modules
    .map((module) => module.slot + '@' + module.version + '[' + module.stamp + ']')
    .join('+');
  const text = [
    'SPATIALLANG-PROMPT profile=' + profile.id + ' version=' + profile.version,
    'registry-stamp=' + registryStamp,
    'profile-stamp=' + stamp,
    'modules=' + moduleLine,
    '',
    body,
  ].join('\n');
  return Object.freeze({
    id: profile.id,
    version: profile.version,
    stamp,
    registryStamp,
    composition: Object.freeze(modules.map((module) => module.slot)),
    modules: Object.freeze(modules),
    text,
  });
}

export function generatePromptArtifacts(registry) {
  const prompt = promptConfig(registry);
  const registryStamp = registrySha256(registry);
  const profiles = {};
  for (const profile of prompt.profiles) profiles[profile.id] = renderProfile(registry, profile, registryStamp);

  const modules = {};
  for (const module of prompt.modules) {
    const variants = module.variants ?? ['default'];
    modules[module.id] = {
      name: module.name,
      version: module.version,
      variants: Object.fromEntries(
        variants.map((variant) => {
          const rendered = renderPromptModule(registry, module.id, variant === 'default' ? 'full' : variant);
          return [variant, rendered.stamp];
        }),
      ),
    };
  }

  const manifest = {
    format: 'spatiallang-prompt-artifacts',
    formatVersion: '1.0.0',
    designVersion: prompt.designVersion,
    hashAlgorithm: 'sha256',
    registry: {
      id: registry.id,
      version: registry.version,
      stamp: registryStamp,
    },
    modules,
    profiles: Object.fromEntries(
      Object.values(profiles).map((profile) => [
        profile.id,
        {
          version: profile.version,
          stamp: profile.stamp,
          file: PROFILE_FILES[profile.id],
          composition: profile.composition,
          modules: profile.modules.map((module) => ({
            slot: module.slot,
            id: module.id,
            version: module.version,
            variant: module.variant,
            stamp: module.stamp,
          })),
        },
      ]),
    ),
  };

  return Object.freeze({ registryStamp, manifest, profiles: Object.freeze(profiles) });
}

export function generatedSystemPrompt(registry, profileId = 'BUILD') {
  const profile = generatePromptArtifacts(registry).profiles[String(profileId).toUpperCase()];
  if (!profile) {
    const error = new Error('Unknown fixed prompt profile ' + profileId);
    error.code = 'PROMPT_PROFILE_UNKNOWN';
    throw error;
  }
  return profile.text;
}

export async function writePromptArtifacts(registry, outputDirectory) {
  const output = resolve(outputDirectory);
  const artifacts = generatePromptArtifacts(registry);
  await mkdir(output, { recursive: true });
  const written = [];
  for (const profile of Object.values(artifacts.profiles)) {
    const filename = PROFILE_FILES[profile.id];
    await writeFile(resolve(output, filename), profile.text + '\n', 'utf8');
    written.push(filename);
  }
  const manifestFile = 'spatiallang-prompts.manifest.json';
  await writeFile(resolve(output, manifestFile), JSON.stringify(artifacts.manifest, null, 2) + '\n', 'utf8');
  written.push(manifestFile);
  return { output, written, ...artifacts };
}
