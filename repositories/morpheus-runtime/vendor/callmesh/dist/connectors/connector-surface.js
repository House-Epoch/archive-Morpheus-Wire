"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.createConnectorSurface = createConnectorSurface;
const inputs_1 = require("../surface/inputs");
function createConnectorSurface(router) {
    async function run(kind, id) {
        if (kind !== 'inspect' && kind !== 'health')
            throw new Error('Expected connector inspect or health');
        if (id && !router.listProviders().includes(id))
            throw new Error(`Unknown provider: ${id}`);
        const get = (provider) => kind === 'inspect' ? router.inspectConnector(provider) : router.assessConnectorHealth(provider);
        return id ? get(id) : { providers: Object.fromEntries(await Promise.all(router.listProviders().map(async (provider) => [provider, await get(provider)]))) };
    }
    return {
        name: 'connectors',
        mcpTools: () => ['inspect', 'health'].map(kind => ({ name: `callmesh_connector_${kind}`, description: `Read-only connector ${kind}`, inputSchema: { type: 'object', properties: { provider: { type: 'string' } }, additionalProperties: false } })),
        async callMcpTool(name, args) {
            if (Object.keys(args).some(k => k !== 'provider') || (args.provider !== undefined && (typeof args.provider !== 'string' || !args.provider)))
                throw new Error('Invalid connector arguments');
            const kind = name === 'callmesh_connector_inspect' ? 'inspect' : name === 'callmesh_connector_health' ? 'health' : '';
            return run(kind, args.provider);
        },
        async handleHttp(req) {
            if (req.pathname !== '/connectors' && !req.pathname.startsWith('/connectors/'))
                return undefined;
            if (req.method.toUpperCase() !== 'GET')
                return { status: 405, body: { error: 'Method not allowed' } };
            const parts = req.pathname.split('/').filter(Boolean);
            if (parts.length > 2 || [...req.query.keys()].some(k => k !== 'health') || (req.query.has('health') && !['true', 'false'].includes(req.query.get('health'))))
                return { status: 400, body: { error: 'Invalid connector request' } };
            const id = parts[1] && decodeURIComponent(parts[1]);
            if (id && !router.listProviders().includes(id))
                return { status: 404, body: { error: 'Unknown provider' } };
            return { status: 200, body: await run(req.query.get('health') === 'true' ? 'health' : 'inspect', id) };
        },
        cliCommands: () => ['connector'],
        async handleCli(ctx) { (0, inputs_1.refuseUnknownFlags)(ctx.flags, [], 'connector'); if (ctx.positionals.length > 2)
            throw new Error('Usage: connector inspect|health [provider] [--json]'); ctx.print(await run(ctx.positionals[0], ctx.positionals[1])); },
        cliHelp: () => '  connector inspect|health [provider] [--json]   Read-only connector knowledge and health',
    };
}
//# sourceMappingURL=connector-surface.js.map