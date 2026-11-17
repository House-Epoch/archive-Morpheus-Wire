"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.createModelSurface = createModelSurface;
const feature_surface_1 = require("../surface/feature-surface");
const model_catalog_1 = require("./model-catalog");
function describeList(id, list) {
    if (!('models' in list))
        return `${id}\n  could not read: ${list.error}`;
    const count = `${list.models.length} model${list.models.length === 1 ? '' : 's'}`;
    const lines = [`${id}  (${list.source}, ${count})`];
    for (const m of list.models) {
        const parts = [m.id];
        if (m.name)
            parts.push(m.name);
        if (m.isDefault)
            parts.push('[default]');
        if (m.efforts && m.efforts.length > 0)
            parts.push(`efforts: ${m.efforts.join(', ')}`);
        lines.push('  ' + parts.join('  '));
    }
    if (!list.complete)
        lines.push(`  (examples only: ${list.note || 'the tool accepts other names too'})`);
    if (list.stale)
        lines.push(`  (could not refresh: ${list.error || 'unknown reason'}; showing the last list it gave)`);
    return lines.join('\n');
}
function createModelSurface(router, catalog = new model_catalog_1.ModelCatalog(router)) {
    const tools = [
        {
            name: 'callmesh_models',
            description: 'Ask each agent tool which models its own family has: every tool reports its own list (never guessed), and callmesh remembers it for a day. ' +
                'Use this before saving a name or choosing a model, so the model you pick really exists in that family. ' +
                'Give a provider (for example codex) for one family, or leave it out for all of them. A list marked complete: false is examples only, because that tool accepts other names too.',
            inputSchema: {
                type: 'object',
                properties: {
                    provider: { type: 'string', description: 'One tool family, for example claude, codex, agy, grok or kimi. Leave out for all families.' },
                    refresh: { type: 'boolean', description: 'true = ask the tool again now instead of using the remembered list' },
                },
            },
        },
    ];
    const known = (id) => router.listProviders().includes(id);
    async function callMcpTool(name, a) {
        if (name !== 'callmesh_models')
            throw new Error(`Unknown models tool: ${name}`);
        const refresh = a.refresh === true;
        const provider = typeof a.provider === 'string' && a.provider !== '' ? a.provider : undefined;
        if (provider)
            return catalog.get(provider, { refresh });
        return { providers: await catalog.all({ refresh }) };
    }
    async function handleHttp(req) {
        if (req.pathname !== '/models' && !req.pathname.startsWith('/models/'))
            return undefined;
        const parts = req.pathname.split('/').filter(Boolean);
        if (req.method.toUpperCase() !== 'GET')
            return { status: 405, body: { error: 'Method not allowed' } };
        const refresh = ['1', 'true', 'yes'].includes((req.query.get('refresh') || '').toLowerCase());
        if (parts.length === 1)
            return { status: 200, body: { providers: await catalog.all({ refresh }) } };
        if (parts.length > 2)
            return { status: 404, body: { error: 'Not found' } };
        const id = decodeURIComponent(parts[1]);
        if (!known(id))
            return { status: 404, body: { error: `Unknown provider: ${id}` } };
        try {
            return { status: 200, body: await catalog.get(id, { refresh }) };
        }
        catch (err) {
            return { status: 502, body: { error: err instanceof Error ? err.message : String(err) } };
        }
    }
    async function handleCli(ctx) {
        const refresh = ctx.flags.refresh === true || (0, feature_surface_1.flagString)(ctx.flags, 'refresh') === 'true';
        const provider = ctx.positionals[0];
        if (provider) {
            if (!known(provider)) {
                throw new Error(`Unknown provider "${provider}". Known providers: ${router.listProviders().join(', ')}`);
            }
            const list = await catalog.get(provider, { refresh });
            return ctx.print(ctx.json ? list : describeList(provider, list));
        }
        const all = await catalog.all({ refresh });
        if (ctx.json)
            return ctx.print({ providers: all });
        ctx.print(Object.entries(all)
            .map(([id, list]) => describeList(id, list))
            .join('\n\n'));
    }
    return {
        name: 'models',
        catalog,
        mcpTools: () => tools,
        callMcpTool,
        handleHttp,
        cliCommands: () => ['models'],
        handleCli,
        cliHelp: () => [
            '  models [<provider>] [--refresh]   (each tool reports its own models; remembered for a day)',
        ].join('\n'),
    };
}
//# sourceMappingURL=model-surface.js.map