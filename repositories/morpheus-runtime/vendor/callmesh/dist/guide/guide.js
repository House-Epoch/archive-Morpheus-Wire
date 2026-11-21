"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.GUIDE_HELP = exports.GUIDE_TOOL = exports.GUIDE_TOOL_NAME = exports.SECTION_NAMES = void 0;
exports.buildGuide = buildGuide;
exports.isSectionName = isSectionName;
exports.findTerm = findTerm;
exports.answerGuide = answerGuide;
exports.guideProblems = guideProblems;
exports.renderGuideText = renderGuideText;
const crypto_1 = require("crypto");
const registry_1 = require("../ops/registry");
const tokens_1 = require("../auth/tokens");
const room_surface_1 = require("../rooms/room-surface");
const mcp_profile_1 = require("../operators/mcp-profile");
const agent_state_1 = require("../rooms/agent-state");
const job_manager_1 = require("../jobs/job-manager");
const selection_1 = require("../selection/selection");
const profiles_1 = require("../selection/profiles");
const confinement_1 = require("../process/confinement");
const access_schema_1 = require("../process/access-schema");
const limits_1 = require("../server/limits");
const room_supervisor_1 = require("../rooms/room-supervisor");
const room_manager_1 = require("../rooms/room-manager");
const lock_ticket_1 = require("../rooms/lock-ticket");
const long_prompt_1 = require("../process/long-prompt");
const stop_contract_1 = require("../process/stop-contract");
const legacy_name_1 = require("../migration/legacy-name");
const claude_1 = require("../providers/claude");
const codex_1 = require("../providers/codex");
const agy_1 = require("../providers/agy");
const grok_1 = require("../providers/grok");
const kimi_1 = require("../providers/kimi");
const muse_1 = require("../providers/muse");
const isolation_1 = require("../process/isolation");
const data = __importStar(require("./guide-data"));
/**
 * The engine-wide operating guide: one structured object, built when asked from the engine's own lists and tables plus the
 * hand-written meanings in guide-data.ts. It is the same on every door (the command, the MCP tool, HTTP, the library).
 */
exports.SECTION_NAMES = ['vocabulary', 'operations', 'envelope', 'states', 'errors', 'limits', 'selection', 'access', 'startup', 'protocol', 'unknowns'];
exports.GUIDE_TOOL_NAME = 'callmesh_guide';
/** The guide tool as the tool list serves it. Its output schema is the shape of every answer. */
exports.GUIDE_TOOL = {
    name: exports.GUIDE_TOOL_NAME,
    description: 'The engine\'s operating guide: vocabulary, every operation and tool with inputs, results and errors, the retry key and access token, states, error codes with safe retries, limits, selection, access, startup and protocol. ' +
        'With no input it returns the index (every section and its size in bytes) and the whole guide; with section it returns that section alone; with term it returns one vocabulary entry. contractRevision changes whenever the content does.',
    inputSchema: {
        type: 'object',
        properties: {
            section: { type: 'string', enum: [...exports.SECTION_NAMES], description: 'Return only this section.' },
            term: { type: 'string', description: 'Return only this vocabulary term (its name or an alias, any letter case).' },
        },
    },
    outputSchema: {
        type: 'object',
        required: ['guideVersion', 'contractRevision'],
        properties: {
            guideVersion: { type: 'integer' },
            contractRevision: { type: 'string' },
            section: { type: 'string' },
            bytes: { type: 'integer' },
            content: { type: 'object' },
            term: { type: 'object' },
            engine: { type: 'object' },
            howToUse: { type: 'array', items: { type: 'string' } },
            index: { type: 'array', items: { type: 'object' } },
            vocabulary: { type: 'object' },
            operations: { type: 'object' },
            envelope: { type: 'object' },
            states: { type: 'object' },
            errors: { type: 'object' },
            limits: { type: 'object' },
            selection: { type: 'object' },
            access: { type: 'object' },
            startup: { type: 'object' },
            protocol: { type: 'object' },
            unknowns: { type: 'object' },
        },
    },
};
function typeText(s) {
    if (!s)
        return 'any';
    if (Array.isArray(s.anyOf))
        return s.anyOf.map((n) => typeText(n)).join(' | ');
    const t = Array.isArray(s.type) ? s.type.join('|') : s.type ?? 'any';
    if (t === 'array' && s.items)
        return `array<${typeText(s.items)}>`;
    if (t === 'object' && s.additionalProperties && typeof s.additionalProperties === 'object' && !s.properties)
        return `object<string, ${typeText(s.additionalProperties)}>`;
    return t;
}
/** The description of each property in a JSON-schema-like node, by dotted path (members[].name for a list's items). */
function descriptions(node, prefix = '', out = {}, depth = 0) {
    if (!node || depth > 4)
        return out;
    for (const [key, child] of Object.entries((node.properties ?? {}))) {
        const path = prefix ? `${prefix}.${key}` : key;
        if (typeof child.description === 'string')
            out[path] = child.description;
        descriptions(child, path, out, depth + 1);
        if (child.items)
            descriptions(child.items, path + '[]', out, depth + 1);
    }
    return out;
}
/** The fields of an object schema, nested objects and lists of objects one level down as dotted names. */
function fieldsOf(schema, desc, prefix = '', depth = 0) {
    if (!schema || !schema.properties)
        return [];
    const required = new Set(schema.required ?? []);
    const out = [];
    for (const [key, child] of Object.entries(schema.properties)) {
        const path = prefix ? `${prefix}.${key}` : key;
        const f = { name: path, type: typeText(child), required: required.has(key) };
        const d = desc[path];
        if (d)
            f.description = d;
        if (Array.isArray(child.enum) && child.enum.length)
            f.allowed = child.enum;
        if (child.minimum !== undefined)
            f.minimum = child.minimum;
        if (child.maximum !== undefined)
            f.maximum = child.maximum;
        if (child.default !== undefined)
            f.default = child.default;
        out.push(f);
        if (depth < 1) {
            if (child.properties)
                out.push(...fieldsOf(child, desc, path, depth + 1));
            else if (child.items && child.items.properties)
                out.push(...fieldsOf({ ...child.items, required: [] }, desc, path + '[]', depth + 1));
        }
    }
    return out;
}
// ---------------------------------------------------------------------------------------------------------------
// the operations section
function mcpToolOf(opName) {
    const hit = Object.entries(room_surface_1.MCP_OPS).find(([, op]) => op === opName);
    return hit ? hit[0] : null;
}
function keyIsInput(spec) {
    return Object.prototype.hasOwnProperty.call(spec.input.properties ?? {}, 'operationKey');
}
const BASE_ERRORS = ['invalid_input', 'unauthorized', 'forbidden'];
function operationEntry(name, spec, toolsByName) {
    const note = data.OPERATION_NOTES[name];
    const toolName = mcpToolOf(name);
    const tool = toolName ? toolsByName.get(toolName) : undefined;
    const desc = descriptions(tool?.inputSchema);
    const cli = Object.entries(room_surface_1.CLI_OPS).filter(([, c]) => c.op === name).map(([sub, c]) => ({ command: `callmesh room ${sub}`, usage: c.usage, flags: Object.fromEntries(Object.entries(c.flags).map(([flag, [field]]) => ['--' + flag, field])) }));
    const errors = [...new Set([...BASE_ERRORS, ...(spec.mutates ? ['idempotency_conflict', 'outcome_unknown'] : []), ...(note?.errors ?? [])])];
    const lookup = keyIsInput(spec);
    return {
        name,
        summary: note?.summary ?? null,
        changes: spec.mutates,
        effectClass: spec.effectClass,
        permission: spec.permission,
        // with tokens on, the action a token must allow for this operation (none: any valid token may call it)
        tokenAction: (0, tokens_1.actionFor)(name) ?? null,
        names: {
            mcp: toolName,
            cli: cli.length ? cli : null,
            http: room_surface_1.ROOM_HTTP_ROUTES[name] ?? [],
            webhook: room_surface_1.ROOM_WEBHOOK_ROUTES[name] ?? [],
            library: `OPERATIONS['${name}']`,
        },
        input: { fields: fieldsOf(spec.input, desc) },
        returns: { type: typeText(spec.output), fields: fieldsOf(spec.output, {}) },
        errors,
        retryKey: spec.mutates
            ? { applies: true, mcp: room_surface_1.MCP_RETRY_KEY_FIELD, http: data.FRAME.roomRetryKey.http, command: data.FRAME.roomRetryKey.command }
            : { applies: false, ...(lookup ? { lookup: data.FRAME.lookupInput } : {}) },
        ...(note?.notes?.length ? { notes: note.notes } : {}),
    };
}
function coreToolEntry(tool) {
    const note = data.CORE_TOOL_NOTES[tool.name];
    const schema = tool.inputSchema;
    const desc = descriptions(schema);
    // the provider choices belong to the running engine (extensions add some): the guide points at callmesh_discover instead
    const fields = fieldsOf(schema, desc).map((f) => {
        if (f.name !== 'provider' && f.name !== 'toProvider')
            return f;
        const { allowed: _allowed, ...rest } = f;
        return { ...rest, description: f.description ?? data.FRAME.providerField };
    });
    const aliases = tool.name.startsWith('callmesh_conversation_') ? [tool.name.replace('callmesh_conversation_', 'callmesh_session_')] : [];
    return {
        name: tool.name,
        ...(aliases.length ? { aliases } : {}),
        description: tool.description,
        effect: note?.effect ?? null,
        changes: note ? note.effect !== 'reads' : null,
        permission: data.FRAME.corePermission,
        names: { mcp: tool.name, cli: (note?.cli ?? []).map((c) => `callmesh ${c}`), http: note?.http ?? [], library: 'CallmeshMcpServer.executeToolCall' },
        input: { fields },
        errors: [...new Set(note?.errors ?? [])],
        retryKey: note && note.retryKeyFields.length ? { applies: true, fields: note.retryKeyFields } : { applies: false },
        ...(note?.notes?.length ? { notes: note.notes } : {}),
    };
}
function operationsSection() {
    const roomTools = (0, room_surface_1.roomMcpTools)();
    const toolsByName = new Map(roomTools.map((t) => [t.name, t]));
    const core = (0, mcp_profile_1.coreToolDefinitions)([]);
    return {
        doors: {
            ...data.FRAME.doors,
            guide: { command: 'callmesh guide', mcpTool: exports.GUIDE_TOOL_NAME, http: 'GET /guide', library: 'buildGuide' },
        },
        roomOperations: Object.entries(registry_1.OPERATIONS).map(([name, spec]) => operationEntry(name, spec, toolsByName)),
        coreTools: [...core.map((t) => coreToolEntry(t)), { name: exports.GUIDE_TOOL_NAME, description: exports.GUIDE_TOOL.description, effect: 'reads', changes: false, names: { mcp: exports.GUIDE_TOOL_NAME, cli: ['callmesh guide'], http: ['GET /guide', 'GET /guide/{section}', 'GET /guide/term/{name}'], library: 'buildGuide, answerGuide' }, input: { fields: fieldsOf(exports.GUIDE_TOOL.inputSchema, {}) }, errors: ['invalid_input'], retryKey: { applies: false } }],
        otherToolFamilies: data.OTHER_TOOL_FAMILIES,
        flows: data.FLOWS,
    };
}
// ---------------------------------------------------------------------------------------------------------------
// envelope, states, errors, limits, selection, access, startup, protocol
function envelopeSection() {
    const mutating = Object.entries(registry_1.OPERATIONS).filter(([, s]) => s.mutates).map(([n]) => n);
    const singleCall = data.CORE_TOOL_NOTES.callmesh_single_call;
    const lookupSpec = registry_1.OPERATIONS['operation.get'];
    const outcomes = (lookupSpec?.output.properties?.outcome?.enum ?? []);
    const permissionsByLevel = {};
    for (const [name, spec] of Object.entries(registry_1.OPERATIONS))
        (permissionsByLevel[spec.permission] ??= []).push(name);
    return {
        retryKey: {
            ...data.ENVELOPE_RULES.retryKey,
            appliesTo: mutating,
            fields: {
                mcp: { rooms: room_surface_1.MCP_RETRY_KEY_FIELD, singleCall: singleCall.retryKeyFields, note: data.FRAME.retryKeyFields.mcpNote },
                http: data.FRAME.retryKeyFields.http,
                command: data.FRAME.retryKeyFields.command,
                library: data.FRAME.retryKeyFields.library,
            },
            lookup: {
                operation: 'operation.get',
                mcp: mcpToolOf('operation.get'),
                command: room_surface_1.CLI_OPS.operation?.usage ?? null,
                http: room_surface_1.ROOM_HTTP_ROUTES['operation.get'] ?? [],
                outcomes,
            },
        },
        accessToken: {
            ...data.ENVELOPE_RULES.accessToken,
            fields: { mcp: room_surface_1.MCP_TOKEN_FIELD, ...data.FRAME.tokenFields },
            webhookWindowSeconds: tokens_1.WEBHOOK_WINDOW_MS / 1000,
            tokenClaims: data.FRAME.tokenClaims,
        },
        permissions: {
            meanings: data.PERMISSION_MEANINGS,
            operationsByPermission: permissionsByLevel,
            note: data.FRAME.permissionsNote,
        },
    };
}
const SAMPLE = { requestRef: '<requestRef>', recipient: '<member>', sender: '<sender>', since: '<time>', principals: [] };
function statesSection() {
    const cycleCauses = ['answered', 'withdrawn', ...agent_state_1.RECOVERY_CAUSES];
    const stateOp = registry_1.OPERATIONS['agent.state.get'];
    const steer = (registry_1.OPERATIONS['room.steer']?.output.properties?.outcome?.enum ?? []);
    return {
        agentState: {
            states: agent_state_1.AGENT_STATE_NAMES.map((s) => ({ state: s, meaning: data.AGENT_STATE_MEANINGS[s] ?? null })),
            health: agent_state_1.AGENT_HEALTHS.map((h) => ({ health: h, meaning: data.HEALTH_MEANINGS[h] ?? null })),
            parts: data.FRAME.agentStateParts,
            read: { operation: 'agent.state.get', mcp: mcpToolOf('agent.state.get'), command: room_surface_1.CLI_OPS.state?.usage ?? null, http: room_surface_1.ROOM_HTTP_ROUTES['agent.state.get'] ?? [], returns: fieldsOf(stateOp?.output, {}) },
            rules: data.STATE_RULES,
        },
        jobStates: job_manager_1.JOB_STATES.map((s) => ({ state: s, terminal: (0, job_manager_1.isTerminalState)(s), meaning: data.JOB_STATE_MEANINGS[s] ?? null })),
        requestCloseCauses: cycleCauses.map((c) => ({ cause: c, meaning: data.CLOSE_CAUSE_MEANINGS[c] ?? null, leavesRecoveryMessage: agent_state_1.RECOVERY_CAUSES.includes(c) })),
        recovery: {
            what: data.FRAME.recoveryWhat,
            messages: agent_state_1.RECOVERY_CAUSES.map((cause) => {
                const m = (0, agent_state_1.recoveryMessage)({ ...SAMPLE, cause });
                return { cause, template: m.text, nextOperations: m.nextOperations };
            }),
            interruptedWithUnknownEffects: (() => {
                const m = (0, agent_state_1.recoveryMessage)({ ...SAMPLE, cause: 'recipient_turn_interrupted', effectsUnknown: true });
                return { template: m.text, nextOperations: m.nextOperations };
            })(),
            note: data.FRAME.recoveryNote,
        },
        outcomes: {
            steer,
            operationKey: (registry_1.OPERATIONS['operation.get']?.output.properties?.outcome?.enum ?? []),
        },
        conversation: data.FRAME.conversationState,
    };
}
function errorsSection() {
    const raisedBy = new Map();
    const add = (code, who) => raisedBy.set(code, [...(raisedBy.get(code) ?? []), who]);
    for (const [op, note] of Object.entries(data.OPERATION_NOTES))
        for (const c of note.errors ?? [])
            add(c, op);
    for (const [tool, note] of Object.entries(data.CORE_TOOL_NOTES))
        for (const c of note.errors)
            add(c, tool);
    const codes = [...new Set([...registry_1.OPERATION_ERROR_CODES, ...tokens_1.AUTH_ERROR_CODES, ...Object.keys(data.ERROR_NOTES)])].filter((c) => !data.INTERNAL_ONLY_CODES.includes(c));
    return {
        shapes: data.ERROR_SHAPES,
        retryMeaning: data.FRAME.retryMeaning,
        codes: codes.map((code) => {
            const n = data.ERROR_NOTES[code];
            return { code, meaning: n?.meaning ?? null, retry: n?.retry ?? null, next: n?.next ?? null, ...(n?.http ? { http: n.http } : {}), where: n?.where ?? null, raisedBy: raisedBy.get(code) ?? [] };
        }),
        uncoded: data.UNCODED_REFUSALS,
    };
}
function limitsSection() {
    // the values are the code's own constants; the meanings and what changes each are in guide-data
    const values = [
        ['requestBodyBytes', limits_1.DEFAULT_MAX_BODY_BYTES, 'bytes'],
        ['noteBytes', agent_state_1.AGENT_STATE_DEFAULTS.noteMaxBytes, 'bytes'],
        ['noteAgeSeconds', agent_state_1.AGENT_STATE_DEFAULTS.noteMaxAgeMs / 1000, 'seconds'],
        ['silentSeconds', agent_state_1.AGENT_STATE_DEFAULTS.silentMs / 1000, 'seconds'],
        ['relaunchLimit', agent_state_1.DEFAULT_RELAUNCH_LIMIT, 'times'],
        ['cycleCheckEdges', agent_state_1.CYCLE_LIMIT_DEFAULTS.maxEdges, 'edges'],
        ['cycleCheckSearchSteps', agent_state_1.CYCLE_LIMIT_DEFAULTS.maxSearchSteps, 'steps'],
        ['cycleWarnings', agent_state_1.CYCLE_LIMIT_DEFAULTS.maxWarnings, 'events'],
        ['reasonListEntries', agent_state_1.MAX_LISTED, 'entries'],
        ['lockLeaseSeconds', lock_ticket_1.LOCK_LEASE_MS / 1000, 'seconds'],
        ['lockRenewSeconds', lock_ticket_1.LEASE_RENEW_MS / 1000, 'seconds'],
        ['claimWaitMs', room_surface_1.DEFAULT_CLAIM_WAIT_MS, 'milliseconds'],
        ['memberTurns', room_supervisor_1.DEFAULT_CAPS.turns, 'turns', { ceiling: room_supervisor_1.DEFAULT_MAX_CAPS.turns }],
        ['memberTries', room_supervisor_1.DEFAULT_CAPS.tries, 'tries', { ceiling: room_supervisor_1.DEFAULT_MAX_CAPS.tries }],
        ['memberMinutesPerTurn', room_supervisor_1.DEFAULT_CAPS.minutes, 'minutes', { ceiling: room_supervisor_1.DEFAULT_MAX_CAPS.minutes }],
        ['roomHops', room_manager_1.DEFAULT_MAX_HOPS, 'turns', { ceiling: room_manager_1.MAX_HOPS_CEILING }],
        ['roomDepth', room_manager_1.MAX_ROOM_DEPTH, 'levels'],
        ['messageBytesInPrompt', room_manager_1.PROMPT_MESSAGE_BYTES, 'bytes'],
        ['longPromptLimit', { win32: long_prompt_1.LONG_PROMPT_LIMIT_WIN32, other: long_prompt_1.LONG_PROMPT_LIMIT_OTHER }, 'characters'],
        ['stopGraceMs', stop_contract_1.DEFAULT_STOP_GRACE_MS, 'milliseconds'],
        ['webhookWindowSeconds', tokens_1.WEBHOOK_WINDOW_MS / 1000, 'seconds'],
    ];
    return {
        items: values.map(([name, value, unit, extra]) => {
            const note = data.LIMIT_NOTES[name];
            return { name, value, unit, ...(extra ?? {}), meaning: note?.meaning ?? null, change: note?.change ?? {} };
        }),
    };
}
function builtinProviders() {
    const drivers = [new claude_1.ClaudeProviderDriver(), new codex_1.CodexProviderDriver(), new agy_1.AgyProviderDriver(), new grok_1.GrokProviderDriver(), new kimi_1.KimiProviderDriver(), new muse_1.MuseProviderDriver()];
    return drivers.map((d) => ({
        provider: d.provider,
        confinement: d.confinement ?? null,
        supportsEffort: d.supportsEffort === true,
        supportsTalkOnly: d.supportsToolless ?? isolation_1.TOOLLESS_CAPABLE.includes(d.provider),
    }));
}
function selectionSection() {
    const f = data.SELECTION_FACTS;
    return {
        appliedByDoors: f.doorsThatApplyTheRules,
        effortOnDoors: { levels: [...selection_1.EFFORTS], nativeEffort: 'a program\'s own level name, sent as nativeEffort', behaviour: f.effortOnDoors },
        weightOnDoors: f.weightOnDoors,
        modelOnDoors: f.modelOnDoors,
        rulesModule: {
            what: f.rulesModule,
            effort: [...selection_1.EFFORTS],
            weight: [...selection_1.WEIGHTS],
            rules: f.rules,
            difference: f.difference,
        },
        mappingRevision: profiles_1.MAPPING_REVISION,
        profiles: Object.values(profiles_1.PROFILES).map((p) => ({ connector: p.connector, family: p.family, weights: p.weights, effortBinding: p.binding })),
        noProfile: Object.keys(profiles_1.NO_PROFILE_REASONS),
        providers: builtinProviders().map((p) => ({ provider: p.provider, effortOption: p.supportsEffort })),
    };
}
function accessSection() {
    const combos = [
        { talkOnly: true, isolated: true }, { talkOnly: false, isolated: true }, { talkOnly: true, isolated: false }, { talkOnly: false, isolated: false },
    ];
    return {
        rules: data.ACCESS_RULES,
        declaredLevels: combos.map((c) => ({
            talkOnly: c.talkOnly,
            isolated: c.isolated,
            declared: (0, confinement_1.memberSandboxPolicy)({ toolless: c.talkOnly ? undefined : false, isolated: c.isolated ? undefined : false }),
        })),
        sandboxPolicies: [...confinement_1.SANDBOX_POLICIES],
        memberSandboxField: data.FRAME.memberSandboxField,
        confinementKinds: [...confinement_1.CONFINEMENT_KINDS],
        controls: [...access_schema_1.ACCESS_FIELDS],
        providers: builtinProviders().map((p) => ({ provider: p.provider, declaredConfinement: p.confinement, canBeHeldTalkOnly: p.supportsTalkOnly, holdsWithOwnSwitch: [...(confinement_1.ENFORCED_LEVELS[p.provider] ?? [])], holdsReadOnly: Boolean(confinement_1.ENFORCED_LEVELS[p.provider]?.includes('read-only')), hasBypassFlag: !confinement_1.NO_BYPASS_FLAG.includes(p.provider) })),
        notAnOperatingSystemSandbox: data.ACCESS_RULES.declaredIsNotSandbox,
    };
}
function startupSection() {
    const old = legacy_name_1.LEGACY.envPrefix + 'EXAMPLE';
    return {
        refusals: data.STARTUP_NOTES.map((n) => {
            const sample = n.id === 'old_variable' ? (0, legacy_name_1.oldVariableProblems)({ [old]: 'x' })[0]
                : n.id === 'two_state_folders' ? (0, legacy_name_1.stateConflictMessage)('<current state folder>', '<former state folder>')
                    : undefined;
            return { ...n, ...(sample ? { sampleMessage: sample } : {}) };
        }),
        exit: data.FRAME.startupExit,
    };
}
function protocolSection() {
    const newest = mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS[mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS.length - 1];
    return {
        supportedVersions: [...mcp_profile_1.SUPPORTED_PROTOCOL_VERSIONS],
        unknownVersion: data.FRAME.unknownVersion(newest),
        newestSupported: newest,
        serverName: 'callmesh',
        instructions: { text: mcp_profile_1.MCP_INSTRUCTIONS, bytes: Buffer.byteLength(mcp_profile_1.MCP_INSTRUCTIONS, 'utf8'), where: 'result.instructions of the initialize answer' },
        ...data.PROTOCOL_FACTS,
        discovery: data.FRAME.discovery,
    };
}
function sizeOf(value) {
    return Buffer.byteLength(JSON.stringify(value), 'utf8');
}
/** Builds the guide from the engine as it is now. The same on every door: nothing in it depends on the process, the environment or a state folder. */
function buildGuide() {
    const terms = data.TERMS;
    const sections = {
        vocabulary: { note: data.FRAME.vocabularyNote, terms },
        operations: operationsSection(),
        envelope: envelopeSection(),
        states: statesSection(),
        errors: errorsSection(),
        limits: limitsSection(),
        selection: selectionSection(),
        access: accessSection(),
        startup: startupSection(),
        protocol: protocolSection(),
        unknowns: { items: data.UNKNOWNS },
    };
    const engine = { name: 'callmesh', purpose: data.ENGINE_PURPOSE };
    // the revision covers every meaning and every generated fact, and nothing that only reports sizes
    const contractRevision = (0, crypto_1.createHash)('sha256')
        .update(JSON.stringify((0, registry_1.canonical)({ guideVersion: data.GUIDE_VERSION, engine, howToUse: data.HOW_TO_USE, sections })))
        .digest('hex')
        .slice(0, 12);
    const index = exports.SECTION_NAMES.map((section) => ({
        section,
        bytes: sizeOf(sections[section]),
        summary: data.SECTION_SUMMARIES[section] ?? '',
        fetch: { command: `callmesh guide ${section}`, tool: { name: exports.GUIDE_TOOL_NAME, input: { section } }, http: `GET /guide/${section}` },
    }));
    return { guideVersion: data.GUIDE_VERSION, contractRevision, engine, howToUse: data.HOW_TO_USE, index, ...sections };
}
function isSectionName(s) {
    return exports.SECTION_NAMES.includes(s);
}
/** The term whose name or alias is `name` (any letter case), or undefined. */
function findTerm(guide, name) {
    const want = name.trim().toLowerCase();
    const terms = guide.vocabulary.terms;
    return terms.find((t) => t.name.toLowerCase() === want || (t.aliases ?? []).some((a) => a.toLowerCase() === want));
}
/**
 * The answer to a request for the guide, the same on every door: the whole guide, one section (with its size) or one term.
 * An unknown section or term is refused as invalid_input and says what exists.
 */
function answerGuide(request = {}, guide = buildGuide()) {
    const { section, term } = request;
    if (section !== undefined && term !== undefined)
        throw new registry_1.OperationError('invalid_input', 'callmesh_guide takes a section or a term, not both');
    if (section !== undefined) {
        if (typeof section !== 'string' || !isSectionName(section)) {
            throw new registry_1.OperationError('invalid_input', `Unknown guide section ${JSON.stringify(section)}. Sections: ${exports.SECTION_NAMES.join(', ')}.`);
        }
        const entry = guide.index.find((i) => i.section === section);
        return { guideVersion: guide.guideVersion, contractRevision: guide.contractRevision, section, bytes: entry.bytes, content: guide[section] };
    }
    if (term !== undefined) {
        const found = typeof term === 'string' ? findTerm(guide, term) : undefined;
        if (!found) {
            const names = guide.vocabulary.terms.map((t) => t.name).join(', ');
            throw new registry_1.OperationError('invalid_input', `Unknown guide term ${JSON.stringify(term)}. Terms: ${names}.`);
        }
        return { guideVersion: guide.guideVersion, contractRevision: guide.contractRevision, term: found };
    }
    return guide;
}
// ---------------------------------------------------------------------------------------------------------------
// completeness
/**
 * What the guide lacks: an operation, a core tool or an error code that exists in the engine and has no entry, an entry for
 * something that is gone, a word without a meaning. Empty when the guide covers the engine. A test holds it empty; a newly
 * added operation with no entry makes it fail.
 */
function guideProblems(guide = buildGuide()) {
    const problems = [];
    const knownCodes = new Set(Object.keys(data.ERROR_NOTES));
    const ops = guide.operations.roomOperations;
    for (const name of Object.keys(registry_1.OPERATIONS)) {
        const entry = ops.find((o) => o.name === name);
        if (!entry) {
            problems.push(`operation ${name} is missing from the guide`);
            continue;
        }
        if (!data.OPERATION_NOTES[name])
            problems.push(`operation ${name} has no entry in guide-data OPERATION_NOTES`);
        const n = entry.names;
        if (!n.mcp && !n.cli && !n.http.length && !n.webhook.length)
            problems.push(`operation ${name} has a name on no door`);
    }
    for (const name of Object.keys(data.OPERATION_NOTES))
        if (!registry_1.OPERATIONS[name])
            problems.push(`OPERATION_NOTES describes ${name}, which is not in the registry`);
    const tools = guide.operations.coreTools;
    for (const t of (0, mcp_profile_1.coreToolDefinitions)([])) {
        if (!data.CORE_TOOL_NOTES[t.name])
            problems.push(`core tool ${t.name} has no entry in guide-data CORE_TOOL_NOTES`);
        if (!tools.some((x) => x.name === t.name))
            problems.push(`core tool ${t.name} is missing from the guide`);
    }
    for (const name of Object.keys(data.CORE_TOOL_NOTES))
        if (!(0, mcp_profile_1.coreToolDefinitions)([]).some((t) => t.name === name))
            problems.push(`CORE_TOOL_NOTES describes ${name}, which is not a core tool`);
    for (const code of [...registry_1.OPERATION_ERROR_CODES, ...tokens_1.AUTH_ERROR_CODES])
        if (!knownCodes.has(code))
            problems.push(`error code ${code} has no entry in guide-data ERROR_NOTES`);
    for (const note of [...Object.values(data.OPERATION_NOTES), ...Object.values(data.CORE_TOOL_NOTES)]) {
        for (const code of note.errors ?? [])
            if (!knownCodes.has(code))
                problems.push(`error code ${code} is named by an operation or tool and has no entry in ERROR_NOTES`);
    }
    for (const f of data.FLOWS)
        for (const s of f.steps)
            if (!registry_1.OPERATIONS[s.operation])
                problems.push(`flow "${f.name}" names ${s.operation}, which is not an operation`);
    for (const s of agent_state_1.AGENT_STATE_NAMES)
        if (!data.AGENT_STATE_MEANINGS[s])
            problems.push(`agent state ${s} has no meaning`);
    for (const h of agent_state_1.AGENT_HEALTHS)
        if (!data.HEALTH_MEANINGS[h])
            problems.push(`health ${h} has no meaning`);
    for (const s of job_manager_1.JOB_STATES)
        if (!data.JOB_STATE_MEANINGS[s])
            problems.push(`job state ${s} has no meaning`);
    for (const c of ['answered', 'withdrawn', ...agent_state_1.RECOVERY_CAUSES])
        if (!data.CLOSE_CAUSE_MEANINGS[c])
            problems.push(`close cause ${c} has no meaning`);
    for (const s of exports.SECTION_NAMES)
        if (!data.SECTION_SUMMARIES[s])
            problems.push(`section ${s} has no summary`);
    for (const l of guide.limits.items)
        if (!l.meaning)
            problems.push(`limit ${l.name} has no entry in guide-data LIMIT_NOTES`);
    const terms = guide.vocabulary.terms;
    const names = new Set();
    for (const t of terms) {
        for (const n of [t.name, ...(t.aliases ?? [])].map((x) => x.toLowerCase())) {
            if (names.has(n))
                problems.push(`vocabulary: the name ${n} is used twice`);
            names.add(n);
        }
        if (!t.meaning.trim() || !t.use.trim())
            problems.push(`vocabulary: ${t.name} lacks a meaning or a rule`);
    }
    for (const t of terms)
        for (const r of t.relations)
            if (!names.has(r.term.toLowerCase()))
                problems.push(`vocabulary: ${t.name} relates to ${r.term}, which is not a term`);
    return problems;
}
// ---------------------------------------------------------------------------------------------------------------
// readable text
function scalar(v) {
    if (v === null || v === undefined)
        return '-';
    if (typeof v === 'string')
        return v;
    return JSON.stringify(v);
}
function lines(value, indent, out) {
    if (Array.isArray(value)) {
        for (const item of value) {
            if (item && typeof item === 'object') {
                const entries = Object.entries(item);
                const head = entries.find(([k]) => ['name', 'code', 'term', 'state', 'health', 'cause', 'section', 'id', 'provider', 'operation', 'about', 'cycle'].includes(k));
                out.push(`${indent}- ${head ? scalar(head[1]) : ''}`.trimEnd());
                for (const [k, v] of entries) {
                    if (head && k === head[0])
                        continue;
                    lines({ [k]: v }, indent + '  ', out);
                }
            }
            else
                out.push(`${indent}- ${scalar(item)}`);
        }
        return;
    }
    if (value && typeof value === 'object') {
        for (const [k, v] of Object.entries(value)) {
            if (v && typeof v === 'object' && (Array.isArray(v) ? v.length > 0 : Object.keys(v).length > 0)) {
                if (Array.isArray(v) && v.every((x) => x === null || typeof x !== 'object'))
                    out.push(`${indent}${k}: ${v.map(scalar).join('; ')}`);
                else {
                    out.push(`${indent}${k}:`);
                    lines(v, indent + '  ', out);
                }
            }
            else
                out.push(`${indent}${k}: ${Array.isArray(v) ? '(none)' : scalar(v)}`);
        }
        return;
    }
    out.push(`${indent}${scalar(value)}`);
}
/** The answer as readable text, for the command. The text carries the same facts as the object. */
function renderGuideText(answer) {
    const out = [];
    const head = `Callmesh operating guide, version ${answer.guideVersion}, contract revision ${answer.contractRevision}`;
    if (answer.section !== undefined) {
        out.push(`${head}`, `Section: ${answer.section} (${answer.bytes} bytes)`, '');
        lines(answer.content, '', out);
    }
    else if (answer.term !== undefined) {
        out.push(head, '');
        lines(answer.term, '', out);
    }
    else {
        const { guideVersion: _v, contractRevision: _r, index, engine, howToUse, ...rest } = answer;
        out.push(head, '', engine.purpose, '', 'How to use this guide:');
        for (const h of howToUse)
            out.push(`  - ${h}`);
        out.push('', 'Index:');
        for (const i of index)
            out.push(`  ${i.section} (${i.bytes} bytes): ${i.summary}`);
        for (const name of exports.SECTION_NAMES) {
            out.push('', `== ${name.toUpperCase()} ==`);
            lines(rest[name], '', out);
        }
    }
    return out.join('\n');
}
/** The short text the command prints for `callmesh guide --help` and in the top-level help. */
exports.GUIDE_HELP = '  guide [section]   |   guide term <name>   (the engine\'s operating guide: vocabulary, operations, errors, limits; --json for the object; sections: ' +
    exports.SECTION_NAMES.join(', ') + ')';
//# sourceMappingURL=guide.js.map