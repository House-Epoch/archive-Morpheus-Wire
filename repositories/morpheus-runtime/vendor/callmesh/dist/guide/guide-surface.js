"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.rootPointer = rootPointer;
exports.createGuideSurface = createGuideSurface;
const registry_1 = require("../ops/registry");
const guide_1 = require("./guide");
/**
 * The guide as a feature surface: the same answer on the command (`callmesh guide`), the MCP tool (callmesh_guide) and HTTP
 * (GET /guide, GET /guide/<section>, GET /guide/term/<name>). The HTTP root answers with a pointer to the guide.
 */
function toRequest(args) {
    const reason = (0, registry_1.checkSchema)(args, guide_1.GUIDE_TOOL.inputSchema, 'input');
    if (reason)
        throw new registry_1.OperationError('invalid_input', `${guide_1.GUIDE_TOOL_NAME}: ${reason}`);
    return { section: args.section, term: args.term };
}
/** What the HTTP root says: where the guide is, for a client that knows nothing but the address. */
function rootPointer() {
    const guide = (0, guide_1.buildGuide)();
    return {
        name: 'callmesh',
        purpose: guide.engine.purpose,
        guide: { http: '/guide', section: '/guide/{section}', term: '/guide/term/{name}', mcpTool: guide_1.GUIDE_TOOL_NAME, command: 'callmesh guide' },
        guideVersion: guide.guideVersion,
        contractRevision: guide.contractRevision,
        other: { mcp: 'POST /mcp', health: 'GET /health' },
    };
}
function createGuideSurface() {
    const notFound = (message) => ({ status: 404, body: { error: message, code: 'invalid_input' } });
    return {
        name: 'guide',
        mcpTools: () => [guide_1.GUIDE_TOOL],
        callMcpTool: async (name, args) => {
            if (name !== guide_1.GUIDE_TOOL_NAME)
                throw new Error(`Unknown guide tool: ${name}`);
            return (0, guide_1.answerGuide)(toRequest(args ?? {}));
        },
        handleHttp: async (req) => {
            const isRoot = req.pathname === '/';
            if (!isRoot && req.pathname !== '/guide' && !req.pathname.startsWith('/guide/'))
                return undefined;
            if (req.method.toUpperCase() !== 'GET')
                return { status: 405, body: { error: 'Method not allowed' } };
            if (isRoot)
                return { status: 200, body: rootPointer() };
            const parts = req.pathname.split('/').filter(Boolean).map((p) => decodeURIComponent(p));
            try {
                if (parts.length === 1)
                    return { status: 200, body: (0, guide_1.answerGuide)() };
                if (parts.length === 2)
                    return { status: 200, body: (0, guide_1.answerGuide)({ section: parts[1] }) };
                if (parts.length === 3 && parts[1] === 'term')
                    return { status: 200, body: (0, guide_1.answerGuide)({ term: parts[2] }) };
                return notFound(`Route not found: ${req.method} ${req.pathname}`);
            }
            catch (err) {
                if (err instanceof registry_1.OperationError && err.code === 'invalid_input')
                    return notFound(err.message);
                throw err;
            }
        },
        cliCommands: () => ['guide'],
        handleCli: async (ctx) => {
            const extra = Object.keys(ctx.flags).filter((k) => k !== 'json');
            if (extra.length)
                throw new registry_1.OperationError('invalid_input', `Unknown flag --${extra[0]}. Usage: callmesh guide [<section> | term <name>] [--json]`);
            const [first, ...rest] = ctx.positionals;
            let request = {};
            if (first === 'term') {
                if (!rest.length)
                    throw new registry_1.OperationError('invalid_input', 'Usage: callmesh guide term <name>');
                request = { term: rest.join(' ') };
            }
            else if (first !== undefined) {
                if (rest.length)
                    throw new registry_1.OperationError('invalid_input', 'Usage: callmesh guide [<section> | term <name>] [--json]');
                request = { section: first };
            }
            const answer = (0, guide_1.answerGuide)(request);
            ctx.print(ctx.json ? answer : (0, guide_1.renderGuideText)(answer));
        },
        cliHelp: () => guide_1.GUIDE_HELP,
    };
}
//# sourceMappingURL=guide-surface.js.map