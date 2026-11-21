"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.MODEL_UNVERIFIABLE_CODE = exports.UNKNOWN_MODEL_CODE = void 0;
exports.createNameSurface = createNameSurface;
const feature_surface_1 = require("../surface/feature-surface");
const inputs_1 = require("../surface/inputs");
const name_directory_1 = require("./name-directory");
const name_directory_2 = require("./name-directory");
class NotFoundError extends Error {
}
function coded(code, message) {
    return Object.assign(new Error(message), { code });
}
/** The refusal codes of the model check: a model a fresh complete list lacks, and a model that could not be checked under strict. */
exports.UNKNOWN_MODEL_CODE = 'unknown_model';
exports.MODEL_UNVERIFIABLE_CODE = 'model_unverifiable';
function str(v) {
    return typeof v === 'string' && v !== '' ? v : undefined;
}
function describeEntry(e) {
    const what = e.kind === 'external' ? 'external' : `${e.provider}${e.model ? '/' + e.model : ''}`;
    const parts = ['@' + e.alias, what];
    if (e.designation)
        parts.push(e.designation);
    if (e.kind === 'agent')
        parts.push(e.tools ? 'tools' : 'talk-only');
    const words = (0, name_directory_1.selectionLayer)(e);
    for (const key of ['family', 'weight', 'effort', 'nativeEffort'])
        if (words[key])
            parts.push(`${key}=${words[key]}`);
    if (e.isolated === false)
        parts.push('own-setup');
    // environment values are the operator's own data: a text listing shows the names of the variables, never the values
    if (e.env && Object.keys(e.env).length)
        parts.push(`env: ${Object.keys(e.env).join(', ')}`);
    return parts.join('  ');
}
function createNameSurface(router, names = new name_directory_2.NameDirectory({ knownProviders: () => router.listProviders() }), opts = {}) {
    const ALIAS_HELP = 'The name, letters, digits, _ or -, for example "astra". Always used lower-case.';
    const tools = [
        {
            name: 'callmesh_name_set',
            description: 'Save a name once, then reuse it everywhere: a name is set once and then used to build rooms and to address exactly that model with @name. ' +
                'Give the provider (the tool family, for example codex) and the model within it (for example gpt-6-astra), plus an optional designation (a role such as reviewer) and persona text. ' +
                'The model is checked against that family\'s own model list (see callmesh_models): a model that a fresh, complete list does not contain is refused (code unknown_model) unless force is true. ' +
                'When the list cannot say (it is old, only examples, or never fetched) the name is saved with a warning that gives the reason; strict: true refuses that case instead (code model_unverifiable). ' +
                'Setting an existing name replaces it. Names are talk-only in rooms unless tools is true. Use external: true for a person, app or cloud agent that callmesh does not start.',
            inputSchema: {
                type: 'object',
                properties: {
                    alias: { type: 'string', description: ALIAS_HELP },
                    provider: { type: 'string', description: 'The tool family, for example claude, codex, agy, grok or kimi. Required unless external.' },
                    ...(0, inputs_1.selectionProperties)(),
                    designation: { type: 'string', description: 'A role others can address, for example "reviewer"' },
                    persona: { type: 'string', description: 'Persona or standing instruction given to the model' },
                    tools: { type: 'boolean', description: 'true = may use its tools (files, commands) in a room. Default false (talk-only).' },
                    isolated: { type: 'boolean', description: 'false = run with the tool\'s own setup (its instruction file, hooks and skills). Default: isolated.' },
                    env: { type: 'object', additionalProperties: { type: 'string' }, description: 'Extra environment variables for the tool\'s process, as { NAME: "value" }. Values go to the child process only.' },
                    external: { type: 'boolean', description: 'A person, app or cloud agent that posts and reads through the API; never started by callmesh.' },
                    force: { type: 'boolean', description: "true = save the model even though the family's own list (callmesh_models) does not contain it" },
                    strict: { type: 'boolean', description: 'true = also refuse a model that could not be checked (its list is old, only examples, or never fetched), with code model_unverifiable. Default: save it with a warning.' },
                },
                required: ['alias'],
            },
        },
        {
            name: 'callmesh_name_list',
            description: 'List the saved names, and who you are on this machine (self) and on this channel (channel). Saved names build rooms and address exactly one model with @name.',
            inputSchema: { type: 'object', properties: {} },
        },
        {
            name: 'callmesh_name_get',
            description: 'Show one saved name: its provider, model, designation, persona and whether it may use tools.',
            inputSchema: { type: 'object', properties: { alias: { type: 'string', description: ALIAS_HELP } }, required: ['alias'] },
        },
        {
            name: 'callmesh_name_remove',
            description: 'Remove a saved name. Rooms that already use it keep their copy.',
            inputSchema: { type: 'object', properties: { alias: { type: 'string', description: ALIAS_HELP } }, required: ['alias'] },
        },
        {
            name: 'callmesh_name_me',
            description: 'Set the name stamped on messages from this machine (pass alias), or report it (no alias) as { self, channel }. A channel name set by the hub always wins over self.',
            inputSchema: {
                type: 'object',
                properties: { alias: { type: 'string', description: 'Your own name, for example "sam". Leave out to just report it.' } },
            },
        },
    ];
    const status = () => ({ self: names.getSelf(), channel: names.channelIdentity() });
    const listBody = () => ({ ...status(), names: names.list() });
    const findEntry = (alias) => {
        const key = str(alias);
        if (!key)
            throw new Error('alias is required');
        const e = names.get(key);
        if (!e)
            throw new NotFoundError(`Unknown name: ${key}`);
        return e;
    };
    /**
     * Saves a name. For an agent with a model, the model is checked against its family's own list first. Three answers:
     * known (saved); unknown, i.e. a fresh complete list lacks it (refused as unknown_model unless `force`); cannot tell
     * (saved with a warning naming the reason, or refused as model_unverifiable under `strict` unless `force`).
     */
    const saveChecked = async (input, force, strict = opts.strictModels === true) => {
        let modelCheck;
        let modelStatus;
        const provider = str(input.provider);
        const model = str(input.model);
        if (opts.checkModel && input.kind !== 'external' && provider && model) {
            const result = await opts.checkModel(provider, model);
            if (result.status === 'unknown' && !force) {
                throw coded(exports.UNKNOWN_MODEL_CODE, `"${model}" is not one of ${provider}'s models: ${result.models.join(', ')}. Pick one of these, or pass --force to save it anyway.`);
            }
            modelStatus = { status: result.status };
            if (result.status === 'unverifiable') {
                const why = result.message || `could not check "${model}" against ${provider}'s models`;
                if (strict && !force) {
                    throw coded(exports.MODEL_UNVERIFIABLE_CODE, `${why}. Strict mode refuses a model that could not be checked: pass --force to save it anyway.`);
                }
                modelCheck = why;
                if (result.reason)
                    modelStatus.reason = result.reason;
                if (typeof result.refreshable === 'boolean')
                    modelStatus.refreshable = result.refreshable;
            }
        }
        const entry = names.set(input);
        return { entry, ...(modelCheck ? { modelCheck } : {}), ...(modelStatus ? { modelStatus } : {}) };
    };
    const setFrom = async (a) => {
        const external = a.external === true || a.kind === 'external';
        return saveChecked({
            alias: String(a.alias || ''),
            kind: external ? 'external' : 'agent',
            provider: str(a.provider),
            ...(0, inputs_1.argSelection)(a),
            designation: str(a.designation),
            persona: str(a.persona),
            tools: a.tools === true ? true : undefined,
            isolated: a.isolated === false ? false : undefined,
            env: (0, inputs_1.parseEnvObject)(a.env),
        }, a.force === true, a.strict === true ? true : opts.strictModels === true);
    };
    const setBody = (r) => ({
        name: r.entry,
        ...(r.modelCheck ? { modelCheck: r.modelCheck } : {}),
        ...(r.modelStatus ? { modelStatus: r.modelStatus } : {}),
    });
    const meBody = (a) => {
        if (a.alias !== undefined && a.alias !== null && a.alias !== '') {
            names.setSelf(String(a.alias));
        }
        return status();
    };
    async function callMcpTool(name, a) {
        switch (name) {
            case 'callmesh_name_set':
                return setBody(await setFrom(a));
            case 'callmesh_name_list':
                return listBody();
            case 'callmesh_name_get':
                return { name: findEntry(a.alias) };
            case 'callmesh_name_remove':
                return { removed: names.remove(String(a.alias || '')), alias: String(a.alias || '').toLowerCase() };
            case 'callmesh_name_me':
                return meBody(a);
            default:
                throw new Error(`Unknown name tool: ${name}`);
        }
    }
    async function handleHttp(req) {
        if (req.pathname !== '/names' && !req.pathname.startsWith('/names/'))
            return undefined;
        const parts = req.pathname.split('/').filter(Boolean);
        const method = req.method.toUpperCase();
        try {
            const seg = parts.length > 1 ? decodeURIComponent(parts[1]) : undefined;
            if (parts.length === 1) {
                if (method === 'GET')
                    return { status: 200, body: listBody() };
                return { status: 405, body: { error: 'Method not allowed' } };
            }
            if (parts.length > 2)
                return { status: 404, body: { error: 'Not found' } };
            if (seg === 'me') {
                if (method === 'GET')
                    return { status: 200, body: status() };
                if (method === 'PUT') {
                    const body = ((await req.readJson()) || {});
                    if (!str(body.alias))
                        throw new Error('alias is required');
                    return { status: 200, body: meBody(body) };
                }
                return { status: 405, body: { error: 'Method not allowed' } };
            }
            if (method === 'GET')
                return { status: 200, body: { name: findEntry(seg) } };
            if (method === 'PUT') {
                const body = ((await req.readJson()) || {});
                return { status: 200, body: setBody(await setFrom({ ...body, alias: seg })) };
            }
            if (method === 'DELETE') {
                findEntry(seg);
                names.remove(seg);
                return { status: 200, body: { removed: true, alias: seg.toLowerCase() } };
            }
            return { status: 405, body: { error: 'Method not allowed' } };
        }
        catch (err) {
            const message = err instanceof Error ? err.message : String(err);
            const code = err.code;
            return { status: err instanceof NotFoundError ? 404 : 400, body: { error: message, ...(typeof code === 'string' ? { code } : {}) } };
        }
    }
    async function handleCli(ctx) {
        const sub = ctx.positionals[0];
        const f = ctx.flags;
        const out = (value, text) => ctx.print(ctx.json ? value : text);
        const youAre = () => {
            const channel = names.channelIdentity();
            if (channel)
                return `you are: @${channel} (set by the channel)`;
            const self = names.getSelf();
            if (self)
                return `you are: @${self} (set by this machine)`;
            return 'you have no name yet: callmesh name me <name>';
        };
        switch (sub) {
            case 'set': {
                const usage = 'callmesh name set <alias> (--provider <p> | --external) ' + inputs_1.SELECTION_USAGE + ' [--designation d] [--persona "<text>"] [--tools] [--not-isolated] [--env KEY=VALUE]... [--force] [--strict]';
                const alias = ctx.positionals[1];
                if (!alias)
                    throw new Error('Missing <alias>. Usage: ' + usage);
                const external = f.external === true;
                const provider = (0, feature_surface_1.flagString)(f, 'provider');
                if (!external && !provider)
                    throw new Error('Need --provider or --external. Usage: ' + usage);
                const saved = await saveChecked({
                    alias,
                    kind: external ? 'external' : 'agent',
                    provider,
                    ...(0, inputs_1.flagSelection)(f),
                    designation: (0, feature_surface_1.flagString)(f, 'designation'),
                    persona: (0, feature_surface_1.flagString)(f, 'persona'),
                    tools: f.tools === true ? true : undefined,
                    isolated: f['not-isolated'] === true ? false : undefined,
                    env: (0, inputs_1.flagEnv)(f),
                }, f.force === true, f.strict === true ? true : opts.strictModels === true);
                const text = saved.modelCheck
                    ? `${describeEntry(saved.entry)}\nnote: ${saved.modelCheck}`
                    : describeEntry(saved.entry);
                return out(setBody(saved), text);
            }
            case 'list': {
                const list = names.list();
                const lines = [youAre(), ...list.map(describeEntry)];
                return out(listBody(), lines.join('\n'));
            }
            case 'show': {
                const alias = ctx.positionals[1];
                if (!alias)
                    throw new Error('Missing <alias>. Usage: callmesh name show <alias>');
                const e = names.get(alias);
                if (!e)
                    throw new Error(`Unknown name: ${alias}`);
                const text = [describeEntry(e), e.persona ? `persona: ${e.persona}` : ''].filter(Boolean).join('\n');
                return out({ name: e }, text);
            }
            case 'remove': {
                const alias = ctx.positionals[1];
                if (!alias)
                    throw new Error('Missing <alias>. Usage: callmesh name remove <alias>');
                const removed = names.remove(alias);
                if (!removed)
                    throw new Error(`Unknown name: ${alias}`);
                return out({ removed: true, alias: alias.toLowerCase() }, `removed @${alias.toLowerCase()}`);
            }
            case 'me': {
                const alias = ctx.positionals[1];
                if (alias)
                    names.setSelf(alias);
                return out(status(), youAre());
            }
            default:
                throw new Error('Usage: callmesh name <set|list|show|remove|me> ... (run `callmesh` for details)');
        }
    }
    return {
        name: 'names',
        names,
        mcpTools: () => tools,
        // every answer leaves through the redactor: env keys are shown, env values never are
        callMcpTool: async (toolName, toolArgs) => (0, inputs_1.hideEnvValues)(await callMcpTool(toolName, toolArgs)),
        handleHttp: async (httpReq) => {
            const answer = await handleHttp(httpReq);
            return answer ? { ...answer, body: (0, inputs_1.hideEnvValues)(answer.body) } : answer;
        },
        cliCommands: () => ['name'],
        handleCli: (cliCtx) => handleCli({ ...cliCtx, print: (value) => cliCtx.print((0, inputs_1.hideEnvValues)(value)) }),
        cliHelp: () => [
            '  name set <alias> (--provider <p> | --external) ' + inputs_1.SELECTION_USAGE + ' [--designation d] [--persona "<text>"] [--tools]',
            '           [--not-isolated] [--env KEY=VALUE]... [--force] [--strict]   (--not-isolated = run with the tool\'s own setup; effort: ' + inputs_1.EFFORT_WORDS.join('|') + ')',
            '    (the model must be one of the provider\'s own models, see `models <provider>`; --force saves it anyway)',
            '    (a model that could not be checked, because the list is old, only examples or never fetched, is saved with a note; --strict refuses it)',
            '  name list   |   name show <alias>   |   name remove <alias>',
            '  name me [<alias>]   (set or show the name stamped on your messages)',
        ].join('\n'),
    };
}
//# sourceMappingURL=name-surface.js.map