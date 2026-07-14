import { generateSpatialLangWithGrok } from './agent.mjs';
import { compileSpatialLang, SpatialLangSemanticError } from './mtl/compiler.mjs';
import { SpatialLangSyntaxError } from './mtl/parser.mjs';
import { AgentSecurityError, assertSafeAgentSource, scanUserPrompt } from './agent/adversarial.mjs';

export const MAX_GENERATION_ATTEMPTS = 3;
const VALIDATION_RETRY_WARNING = 'Grok regenerated after the deterministic SpatialLang validator rejected an earlier draft.';
const PROVIDER_RETRY_WARNING = 'Grok retried after an incomplete or unreadable structured response.';
const RETRYABLE_PROVIDER_ERRORS = new Set([
  'XAI_INVALID_OUTPUT',
  'XAI_INCOMPLETE',
  'XAI_TIMEOUT',
  'XAI_500',
  'XAI_502',
  'XAI_503',
  'XAI_504',
]);
const QUALITY_RETRY_WARNING = 'Grok regenerated after the deterministic scene-quality gate found an under-specified world.';
const COUNT_WORDS = Object.freeze({
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  eleven: 11,
  twelve: 12,
});
const COUNT_TOKEN = '(?:\\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)';
const ROOM_TYPES = Object.freeze([
  'bedrooms?',
  'bathrooms?',
  'kitchens?',
  'living[ -]rooms?',
  'dining[ -]rooms?',
  'guest[ -]rooms?',
  'laundry[ -]rooms?',
  'stud(?:y|ies)',
  'offices?',
  'nurser(?:y|ies)',
  'librar(?:y|ies)',
  'foyers?',
  'lounges?',
  'garages?',
  'classrooms?',
]);
const ROOM_OBJECT_SUFFIX = '(?:accessories|appliances?|beds?|benches?|books?|cabinets?|chairs?|counters?|desks?|doors?|furniture|islands?|lamps?|mirrors?|shelves?|signs?|sinks?|sofas?|tables?|tiles?|windows?)';
const ROOM_UNIT = '(?:rooms|room(?![ -]' + ROOM_OBJECT_SUFFIX + '))';
const STORY_UNIT = '(?:floors|floor(?![ -](?:lamps?|mats?|tiles?))|storeys?|stories|story(?![ -](?:arcs?|books?|lines?)))';
const STRUCTURAL_STACK_ROLES = new Set([
  'anchor-socket',
  'arrangement-root',
  'assembly-root',
  'balcony',
  'door',
  'floor',
  'hallway',
  'room',
  'shell',
  'stair',
  'vehicle-interior',
  'vehicle-shell',
  'wall',
  'window',
]);
const INTENTIONAL_STACKING = /\b(?:cluster(?:ed|ing)?|heap(?:ed|ing)?|overlap(?:ped|ping)?|pile(?:d|s|up)?|stack(?:ed|ing|s)?|same (?:coordinates?|place|position|spot)|on top of (?:each other|one another))\b/u;

function normalizedBrief(prompt) {
  return String(prompt ?? '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\u2012-\u2015]/gu, '-');
}

function requestedCount(token) {
  const numeric = /^\d+$/u.test(token) ? Number(token) : COUNT_WORDS[token];
  return Number.isSafeInteger(numeric) && numeric >= 1 && numeric <= 20 ? numeric : null;
}

function maximumCount(text, expression) {
  let maximum = 0;
  for (const match of text.matchAll(expression)) {
    const value = requestedCount(match[1]);
    if (value != null) maximum = Math.max(maximum, value);
  }
  return maximum;
}

/**
 * Infer only high-confidence, objectively checkable requirements from a brief.
 * A simple room/object request intentionally produces no minimum-size gate.
 */
export function inferAgentQualityRequirements(prompt) {
  const text = normalizedBrief(prompt);
  const buildingContext = /\b(?:apartment|building|cabin|cottage|floor[ -]?plan|home|hotel|house|interior|mansion|residence|school|structure|tower|villa)\b/u.test(text);
  const genericRoomCount = maximumCount(
    text,
    new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+(?:(?:connected|different|distinct|furnished|individual|separate)[ -]+){0,2}' + ROOM_UNIT + '\\b', 'gu'),
  );
  let typedRoomTotal = 0;
  for (const pattern of ROOM_TYPES) {
    typedRoomTotal += maximumCount(
      text,
      new RegExp(
        '\\b(' + COUNT_TOKEN + ')[ -]+(?:distinct[ -]+|separate[ -]+)?(?:' + pattern + ')(?![ -]' + ROOM_OBJECT_SUFFIX + ')\\b',
        'gu',
      ),
    );
  }
  const namedRoomTypes = ROOM_TYPES.filter(
    (pattern) => new RegExp('\\b' + pattern + '(?![ -]' + ROOM_OBJECT_SUFFIX + ')\\b', 'u').test(text),
  ).length;
  let minimumRooms = Math.max(genericRoomCount, typedRoomTotal);
  if (/\bmulti[ -]room\b/u.test(text) || /\bmultiple[ -]+(?:distinct[ -]+|separate[ -]+)?rooms?\b/u.test(text)) {
    minimumRooms = Math.max(minimumRooms, 2);
  }
  if (/\bseveral[ -]+(?:distinct[ -]+|separate[ -]+)?rooms?\b/u.test(text)) minimumRooms = Math.max(minimumRooms, 3);
  if (buildingContext && namedRoomTypes >= 2) minimumRooms = Math.max(minimumRooms, namedRoomTypes);

  let minimumStories = Math.max(
    maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+(?:floors|storeys?)\\b', 'gu')),
    maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+stories?[ -]+(?:high|tall)\\b', 'gu')),
  );
  if (buildingContext) {
    minimumStories = Math.max(
      minimumStories,
      maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+' + STORY_UNIT + '\\b', 'gu')),
      maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+levels?\\b', 'gu')),
    );
  }
  if (buildingContext && (/\bmulti[ -]+stor(?:ey|y)\b/u.test(text) || /\bmultiple[ -]+(?:floors?|stor(?:eys|ies))\b/u.test(text))) {
    minimumStories = Math.max(minimumStories, 2);
  }

  const interiorCamera = /\b(?:cutaway|dollhouse|indoor|inside|interior|room)[ -]+(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)\b/u.test(text)
    || /\b(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)[ -]+(?:inside|of[ -]+the[ -]+interior|through[ -]+the[ -]+interior)\b/u.test(text);
  const explicitCamera = interiorCamera
    || /\b(?:aerial|close[ -]?up|orbit|wide)[ -]+(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)\b/u.test(text)
    || /\b(?:add|include|provide|use)[ -]+(?:an?[ -]+|one[ -]+|two[ -]+|three[ -]+|\d+[ -]+)?(?:camera[ -]+(?:angles?|shots?|views?)|shots?)\b/u.test(text);
  const fullActivation = /\b(?:activate[ -]+(?:the[ -]+)?full[ -]+world|full[ -]+activation|full[ -]+world[ -]+activation|fully[ -]+activate(?:d)?[ -]+(?:the[ -]+)?world|world[ -]+fully[ -]+activate(?:d)?)\b/u.test(text);
  const allowSubgrade = /\b(?:basements?|below[ -]?grade|buried|caves?|subterranean|underground)\b/u.test(text);

  if (interiorCamera) minimumRooms = Math.max(minimumRooms, 1);
  if (fullActivation && buildingContext) minimumRooms = Math.max(minimumRooms, 1);
  if (minimumStories >= 2 && buildingContext && /\b(?:floor[ -]?plan|inside|interior|rooms?)\b/u.test(text)) {
    minimumRooms = Math.max(minimumRooms, minimumStories);
  }

  return Object.freeze({
    minimumRooms,
    minimumStories,
    minimumCameras: explicitCamera ? 1 : 0,
    fullActivation,
    allowStacking: INTENTIONAL_STACKING.test(text),
    allowSubgrade,
  });
}

function representativeEntities(scene) {
  const byId = new Map();
  for (const primitive of scene?.primitives ?? []) {
    const id = primitive?.entityId ?? primitive?.id;
    if (!id || byId.has(id) || !Array.isArray(primitive.position)) continue;
    byId.set(id, primitive);
  }
  return byId;
}

function excessiveHeterogeneousStack(entities) {
  const cells = new Map();
  for (const [id, entity] of entities) {
    if (STRUCTURAL_STACK_ROLES.has(entity.role)) continue;
    const x = Number(entity.position?.[0]);
    const z = Number(entity.position?.[2]);
    if (!Number.isFinite(x) || !Number.isFinite(z)) continue;
    const key = Math.round(x * 4) + ':' + Math.round(z * 4);
    const group = cells.get(key) ?? [];
    group.push({
      id,
      signature: entity.semanticId ?? entity.entityCode ?? entity.kind ?? entity.role ?? id,
    });
    cells.set(key, group);
  }
  let worst = null;
  for (const group of cells.values()) {
    const heterogeneous = new Set(group.map((item) => item.signature)).size;
    if (group.length < 6 || heterogeneous < 4) continue;
    if (!worst || group.length > worst.entities || (group.length === worst.entities && heterogeneous > worst.heterogeneous)) {
      worst = { entities: group.length, heterogeneous };
    }
  }
  return worst;
}

/** Return deterministic scene metrics and quality issues without throwing. */
export function evaluateAgentSceneQuality(prompt, compiled) {
  const requirements = inferAgentQualityRequirements(prompt);
  const scene = compiled?.scene ?? {};
  const entities = representativeEntities(scene);
  const roomIds = new Set();
  const floorLevels = new Set();
  const semanticTypes = new Set();
  for (const [id, entity] of entities) {
    if (entity.role === 'room') roomIds.add(id);
    if ((entity.role === 'floor' || entity.role === 'room') && Number.isFinite(Number(entity.floor))) {
      floorLevels.add(Number(entity.floor));
    }
    if (entity.semanticId || entity.entityCode) semanticTypes.add(entity.semanticId ?? entity.entityCode);
  }
  let manifestStories = 0;
  for (const rule of compiled?.resolutionManifest?.rules ?? []) {
    if (Number.isFinite(Number(rule.storiesAbove))) manifestStories = Math.max(manifestStories, Number(rule.storiesAbove));
  }
  const metrics = Object.freeze({
    rooms: roomIds.size,
    stories: Math.max(floorLevels.size, manifestStories),
    cameras: Array.isArray(scene.cameras) ? scene.cameras.length : 0,
    entities: entities.size,
    semanticTypes: semanticTypes.size,
  });
  const issues = [];
  if (requirements.minimumRooms > metrics.rooms) {
    issues.push({ check: 'rooms', expected: requirements.minimumRooms, actual: metrics.rooms });
  }
  if (requirements.minimumStories > metrics.stories) {
    issues.push({ check: 'stories', expected: requirements.minimumStories, actual: metrics.stories });
  }
  if (requirements.minimumCameras > metrics.cameras) {
    issues.push({ check: 'cameras', expected: requirements.minimumCameras, actual: metrics.cameras });
  }
  if (requirements.fullActivation && metrics.entities < 10) {
    issues.push({ check: 'activation-entities', expected: 10, actual: metrics.entities });
  }
  if (requirements.fullActivation && metrics.semanticTypes < 5) {
    issues.push({ check: 'activation-variety', expected: 5, actual: metrics.semanticTypes });
  }
  if (!requirements.allowStacking) {
    const stack = excessiveHeterogeneousStack(entities);
    if (stack) issues.push({ check: 'xz-stack', expected: 5, actual: stack.entities, heterogeneous: stack.heterogeneous });
  }
  if (requirements.fullActivation && !requirements.allowSubgrade) {
    const buried = [...entities.values()].filter((entity) => {
      if (STRUCTURAL_STACK_ROLES.has(entity.role)) return false;
      const y = Number(entity.position?.[1]);
      return Number.isFinite(y) && y < -4;
    }).length;
    if (buried) issues.push({ check: 'buried-content', expected: 0, actual: buried });
  }
  return Object.freeze({ requirements, metrics, issues: Object.freeze(issues) });
}

export class AgentQualityError extends Error {
  constructor(report) {
    const detail = report.issues
      .map((issue) => issue.check + '=' + issue.actual + '/' + issue.expected)
      .join('; ');
    const checks = new Set(report.issues.map((issue) => issue.check));
    const actions = [];
    if (checks.has('rooms')) actions.push('materialize the requested distinct rooms with room/building assemblies');
    if (checks.has('stories')) actions.push('use a multi-story assembly with the requested realized story count');
    if (checks.has('cameras')) actions.push('author at least one requested K camera line');
    if (checks.has('activation-entities') || checks.has('activation-variety')) actions.push('activate more varied renderable world content');
    if (checks.has('xz-stack')) actions.push('spread heterogeneous entities across distinct XZ positions or solver-managed interiors');
    if (checks.has('buried-content')) actions.push('keep ground-level site content at @x,0,z and reserve negative Y for requested below-grade spaces');
    super('Compiled scene fails the deterministic brief-quality gate (' + detail + '). Regenerate and ' + actions.join('; ') + '.');
    this.name = 'AgentQualityError';
    this.code = 'QUALITY_UNDERSPECIFIED';
    this.site = 'DOC';
    this.report = report;
    this.repairLine = 'E! DOC quality-under-specified ' + report.issues
      .map((issue) => issue.check + '=' + issue.actual + '/' + issue.expected)
      .join(' ');
  }
}

function assertAgentSceneQuality(prompt, compiled) {
  const report = evaluateAgentSceneQuality(prompt, compiled);
  if (report.issues.length) throw new AgentQualityError(report);
  return report;
}

function aggregateUsage(records, attempts) {
  if (records.length !== attempts || records.some((usage) => !usage)) return null;
  const fields = ['inputTokens', 'outputTokens', 'totalTokens', 'cachedTokens', 'costUsdTicks'];
  const total = {};
  for (const field of fields) {
    const values = records.map((usage) => usage[field]);
    total[field] = values.every((value) => typeof value === 'number' && Number.isFinite(value))
      ? values.reduce((sum, value) => sum + value, 0)
      : null;
  }
  total.attempts = attempts;
  return total;
}

function decorateAgent(agent, usageRecords, retentionRecords, attempts, retryWarning) {
  return {
    ...agent,
    warnings: retryWarning ? [retryWarning, ...(agent.warnings ?? [])] : agent.warnings ?? [],
    usage: aggregateUsage(usageRecords, attempts),
    generationAttempts: attempts,
    zeroDataRetention: retentionRecords.length > 0 && retentionRecords.every(Boolean),
  };
}

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
}

/**
 * Three failed E! repairs terminate deterministically.  When the validator
 * supplied sugg=, the engine may make that one substitution and must expose it
 * on the result; no silent correction and no unbounded loop.
 */
function applyEngineSuggestion(source, error) {
  const suggestion = error?.suggestion ?? /(?:^|\s)sugg=([^\s]+)/u.exec(error?.repairLine ?? '')?.[1];
  if (!suggestion || !error?.site?.startsWith('P:')) return null;
  const id = error.site.slice(2);
  const pattern = new RegExp('(^|\\n)([ \\t]*(?:D[ \\t]+add[ \\t]+)?P[ \\t]+)([^ \\t\\r\\n]+)([ \\t]+' + escapeRegExp(id) + '(?:[ \\t]|$))', 'u');
  const match = pattern.exec(source);
  if (!match) return null;
  const correctedSource = source.slice(0, match.index) + match[1] + match[2] + suggestion + match[4] + source.slice(match.index + match[0].length);
  return {
    source: correctedSource,
    site: error.site,
    from: match[3],
    to: suggestion,
    repairLine: error.repairLine,
    loud: true,
  };
}

export class AgentValidationError extends Error {
  constructor(cause, agent) {
    super(cause.message, { cause });
    this.name = 'AgentValidationError';
    this.code = cause.code;
    this.repairLine = cause.repairLine;
    this.agent = agent;
  }
}

export async function generateValidatedScene({
  apiKey,
  prompt,
  registry,
  traceId,
  generate = generateSpatialLangWithGrok,
}) {
  const usageRecords = [];
  const retentionRecords = [];
  let validationFeedback = null;
  let retryWarning = null;
  const promptRisk = scanUserPrompt(prompt);

  for (let attempt = 1; attempt <= MAX_GENERATION_ATTEMPTS; attempt += 1) {
    let agent;
    try {
      agent = await generate({
        apiKey,
        prompt,
        registry,
        traceId: attempt === 1 ? traceId : traceId + '-retry-' + attempt,
        validationFeedback,
      });
    } catch (error) {
      if (error.usage) usageRecords.push(error.usage);
      if (typeof error.zeroDataRetention === 'boolean') retentionRecords.push(error.zeroDataRetention);
      if (attempt < MAX_GENERATION_ATTEMPTS && RETRYABLE_PROVIDER_ERRORS.has(error.code)) {
        retryWarning = PROVIDER_RETRY_WARNING;
        validationFeedback = null;
        continue;
      }
      throw error;
    }
    usageRecords.push(agent.usage);
    retentionRecords.push(agent.zeroDataRetention);

    try {
      // Security scan before compile — never execute hostile model payloads.
      assertSafeAgentSource(agent.source);
      // Strip any model-claimed spatial query answers; engine recompute only (MCG-AGENT-NO-TRUST-QUERY).
      const safeAgent = {
        ...agent,
        queryResults: undefined,
        queries: undefined,
        spatialAnswers: undefined,
      };
      const compiled = compileSpatialLang(safeAgent.source, registry);
      assertAgentSceneQuality(prompt, compiled);
      // compiled.scene.queries are always from runSpatialQuery after geometry finalization.
      const decorated = decorateAgent(safeAgent, usageRecords, retentionRecords, attempt, retryWarning);
      if (promptRisk.risky) {
        decorated.warnings = [
          'User prompt flagged for injection-like content; output still locally validated.',
          ...(decorated.warnings ?? []),
        ];
        decorated.promptRiskFlags = promptRisk.flags;
      }
      decorated.queryPolicy = 'engine-only';
      return {
        agent: decorated,
        compiled,
        queryPolicy: 'engine-only',
      };
    } catch (error) {
      if (error instanceof AgentQualityError) {
        if (attempt === MAX_GENERATION_ATTEMPTS) {
          throw new AgentValidationError(
            error,
            decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
          );
        }
        retryWarning = QUALITY_RETRY_WARNING;
        validationFeedback = {
          code: error.code,
          message: String(error.message).slice(0, 500),
          repairLine: error.repairLine,
        };
        continue;
      }
      if (error instanceof AgentSecurityError) {
        if (attempt === MAX_GENERATION_ATTEMPTS) {
          throw new AgentValidationError(
            error,
            decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
          );
        }
        retryWarning = VALIDATION_RETRY_WARNING;
        validationFeedback = {
          code: error.code,
          message: String(error.message).slice(0, 500),
          repairLine: error.repairLine,
        };
        continue;
      }
      if (!(error instanceof SpatialLangSyntaxError) && !(error instanceof SpatialLangSemanticError)) throw error;
      if (attempt === MAX_GENERATION_ATTEMPTS) {
        const substitution = applyEngineSuggestion(agent.source, error);
        if (substitution) {
          try {
            assertSafeAgentSource(substitution.source);
            const compiled = compileSpatialLang(substitution.source, registry);
            const decorated = decorateAgent(
              { ...agent, source: substitution.source },
              usageRecords,
              retentionRecords,
              attempt,
              retryWarning,
            );
            assertAgentSceneQuality(prompt, compiled);
            decorated.warnings = [
              'ENGINE SUBSTITUTION after three failed E! repairs: ' + substitution.site + ' ' + substitution.from + '→' + substitution.to + '.',
              ...(decorated.warnings ?? []),
            ];
            decorated.engineSubstitution = substitution;
            decorated.queryPolicy = 'engine-only';
            return { agent: decorated, compiled, queryPolicy: 'engine-only', engineSubstitution: substitution };
          } catch (substitutionError) {
            if (substitutionError instanceof AgentQualityError) {
              throw new AgentValidationError(
                substitutionError,
                decorateAgent(
                  { ...agent, source: substitution.source },
                  usageRecords,
                  retentionRecords,
                  attempt,
                  retryWarning,
                ),
              );
            }
            // If the deterministic substitution does not produce a valid world,
            // surface the original hard failure; never attempt another repair.
          }
        }
        throw new AgentValidationError(
          error,
          decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
        );
      }
      retryWarning = VALIDATION_RETRY_WARNING;
      validationFeedback = {
        code: error.code,
        message: String(error.message).slice(0, 500),
        repairLine: error.repairLine,
      };
    }
  }

  throw new Error('Generation attempt invariant failed');
}
