import {
  canonicalObjectCode,
  canonicalPoseCode,
  canonicalRelationCode,
  canonicalRuleCode,
} from '../registry/legacy-aliases.mjs';

const BIDI_CONTROL = /[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;
const INVALID_CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/u;
const OBJECT_CODE = /^[a-z][a-z0-9]{1,2}$/u;
const ASSEMBLY_CODE = /^[a-z]{2,3}$/u;
const IDENTIFIER = /^[a-z][a-z0-9_-]*$/u;
const ENTITY_ID = /^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*$/u;
const EXTRA_ID = /^Xt[1-9][0-9]*$/u;
const SELECTOR = /^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*\*$/u;
const NUMBER = /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/u;
const PREFIXES = new Set(['W', 'P', 'R', 'L', 'C', 'X', 'A', 'K', 'M', 'D', 'Q', 'E', 'E!', 'E?']);
const RELATIONS = new Set(['face', 'on', 'sit', 'lay', 'kne', 'gra']);
const POSES = new Set(['sit', 'run', 'walk', 'lean', 'idle', 'gst', 'war']);
const TARGETED_POSES = new Set(['sit', 'lay', 'kne']);
const CAMERAS = new Set(['wide', 'close', 'low', 'high', 'orbit', 'cut', 'auto']);
const MATERIALS = new Set(['wd', 'mt', 'gl', 'br', 'cc', 'fb']);
// city()/path() predate the 2-3 character assembly-code freeze and remain
// accepted wire aliases so existing source does not break.
const LEGACY_RULES = new Set(['city', 'path']);
const TOD = new Set(['dawn', 'day', 'dusk', 'night']);

function slug(value) {
  return String(value)
    .toLowerCase()
    .replace(/[^a-z0-9]+/gu, '-')
    .replace(/^-+|-+$/gu, '')
    .slice(0, 48) || 'invalid';
}

export class SpatialLangSyntaxError extends Error {
  constructor(message, line = 1, column = 1, prefix = 'DOC') {
    super(message + ' at ' + line + ':' + column);
    this.name = 'SpatialLangSyntaxError';
    this.code = 'MCG100';
    this.line = line;
    this.column = column;
    this.repairLine = 'E! ' + prefix + ':' + line + ' syntax msg=' + slug(message);
  }
}

export const MtlSyntaxError = SpatialLangSyntaxError;

function fail(message, line, column = 1, prefix = 'DOC') {
  throw new SpatialLangSyntaxError(message, line, column, prefix);
}

function stripComment(line, lineNumber) {
  let quoted = false;
  let escaped = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (escaped) {
      escaped = false;
      continue;
    }
    if (quoted && char === '\\') {
      escaped = true;
      continue;
    }
    if (char === '"') quoted = !quoted;
    else if (!quoted && char === '#') return line.slice(0, index);
  }
  if (quoted) fail('Unterminated quoted string', lineNumber, line.length, line.trimStart()[0] ?? 'DOC');
  return line;
}

function scanParts(text, separators, lineNumber, prefix) {
  const parts = [];
  let start = 0;
  let quoted = false;
  let escaped = false;
  let round = 0;
  let square = 0;
  const push = (end) => {
    const value = text.slice(start, end).trim();
    if (value) parts.push(value);
  };
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (escaped) {
      escaped = false;
      continue;
    }
    if (quoted && char === '\\') {
      escaped = true;
      continue;
    }
    if (char === '"') {
      quoted = !quoted;
      continue;
    }
    if (quoted) continue;
    if (char === '(') round += 1;
    else if (char === ')') round -= 1;
    else if (char === '[') square += 1;
    else if (char === ']') square -= 1;
    if (round < 0 || square < 0) fail('Unexpected closing delimiter', lineNumber, index + 1, prefix);
    if (round === 0 && square === 0 && separators(char)) {
      push(index);
      start = index + 1;
    }
  }
  if (quoted || round !== 0 || square !== 0) fail('Unclosed delimiter', lineNumber, text.length, prefix);
  push(text.length);
  return parts;
}

function tokens(text, lineNumber, prefix) {
  return scanParts(text.trim(), (char) => /\s/u.test(char), lineNumber, prefix);
}

function commaParts(text, lineNumber, prefix) {
  return scanParts(text, (char) => char === ',', lineNumber, prefix);
}

function semicolonParts(text, lineNumber, prefix) {
  return scanParts(text, (char) => char === ';', lineNumber, prefix);
}

function parseNumber(value, line, prefix, label = 'number') {
  if (!NUMBER.test(value)) fail('Invalid ' + label + ' ' + value, line, 1, prefix);
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) fail('Non-finite ' + label, line, 1, prefix);
  return Object.is(parsed, -0) ? 0 : parsed;
}

function parseInteger(value, line, prefix, label, minimum = 0) {
  const parsed = parseNumber(value, line, prefix, label);
  if (!Number.isSafeInteger(parsed) || parsed < minimum) {
    fail(label + ' must be an integer greater than or equal to ' + minimum, line, 1, prefix);
  }
  return parsed;
}

function parseScalar(value, line, prefix) {
  if (value.startsWith('"')) {
    try {
      const parsed = JSON.parse(value);
      if (typeof parsed !== 'string') fail('Quoted value must be a string', line, 1, prefix);
      return parsed;
    } catch (error) {
      if (error instanceof SpatialLangSyntaxError) throw error;
      fail('Invalid quoted string', line, 1, prefix);
    }
  }
  if (NUMBER.test(value)) return parseNumber(value, line, prefix);
  if (value === 'true') return true;
  if (value === 'false') return false;
  if (value === 'null') return null;
  return value;
}

function parseValue(value, line, prefix) {
  const parts = commaParts(value, line, prefix);
  return parts.length === 1 ? parseScalar(parts[0], line, prefix) : parts.map((part) => parseScalar(part, line, prefix));
}

function parseAssignment(token, line, prefix) {
  const equals = token.indexOf('=');
  if (equals < 1 || equals === token.length - 1) fail('Expected key=value token', line, 1, prefix);
  const key = token.slice(0, equals);
  if (!/^(?:[a-z][a-z0-9_-]*|x-[a-z][a-z0-9_-]*)$/u.test(key)) fail('Invalid parameter name ' + key, line, 1, prefix);
  return { key, value: parseValue(token.slice(equals + 1), line, prefix), rawValue: token.slice(equals + 1) };
}

function assertEntityId(value, line, prefix) {
  if (!ENTITY_ID.test(value)) fail('Invalid entity ID ' + value, line, 1, prefix);
  return value;
}

function assertReference(value, line, prefix) {
  if (!ENTITY_ID.test(value) && !EXTRA_ID.test(value) && !SELECTOR.test(value)) {
    fail('Invalid reference ' + value, line, 1, prefix);
  }
  return value;
}

function parsePosition(token, line, prefix) {
  if (!token.startsWith('@') || token.startsWith('@t=')) fail('Expected position', line, 1, prefix);
  const value = token.slice(1);
  if (value.includes(',')) {
    const coordinates = commaParts(value, line, prefix).map((part) => parseNumber(part, line, prefix, 'coordinate'));
    if (coordinates.length === 2) return { position: [coordinates[0], 0, coordinates[1]], atRef: null };
    if (coordinates.length !== 3) fail('Position requires x,z or x,y,z', line, 1, prefix);
    return { position: coordinates, atRef: null };
  }
  return { position: null, atRef: assertReference(value, line, prefix) };
}

function parseTime(token, line, prefix) {
  if (!token.startsWith('@t=')) fail('Expected @t= timestamp', line, 1, prefix);
  const value = parseNumber(token.slice(3), line, prefix, 'timestamp');
  if (value < 0) fail('Timestamp must be nonnegative', line, 1, prefix);
  return value;
}

function parseCall(token, line, prefix) {
  const open = token.indexOf('(');
  const close = token.lastIndexOf(')');
  if (open < 1 || close !== token.length - 1) fail('Expected name(...) call', line, 1, prefix);
  const name = token.slice(0, open);
  if (!IDENTIFIER.test(name)) fail('Invalid call name ' + name, line, 1, prefix);
  const body = token.slice(open + 1, close).trim();
  const rawArgs = body ? scanParts(body, (char) => char === ',' || /\s/u.test(char), line, prefix) : [];
  const positional = [];
  const named = {};
  for (const raw of rawArgs) {
    if (raw.includes('=')) {
      const assignment = parseAssignment(raw, line, prefix);
      if (Object.hasOwn(named, assignment.key)) fail('Duplicate argument ' + assignment.key, line, 1, prefix);
      named[assignment.key] = assignment.value;
    } else {
      positional.push(parseScalar(raw, line, prefix));
    }
  }
  return { name, positional, named };
}

function emptyPlacementModifiers() {
  return {
    position: null,
    atRef: null,
    rotation: [0, 0, 0],
    size: null,
    sizeIntentional: false,
    count: 1,
    density: null,
    variant: null,
    material: null,
    anchor: null,
    label: null,
    autofill: false,
    spline: null,
    extensions: {},
  };
}

function parsePlacementModifiers(values, line, prefix) {
  const result = emptyPlacementModifiers();
  for (const token of values) {
    if (token.startsWith('@')) {
      if (result.position || result.atRef) fail('Duplicate position', line, 1, prefix);
      Object.assign(result, parsePosition(token, line, prefix));
      continue;
    }
    if (token === '*') {
      result.autofill = true;
      continue;
    }
    if (token.startsWith('~(')) {
      if (!token.endsWith(')')) fail('Invalid spline', line, 1, prefix);
      const pointTokens = tokens(token.slice(2, -1), line, prefix);
      if (pointTokens.length < 2) fail('Spline requires at least two points', line, 1, prefix);
      result.spline = pointTokens.map((point) => {
        const parsed = parsePosition(point, line, prefix);
        if (!parsed.position) fail('Spline points must use coordinates', line, 1, prefix);
        return parsed.position;
      });
      continue;
    }
    if (token.startsWith('s!=')) {
      if (result.size) fail('Duplicate size modifier', line, 1, prefix);
      const value = parseValue(token.slice(3), line, prefix);
      if (!Array.isArray(value) || value.length !== 3 || value.some((item) => typeof item !== 'number' || item <= 0)) {
        fail('s! requires three positive numbers', line, 1, prefix);
      }
      result.size = value;
      result.sizeIntentional = true;
      continue;
    }
    const assignment = parseAssignment(token, line, prefix);
    const value = assignment.value;
    if (assignment.key === 'r') {
      const vector = Array.isArray(value) ? value : [value];
      if (![1, 3].includes(vector.length) || vector.some((item) => typeof item !== 'number')) fail('r requires one or three numbers', line, 1, prefix);
      result.rotation = vector.length === 1 ? [vector[0], 0, 0] : vector;
    } else if (assignment.key === 's') {
      if (result.size) fail('Duplicate size modifier', line, 1, prefix);
      if (!Array.isArray(value) || value.length !== 3 || value.some((item) => typeof item !== 'number' || item <= 0)) {
        fail('s requires three positive numbers', line, 1, prefix);
      }
      result.size = value;
    } else if (assignment.key === 'n') result.count = parseInteger(assignment.rawValue, line, prefix, 'count', 1);
    else if (assignment.key === 'dn') {
      result.density = parseInteger(assignment.rawValue, line, prefix, 'density', 0);
      if (result.density > 9) fail('Density must be between 0 and 9', line, 1, prefix);
    } else if (assignment.key === 'v') result.variant = String(value);
    else if (assignment.key === 'mt') result.material = String(value);
    else if (assignment.key === 'anchor') result.anchor = String(value);
    else if (assignment.key === 'label') {
      if (!assignment.rawValue.startsWith('"')) fail('label must be a quoted string', line, 1, prefix);
      result.label = String(value);
    } else if (assignment.key.startsWith('x-')) result.extensions[assignment.key] = value;
    else fail('Unknown placement modifier ' + assignment.key, line, 1, prefix);
  }
  return result;
}

function parseWorld(parts, line) {
  if (parts.length < 4) fail('W requires seed, u, and tod', line, 1, 'W');
  const fields = {};
  for (const token of parts.slice(1)) {
    const assignment = parseAssignment(token, line, 'W');
    if (Object.hasOwn(fields, assignment.key)) fail('Duplicate W field ' + assignment.key, line, 1, 'W');
    fields[assignment.key] = assignment.value;
  }
  const keys = Object.keys(fields);
  if (keys.some((key) => !['seed', 'u', 'tod', 'scope', 'mn', 'cld'].includes(key))) fail('Unknown W field', line, 1, 'W');
  const seed = parseInteger(String(fields.seed), line, 'W', 'seed', 0);
  if (fields.u !== 'm') fail('W u must be m', line, 1, 'W');
  if (!TOD.has(fields.tod)) fail('W tod must be dawn, day, dusk, or night', line, 1, 'W');
  const scope = fields.scope === undefined ? null : String(fields.scope);
  if (scope !== null && !IDENTIFIER.test(scope)) fail('W scope must be a lowercase identifier', line, 1, 'W');
  const mn = fields.mn === undefined ? null : parseInteger(String(fields.mn), line, 'W', 'moon phase', 0);
  if (mn !== null && mn > 7) fail('W mn must be between 0 and 7', line, 1, 'W');
  const cld = fields.cld === undefined ? null : parseInteger(String(fields.cld), line, 'W', 'cloud coverage', 0);
  if (cld !== null && cld > 9) fail('W cld must be between 0 and 9', line, 1, 'W');
  return { type: 'world', prefix: 'W', seed, unit: 'm', tod: fields.tod, scope, mn, cld, line };
}

function parsePlace(parts, line) {
  if (parts.length < 3) fail('P requires an object code and entity ID', line, 1, 'P');
  const sourceCode = parts[1];
  if (!OBJECT_CODE.test(sourceCode)) fail('Invalid object code ' + sourceCode, line, 1, 'P');
  const code = canonicalObjectCode(sourceCode);
  const id = assertEntityId(parts[2], line, 'P');
  return { type: 'place', prefix: 'P', code, id, ...parsePlacementModifiers(parts.slice(3), line, 'P'), line };
}

function parseRule(parts, line) {
  if (parts.length < 2) fail('R requires a rule call', line, 1, 'R');
  const token = parts[1];
  const close = token.lastIndexOf(')');
  if (close < 0) fail('R requires a rule call', line, 1, 'R');
  const call = parseCall(token.slice(0, close + 1), line, 'R');
  if (!ASSEMBLY_CODE.test(call.name) && !LEGACY_RULES.has(call.name)) {
    fail('Invalid assembly code ' + call.name, line, 1, 'R');
  }
  const suffix = token.slice(close + 1);
  let storiesUp = 0;
  let storiesDown = 0;
  if (suffix) {
    // Accept ^N, vN, or combined ^NvM (ND-001).
    const combined = suffix.match(/^(?:\^([1-9][0-9]*))?(?:v([1-9][0-9]*))?$/u);
    if (!combined || (!combined[1] && !combined[2])) fail('Invalid story operator ' + suffix, line, 1, 'R');
    if (combined[1]) storiesUp = parseInteger(combined[1], line, 'R', 'story count', 1);
    if (combined[2]) storiesDown = parseInteger(combined[2], line, 'R', 'basement count', 1);
  }
  const remaining = parts.slice(2);
  let instanceId = null;
  if (remaining.length && remaining[0] !== '*' && !remaining[0].includes('=')) {
    instanceId = assertEntityId(remaining.shift(), line, 'R');
  }
  const modifiers = { autofill: false, anchor: null, density: null, seed: null, extensions: {} };
  for (const tokenValue of remaining) {
    if (tokenValue === '*') {
      modifiers.autofill = true;
      continue;
    }
    const assignment = parseAssignment(tokenValue, line, 'R');
    if (assignment.key === 'anchor') modifiers.anchor = String(assignment.value);
    else if (assignment.key === 'dn') modifiers.density = parseInteger(assignment.rawValue, line, 'R', 'density', 0);
    else if (assignment.key === 'seed') modifiers.seed = parseInteger(assignment.rawValue, line, 'R', 'seed', 0);
    else if (assignment.key.startsWith('x-')) modifiers.extensions[assignment.key] = assignment.value;
    else fail('Unknown rule modifier ' + assignment.key, line, 1, 'R');
  }
  return { type: 'rule', prefix: 'R', code: canonicalRuleCode(call.name), instanceId, args: call.named, positional: call.positional, storiesUp, storiesDown, ...modifiers, line };
}

function parseRelation(parts, line) {
  if (parts.length < 3) fail('L requires a subject and relation', line, 1, 'L');
  const subject = assertReference(parts[1], line, 'L');
  if (parts[2] === '+' || parts[2] === '|') {
    if (parts.length !== 4) fail('Structural L requires exactly two references', line, 1, 'L');
    return {
      type: 'relation',
      prefix: 'L',
      subject,
      relation: parts[2] === '+' ? 'adj' : 'sep',
      target: assertReference(parts[3], line, 'L'),
      line,
    };
  }
  const relations = [];
  for (const token of parts.slice(2)) {
    const assignment = parseAssignment(token, line, 'L');
    const relation = canonicalRelationCode(assignment.key);
    if (!RELATIONS.has(relation) && relation !== 'dep') fail('Unknown relation ' + assignment.key, line, 1, 'L');
    relations.push({ relation, target: assertReference(String(assignment.value), line, 'L') });
  }
  assertSingleTargetedPoseRelation(relations, line, 'L');
  return { type: 'relationGroup', prefix: 'L', subject, relations, line };
}

function parsePose(value, line, prefix) {
  if (typeof value !== 'string') fail('Pose must be a pose code', line, 1, prefix);
  if (value.includes('(')) {
    const call = parseCall(value, line, prefix);
    const code = canonicalPoseCode(call.name);
    if (!POSES.has(code) || !['gst', 'war'].includes(code)) fail('Invalid indexed pose ' + value, line, 1, prefix);
    if (call.positional.length !== 1 || !Number.isSafeInteger(call.positional[0]) || call.positional[0] < 0) fail('Indexed pose requires a nonnegative integer', line, 1, prefix);
    return { code, index: call.positional[0] };
  }
  const code = canonicalPoseCode(value);
  if (!POSES.has(code)) fail('Unknown pose ' + value, line, 1, prefix);
  return { code, index: null };
}

function withoutRedundantTargetPose(pose, relations) {
  if (!pose || !TARGETED_POSES.has(pose.code)) return pose;
  return relations.some((relation) => relation.relation === pose.code) ? null : pose;
}

function assertSingleTargetedPoseRelation(relations, line, prefix) {
  const targeted = relations.filter((item) => TARGETED_POSES.has(item.relation));
  if (targeted.length > 1) {
    fail('Use at most one of sit=, lay=, or kne= for one actor state', line, 1, prefix);
  }
}

function parseCastAssignments(values, line, prefix) {
  const result = { position: null, atRef: null, pose: null, relations: [], variant: null, label: null, extensions: {} };
  for (const token of values) {
    if (token.startsWith('@')) {
      Object.assign(result, parsePosition(token, line, prefix));
      continue;
    }
    const assignment = parseAssignment(token, line, prefix);
    if (assignment.key === 'pose') result.pose = parsePose(assignment.value, line, prefix);
    else if (RELATIONS.has(canonicalRelationCode(assignment.key))) result.relations.push({ relation: canonicalRelationCode(assignment.key), target: assertReference(String(assignment.value), line, prefix) });
    else if (assignment.key === 'v') result.variant = String(assignment.value);
    else if (assignment.key === 'label') {
      if (!assignment.rawValue.startsWith('"')) fail('label must be a quoted string', line, 1, prefix);
      result.label = String(assignment.value);
    } else if (assignment.key.startsWith('x-')) result.extensions[assignment.key] = assignment.value;
    else fail('Unknown cast modifier ' + assignment.key, line, 1, prefix);
  }
  assertSingleTargetedPoseRelation(result.relations, line, prefix);
  result.pose = withoutRedundantTargetPose(result.pose, result.relations);
  return result;
}

function parseCast(parts, line) {
  if (parts.length < 2 || !IDENTIFIER.test(parts[1])) fail('C requires a lowercase cast name', line, 1, 'C');
  return { type: 'cast', prefix: 'C', name: parts[1], ...parseCastAssignments(parts.slice(2), line, 'C'), line };
}

function parseExtras(parts, line) {
  if (parts.length < 2) fail('X requires a count', line, 1, 'X');
  const count = parseInteger(parts[1], line, 'X', 'extras count', 1);
  const assignments = parseCastAssignments(parts.slice(2), line, 'X');
  if (assignments.relations.length > 0 || assignments.label) fail('X does not accept relations or a shared label', line, 1, 'X');
  return { type: 'extras', prefix: 'X', count, ...assignments, line };
}

function parseAct(text, line) {
  const clauses = semicolonParts(text.slice(1).trim(), line, 'A');
  if (clauses.length === 0) fail('A requires a timestamp and clause', line, 1, 'A');
  const first = tokens(clauses[0], line, 'A');
  if (first.length < 3) fail('A requires @t, cast, and assignment', line, 1, 'A');
  const time = parseTime(first[0], line, 'A');
  const parsedClauses = [];
  const parseClause = (values) => {
    if (values.length < 2) fail('Act clause requires cast and assignment', line, 1, 'A');
    const actor = assertReference(values[0], line, 'A');
    const assignments = [];
    for (const token of values.slice(1)) {
      if (token.startsWith('~wp(')) {
        if (!token.endsWith(')')) fail('Invalid waypoint', line, 1, 'A');
        const parsed = parsePosition(token.slice(4, -1), line, 'A');
        if (!parsed.position) fail('Waypoint requires coordinates', line, 1, 'A');
        assignments.push({ type: 'waypoint', value: parsed.position });
        continue;
      }
      const assignment = parseAssignment(token, line, 'A');
      if (assignment.key === 'pose') assignments.push({ type: 'pose', value: parsePose(assignment.value, line, 'A') });
      else if (RELATIONS.has(canonicalRelationCode(assignment.key))) assignments.push({ type: 'relation', relation: canonicalRelationCode(assignment.key), target: assertReference(String(assignment.value), line, 'A') });
      else fail('Unknown act assignment ' + assignment.key, line, 1, 'A');
    }
    assertSingleTargetedPoseRelation(
      assignments.filter((assignment) => assignment.type === 'relation'),
      line,
      'A',
    );
    const targeted = new Set(
      assignments
        .filter((assignment) => assignment.type === 'relation' && TARGETED_POSES.has(assignment.relation))
        .map((assignment) => assignment.relation),
    );
    return {
      actor,
      assignments: assignments.filter(
        (assignment) => assignment.type !== 'pose' || !targeted.has(assignment.value.code),
      ),
    };
  };
  parsedClauses.push(parseClause(first.slice(1)));
  for (const clause of clauses.slice(1)) parsedClauses.push(parseClause(tokens(clause, line, 'A')));
  return { type: 'act', prefix: 'A', time, clauses: parsedClauses, line };
}

function parseCamera(parts, line) {
  if (parts.length < 2) fail('K requires a camera call', line, 1, 'K');
  let time = 0;
  const content = parts.slice(1);
  if (content[0].startsWith('@t=')) time = parseTime(content.shift(), line, 'K');
  if (content.at(-1)?.startsWith('@t=')) time = parseTime(content.pop(), line, 'K');
  if (content.length !== 1) fail('K requires one camera call and optional timestamp', line, 1, 'K');
  const call = parseCall(content[0], line, 'K');
  if (!CAMERAS.has(call.name)) fail('Unknown camera ' + call.name, line, 1, 'K');
  if (call.positional.length !== 1) fail('Camera requires one target', line, 1, 'K');
  const target = String(call.positional[0]);
  if (call.name === 'auto') {
    if (!['int', 'ext', 'orb'].includes(target)) fail('auto camera target must be int, ext, or orb', line, 1, 'K');
  } else {
    assertReference(target, line, 'K');
  }
  if (call.name === 'cut') {
    if (Object.keys(call.named).some((key) => key !== 'story')) fail('cut camera accepts only story=', line, 1, 'K');
    if (!Number.isSafeInteger(call.named.story) || call.named.story < 1) {
      fail('cut camera requires story=N with N greater than or equal to 1', line, 1, 'K');
    }
  }
  // The unchanged compiler validates camera codes against the v0.1 registry.
  // Keep wide as the internal validation code while exposing/canonicalizing the
  // requested v3.8 cut operation for the camera compiler.
  const camera = call.name === 'cut' ? 'wide' : call.name;
  return { type: 'camera', prefix: 'K', time, camera, operation: call.name, target, args: call.named, line };
}

function parseMaterial(parts, line) {
  if (parts.length !== 3) fail('M requires target and material code', line, 1, 'M');
  const material = parts[2];
  if (!MATERIALS.has(material)) fail('Unknown material ' + material, line, 1, 'M');
  return { type: 'material', prefix: 'M', target: assertReference(parts[1], line, 'M'), material, line };
}

function parseDelta(parts, line) {
  if (parts.length < 3) fail('D requires an operation and target', line, 1, 'D');
  const operation = parts[1];
  if (operation === 'mov') {
    if (parts.length !== 4) fail('D mov requires target and position', line, 1, 'D');
    const parsed = parsePosition(parts[3], line, 'D');
    if (!parsed.position) fail('D mov requires coordinates', line, 1, 'D');
    return { type: 'delta', prefix: 'D', operation, target: assertReference(parts[2], line, 'D'), position: parsed.position, line };
  }
  if (operation === 'del') {
    if (parts.length !== 3) fail('D del requires one target', line, 1, 'D');
    return { type: 'delta', prefix: 'D', operation, target: assertReference(parts[2], line, 'D'), line };
  }
  if (operation === 'add') {
    const body = parts.slice(2);
    const explicitPrefix = ['P', 'C', 'X'].includes(body[0]) ? body[0] : null;
    let payload;
    if (explicitPrefix === 'P') payload = parsePlace(body, line);
    else if (explicitPrefix === 'C') payload = parseCast(body, line);
    else if (explicitPrefix === 'X') payload = parseExtras(body, line);
    else payload = parsePlace(['P', ...body], line); // legacy D add ch c1 ...
    return {
      type: 'delta',
      prefix: 'D',
      operation,
      payload,
      // Preserve the existing compiler/API field for P payloads. For C/X the
      // unchanged execution layer will reject until delta execution expands.
      placement: payload,
      line,
    };
  }
  if (operation === 'pro') {
    if (parts.length !== 3 || !parts[2].includes('=')) fail('D pro requires XtN=name', line, 1, 'D');
    const [target, name, ...rest] = parts[2].split('=');
    if (rest.length || !EXTRA_ID.test(target) || !IDENTIFIER.test(name)) fail('Invalid D pro promotion', line, 1, 'D');
    return { type: 'delta', prefix: 'D', operation, target, name, line };
  }
  fail('Unknown delta operation ' + operation, line, 1, 'D');
}

function parseQuery(parts, line) {
  if (parts.length !== 2) fail('Q requires one query call', line, 1, 'Q');
  const call = parseCall(parts[1], line, 'Q');
  if (!['dist', 'vis', 'clr'].includes(call.name) || call.positional.length !== 2 || Object.keys(call.named).length) {
    fail('Q requires dist, vis, or clr with two references', line, 1, 'Q');
  }
  return { type: 'query', prefix: 'Q', query: call.name, left: assertReference(String(call.positional[0]), line, 'Q'), right: assertReference(String(call.positional[1]), line, 'Q'), line };
}

function parseError(parts, line, sourcePrefix) {
  if (parts.length < 3 || !/^[WPRLCXAKMDQE]:[A-Za-z0-9_.-]+$/u.test(parts[1])) fail('Invalid E site', line, 1, sourcePrefix);
  const severity = sourcePrefix === 'E?' ? 'warning' : 'hard';
  return {
    type: 'error',
    prefix: severity === 'warning' ? 'E?' : 'E!',
    severity,
    legacyPrefix: sourcePrefix === 'E',
    site: parts[1],
    errorCode: parts[2],
    fields: parts.slice(3),
    line,
  };
}

function parseLine(text, line) {
  const parts = tokens(text, line, text[0] ?? 'DOC');
  const prefix = parts[0];
  if (!PREFIXES.has(prefix)) fail('Unknown statement prefix ' + String(prefix), line, 1, String(prefix ?? 'DOC'));
  if (prefix === 'W') return parseWorld(parts, line);
  if (prefix === 'P') return parsePlace(parts, line);
  if (prefix === 'R') return parseRule(parts, line);
  if (prefix === 'L') return parseRelation(parts, line);
  if (prefix === 'C') return parseCast(parts, line);
  if (prefix === 'X') return parseExtras(parts, line);
  if (prefix === 'A') return parseAct(text, line);
  if (prefix === 'K') return parseCamera(parts, line);
  if (prefix === 'M') return parseMaterial(parts, line);
  if (prefix === 'D') return parseDelta(parts, line);
  if (prefix === 'Q') return parseQuery(parts, line);
  return parseError(parts, line, prefix);
}

function formatNumber(value) {
  if (Object.is(value, -0)) return '0';
  return Number(value).toString();
}

function formatValue(value) {
  if (Array.isArray(value)) return value.map(formatValue).join(',');
  if (typeof value === 'number') return formatNumber(value);
  if (typeof value === 'string') return /^[A-Za-z0-9_.~*-]+$/u.test(value) ? value : JSON.stringify(value);
  if (value === null) return 'null';
  return String(value);
}

function formatPosition(position, atRef) {
  if (position) return '@' + position.map(formatNumber).join(',');
  return atRef ? '@' + atRef : null;
}

function formatPose(pose) {
  return pose.index === null ? pose.code : pose.code + '(' + pose.index + ')';
}

function canonicalPlacement(statement, includePrefix = true) {
  const values = [includePrefix ? 'P' : null, statement.code, statement.id, formatPosition(statement.position, statement.atRef)].filter(Boolean);
  if (statement.rotation.some((value) => value !== 0)) {
    const rotation = statement.rotation[1] === 0 && statement.rotation[2] === 0 ? [statement.rotation[0]] : statement.rotation;
    values.push('r=' + rotation.map(formatNumber).join(','));
  }
  if (statement.size) values.push((statement.sizeIntentional ? 's!=' : 's=') + statement.size.map(formatNumber).join(','));
  if (statement.count !== 1) values.push('n=' + statement.count);
  if (statement.density !== null) values.push('dn=' + statement.density);
  if (statement.variant) values.push('v=' + statement.variant);
  if (statement.material) values.push('mt=' + statement.material);
  if (statement.label) values.push('label=' + JSON.stringify(statement.label));
  if (statement.anchor) values.push('anchor=' + statement.anchor);
  if (statement.autofill) values.push('*');
  if (statement.spline) values.push('~(' + statement.spline.map((point) => '@' + point.map(formatNumber).join(',')).join(' ') + ')');
  for (const key of Object.keys(statement.extensions).sort()) values.push(key + '=' + formatValue(statement.extensions[key]));
  return values.join(' ');
}

function canonicalStatement(statement) {
  if (statement.type === 'world') {
    let world = 'W seed=' + statement.seed + ' u=m tod=' + statement.tod;
    if (statement.scope) world += ' scope=' + statement.scope;
    if (statement.mn !== null && statement.mn !== undefined) world += ' mn=' + statement.mn;
    if (statement.cld !== null && statement.cld !== undefined) world += ' cld=' + statement.cld;
    return world;
  }
  if (statement.type === 'place') return canonicalPlacement(statement);
  if (statement.type === 'rule') {
    const args = [
      ...statement.positional.map(formatValue),
      ...Object.keys(statement.args).sort().map((key) => key + '=' + formatValue(statement.args[key])),
    ];
    let call = 'R ' + statement.code + '(' + args.join(',') + ')';
    if (statement.storiesUp) call += '^' + statement.storiesUp;
    if (statement.storiesDown) call += 'v' + statement.storiesDown;
    if (statement.instanceId) call += ' ' + statement.instanceId;
    if (statement.anchor) call += ' anchor=' + statement.anchor;
    if (statement.density !== null) call += ' dn=' + statement.density;
    if (statement.seed !== null) call += ' seed=' + statement.seed;
    if (statement.autofill) call += ' *';
    for (const key of Object.keys(statement.extensions).sort()) call += ' ' + key + '=' + formatValue(statement.extensions[key]);
    return call;
  }
  if (statement.type === 'relation') return 'L ' + statement.subject + ' ' + (statement.relation === 'adj' ? '+' : '|') + ' ' + statement.target;
  if (statement.type === 'relationGroup') return 'L ' + statement.subject + ' ' + statement.relations.map((item) => item.relation + '=' + item.target).sort().join(' ');
  if (statement.type === 'cast') {
    const values = ['C', statement.name, formatPosition(statement.position, statement.atRef)].filter(Boolean);
    if (statement.pose) values.push('pose=' + formatPose(statement.pose));
    for (const relation of [...statement.relations].sort((a, b) => a.relation.localeCompare(b.relation))) values.push(relation.relation + '=' + relation.target);
    if (statement.variant) values.push('v=' + statement.variant);
    if (statement.label) values.push('label=' + JSON.stringify(statement.label));
    for (const key of Object.keys(statement.extensions).sort()) values.push(key + '=' + formatValue(statement.extensions[key]));
    return values.join(' ');
  }
  if (statement.type === 'extras') {
    const values = ['X', statement.count, formatPosition(statement.position, statement.atRef)].filter(Boolean);
    if (statement.pose) values.push('pose=' + formatPose(statement.pose));
    for (const key of Object.keys(statement.extensions).sort()) values.push(key + '=' + formatValue(statement.extensions[key]));
    return values.join(' ');
  }
  if (statement.type === 'act') {
    const clauses = statement.clauses.map((clause) => {
      const values = [clause.actor];
      const assignments = clause.assignments.map((assignment) => {
        if (assignment.type === 'pose') return 'pose=' + formatPose(assignment.value);
        if (assignment.type === 'relation') return assignment.relation + '=' + assignment.target;
        return '~wp(@' + assignment.value.map(formatNumber).join(',') + ')';
      }).sort();
      return values.concat(assignments).join(' ');
    });
    return 'A @t=' + formatNumber(statement.time) + ' ' + clauses.join(' ; ');
  }
  if (statement.type === 'camera') {
    const args = [statement.target, ...Object.keys(statement.args).sort().map((key) => key + '=' + formatValue(statement.args[key]))];
    return 'K @t=' + formatNumber(statement.time) + ' ' + (statement.operation ?? statement.camera) + '(' + args.join(',') + ')';
  }
  if (statement.type === 'material') return 'M ' + statement.target + ' ' + statement.material;
  if (statement.type === 'delta') {
    if (statement.operation === 'mov') return 'D mov ' + statement.target + ' ' + formatPosition(statement.position, null);
    if (statement.operation === 'del') return 'D del ' + statement.target;
    if (statement.operation === 'pro') return 'D pro ' + statement.target + '=' + statement.name;
    return 'D add ' + canonicalStatement(statement.payload ?? statement.placement);
  }
  if (statement.type === 'query') return 'Q ' + statement.query + '(' + statement.left + ',' + statement.right + ')';
  return (statement.severity === 'warning' ? 'E?' : 'E!') + ' ' + statement.site + ' ' + statement.errorCode + (statement.fields.length ? ' ' + statement.fields.join(' ') : '');
}

export function serializeSpatialLang(ast) {
  const order = { world: 0, rule: 1, place: 2, cast: 3, extras: 4, relation: 5, relationGroup: 5, material: 6, act: 7, camera: 8, delta: 9, query: 10, error: 11 };
  const indexed = ast.statements.map((statement, index) => ({ statement, index, text: canonicalStatement(statement) }));
  indexed.sort((left, right) => {
    const typeOrder = order[left.statement.type] - order[right.statement.type];
    if (typeOrder) return typeOrder;
    if (left.statement.type === 'extras' || left.statement.type === 'delta') return left.index - right.index;
    if (left.statement.type === 'act' || left.statement.type === 'camera') {
      const timeOrder = left.statement.time - right.statement.time;
      if (timeOrder) return timeOrder;
      // Equal-time K lines are a storyboard sequence: the first authored view
      // is the viewer's initial shot. Preserve that order through canonical
      // round trips instead of lexically reshuffling the visual presentation.
      if (left.statement.type === 'camera') return left.index - right.index;
    }
    return left.text.localeCompare(right.text);
  });
  return indexed.map((item) => item.text).join('\n');
}

export const serializeMtl = serializeSpatialLang;

export function parseSpatialLang(source) {
  if (typeof source !== 'string') throw new TypeError('SpatialLang source must be a string');
  const normalized = source.normalize('NFC').replace(/^\uFEFF/u, '');
  if (BIDI_CONTROL.test(normalized)) fail('Bidirectional control characters are not allowed', 1);
  if (INVALID_CONTROL.test(normalized)) fail('Control character is not allowed', 1);
  const executable = [];
  normalized.split(/\r?\n/u).forEach((raw, index) => {
    const withoutComment = stripComment(raw, index + 1).trim();
    if (withoutComment) executable.push({ text: withoutComment, line: index + 1 });
  });
  if (executable.length === 0) fail('Document is empty', 1);
  if (!executable[0].text.startsWith('W ')) fail('First executable line must be W', executable[0].line, 1, executable[0].text[0]);
  const statements = executable.map((item) => parseLine(item.text, item.line));
  if (statements.filter((statement) => statement.type === 'world').length !== 1) fail('Document requires exactly one W line', 1);
  return {
    type: 'document',
    dialect: 'spatiallang-line-0.1.1',
    header: {
      s: statements[0].seed,
      u: statements[0].unit,
      tod: statements[0].tod,
      scope: statements[0].scope,
      mn: statements[0].mn,
      cld: statements[0].cld,
      p: 'spatiallang.web.lowram@3.8.0',
    },
    statements,
    source: normalized,
  };
}

export const parseMtl = parseSpatialLang;
