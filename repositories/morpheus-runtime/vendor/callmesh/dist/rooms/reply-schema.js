"use strict";
/**
 * The structured envelope a room member may end its reply with, and the checks applied to it.
 *
 * A reply that is, or ends with, a fenced ```json block holding an object with at least one declared field is read
 * as an envelope:
 *
 *   { text?: string, to?: string[], pass?: boolean, data?: object }
 *
 * Each field is checked on its own. A field that fails is dropped (never acted on) and reported as an issue; the
 * room records one `error` message per issue. A reply with no envelope is left exactly as it was written.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.checkReplySchema = checkReplySchema;
exports.validateAgainst = validateAgainst;
exports.extractEnvelope = extractEnvelope;
exports.readReply = readReply;
const TYPES = ['string', 'number', 'boolean', 'array', 'object'];
const SCHEMA_KEYS = new Set(['type', 'required', 'properties', 'enum', 'items', 'description']);
const ENVELOPE_KEYS = ['text', 'to', 'pass', 'data'];
const MAX_DEPTH = 16;
function isObject(value) {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}
function typeOf(value) {
    if (value === null)
        return 'null';
    if (Array.isArray(value))
        return 'array';
    return typeof value;
}
/** Checks a declared schema when a room is created. Throws on anything outside the supported subset, so no keyword
 *  is ever silently ignored. Returns a plain copy. */
function checkReplySchema(schema, at = 'replySchema', depth = 0) {
    if (!isObject(schema))
        throw new Error(`${at} must be an object`);
    if (depth > MAX_DEPTH)
        throw new Error(`${at} is nested too deeply`);
    const out = {};
    for (const key of Object.keys(schema)) {
        if (!SCHEMA_KEYS.has(key))
            throw new Error(`${at}.${key} is not supported (supported: type, required, properties, enum, items)`);
    }
    if (schema.type !== undefined) {
        if (typeof schema.type !== 'string' || !TYPES.includes(schema.type))
            throw new Error(`${at}.type must be one of ${TYPES.join(', ')}`);
        out.type = schema.type;
    }
    if (schema.required !== undefined) {
        if (!Array.isArray(schema.required) || schema.required.some((k) => typeof k !== 'string'))
            throw new Error(`${at}.required must be a list of field names`);
        out.required = [...schema.required];
    }
    if (schema.properties !== undefined) {
        if (!isObject(schema.properties))
            throw new Error(`${at}.properties must be an object`);
        out.properties = {};
        for (const [name, sub] of Object.entries(schema.properties))
            out.properties[name] = checkReplySchema(sub, `${at}.properties.${name}`, depth + 1);
    }
    if (schema.enum !== undefined) {
        if (!Array.isArray(schema.enum) || !schema.enum.length || schema.enum.some((v) => v !== null && !['string', 'number', 'boolean'].includes(typeof v))) {
            throw new Error(`${at}.enum must be a non-empty list of strings, numbers, booleans or null`);
        }
        out.enum = [...schema.enum];
    }
    if (schema.items !== undefined)
        out.items = checkReplySchema(schema.items, `${at}.items`, depth + 1);
    if (typeof schema.description === 'string')
        out.description = schema.description;
    return out;
}
/** Checks a value against a schema. Returns the first reason it fails, or undefined when it satisfies the schema. */
function validateAgainst(value, schema, at = 'data', depth = 0) {
    if (!schema || depth > MAX_DEPTH)
        return undefined;
    if (schema.type) {
        const actual = typeOf(value);
        const ok = schema.type === 'number' ? actual === 'number' && Number.isFinite(value) : actual === schema.type;
        if (!ok)
            return `${at} must be ${schema.type === 'array' || schema.type === 'object' ? 'an' : 'a'} ${schema.type}, got ${actual}`;
    }
    if (schema.enum && !schema.enum.some((v) => v === value)) {
        return `${at} must be one of ${schema.enum.map((v) => JSON.stringify(v)).join(', ')}`;
    }
    if (isObject(value)) {
        for (const key of schema.required || []) {
            if (!Object.prototype.hasOwnProperty.call(value, key) || value[key] === undefined)
                return `${at}.${key} is required`;
        }
        for (const [key, sub] of Object.entries(schema.properties || {})) {
            if (!Object.prototype.hasOwnProperty.call(value, key) || value[key] === undefined)
                continue;
            const reason = validateAgainst(value[key], sub, `${at}.${key}`, depth + 1);
            if (reason)
                return reason;
        }
    }
    if (Array.isArray(value) && schema.items) {
        for (let i = 0; i < value.length; i++) {
            const reason = validateAgainst(value[i], schema.items, `${at}[${i}]`, depth + 1);
            if (reason)
                return reason;
        }
    }
    return undefined;
}
/**
 * Finds the envelope: the reply is, or ends with, a fenced ```json block holding an object that has at least one
 * declared field. Anything else (no block, a block that is not valid JSON, an array, an object with none of the
 * declared fields such as a pasted config sample) is not an envelope.
 */
function extractEnvelope(text) {
    const trimmed = String(text || '').trimEnd();
    if (!trimmed.endsWith('```'))
        return undefined;
    const body = trimmed.slice(0, trimmed.length - 3);
    const open = body.toLowerCase().lastIndexOf('```json');
    if (open < 0)
        return undefined;
    if (open > 0 && body[open - 1] !== '\n')
        return undefined;
    const afterTag = body.slice(open + 7);
    const lineEnd = afterTag.indexOf('\n');
    if (lineEnd < 0 || afterTag.slice(0, lineEnd).trim() !== '')
        return undefined;
    const inner = afterTag.slice(lineEnd + 1);
    if (inner.includes('```'))
        return undefined;
    let parsed;
    try {
        parsed = JSON.parse(inner);
    }
    catch {
        return undefined;
    }
    if (!isObject(parsed))
        return undefined;
    if (!ENVELOPE_KEYS.some((k) => Object.prototype.hasOwnProperty.call(parsed, k)))
        return undefined;
    return { envelope: parsed, rest: body.slice(0, open).trim() };
}
/**
 * Reads one reply. `members` are the room's member names (lower-case); `agents` the ones `all` stands for;
 * `sender` is never a recipient of its own reply.
 */
function readReply(raw, ctx) {
    const found = extractEnvelope(raw);
    if (!found)
        return { envelope: false, text: raw, pass: false, issues: [] };
    const env = found.envelope;
    const issues = [];
    const out = { envelope: true, text: found.rest, pass: false, issues };
    for (const key of Object.keys(env)) {
        if (!ENVELOPE_KEYS.includes(key))
            issues.push({ field: key, reason: `"${key}" is not a declared reply field (declared: ${ENVELOPE_KEYS.join(', ')})` });
    }
    if (env.text !== undefined) {
        if (typeof env.text === 'string')
            out.text = env.text.trim();
        else
            issues.push({ field: 'text', reason: `text must be a string, got ${typeOf(env.text)}` });
    }
    if (env.to !== undefined) {
        const sender = ctx.sender.toLowerCase();
        let reason;
        const to = [];
        if (!Array.isArray(env.to)) {
            reason = `to must be a list of member names, got ${typeOf(env.to)}`;
        }
        else {
            for (const entry of env.to) {
                if (typeof entry !== 'string') {
                    reason = `to must hold member names, got ${typeOf(entry)}`;
                    break;
                }
                const name = entry.trim().replace(/^@/, '').toLowerCase();
                const hits = name === 'all' ? ctx.agents : ctx.members.includes(name) ? [name] : undefined;
                if (!hits) {
                    reason = `unknown member "${entry}"`;
                    break;
                }
                for (const n of hits)
                    if (n !== sender && !to.includes(n))
                        to.push(n);
            }
        }
        if (reason)
            issues.push({ field: 'to', reason });
        else
            out.to = to;
    }
    if (env.pass !== undefined) {
        if (typeof env.pass === 'boolean')
            out.pass = env.pass;
        else
            issues.push({ field: 'pass', reason: `pass must be true or false, got ${typeOf(env.pass)}` });
    }
    if (env.data !== undefined) {
        const reason = !isObject(env.data) ? `data must be an object, got ${typeOf(env.data)}` : validateAgainst(env.data, ctx.replySchema, 'data');
        if (reason)
            issues.push({ field: 'data', reason });
        else
            out.data = env.data;
    }
    // An envelope that leaves nothing to post (and is not a pass) is posted as written, so nothing the member said is lost.
    if (!out.text && !out.pass)
        out.text = String(raw).trim();
    return out;
}
//# sourceMappingURL=reply-schema.js.map