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
exports.readPlaybook = readPlaybook;
exports.createExtensionSurface = createExtensionSurface;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const feature_surface_1 = require("../surface/feature-surface");
const conformance_1 = require("./conformance");
const scaffold_1 = require("./scaffold");
/** The six drivers that ship inside callmesh. */
const BUILT_IN_IDS = ['claude', 'codex', 'agy', 'grok', 'kimi', 'muse'];
/**
 * Reads the extension playbook. The compiled file lives in `dist/extensions/` or `.build-extensions/extensions/`
 * (and the source in `src/extensions/`), all two levels below the repository root.
 */
function readPlaybook() {
    // A Windows checkout may store the file with CRLF line endings; agents and callers always get LF.
    return fs.readFileSync(path.resolve(__dirname, '..', '..', 'docs', 'EXTENSION-PLAYBOOK.md'), 'utf8').replace(/\r\n/g, '\n');
}
const USAGE = {
    new: 'Usage: callmesh extension new <id> [--binary <name>] [--name "<Display Name>"] [--builtin] [--dir <path>] [--overwrite] | callmesh extension new <id> --manifest-only [--name "<Display Name>"] [--dir <extensions folder>] [--overwrite]',
    check: 'Usage: callmesh extension check <id> [--live] [--cd <dir>]',
    all: 'Usage: callmesh extension <list|playbook|new|check> ...',
};
function str(v) {
    return typeof v === 'string' && v.length > 0 ? v : undefined;
}
function truthy(v) {
    return v === true || v === 'true';
}
function createExtensionSurface(router) {
    const list = () => router.listProviders().map((id) => ({
        id,
        displayName: router.getProvider(id).displayName,
        builtIn: BUILT_IN_IDS.includes(id),
    }));
    const requireKnown = (id) => {
        if (!id)
            throw new Error('id is required');
        if (!router.listProviders().includes(id)) {
            throw new Error(`Unknown provider '${id}'. Registered: ${router.listProviders().join(', ')}`);
        }
        return id;
    };
    const scaffold = (args) => {
        const id = str(args.id);
        if (!id)
            throw new Error('id is required');
        const kind = str(args.kind);
        if (kind !== undefined && kind !== 'runtime' && kind !== 'builtin')
            throw new Error("kind must be 'runtime' or 'builtin'");
        return (0, scaffold_1.scaffoldExtension)({
            id,
            displayName: str(args.displayName),
            binary: str(args.binary),
            kind: kind,
            // Where files land and whether existing ones are replaced is decided only at the terminal (--dir, --overwrite).
            // A caller over MCP or HTTP always writes to the default extensions folder and never replaces anything.
        });
    };
    const check = (id, args) => (0, conformance_1.checkExtension)(router, id, { live: truthy(args.live), cd: str(args.cd) });
    const tools = [
        {
            name: 'callmesh_extension_list',
            description: 'List every command-line tool callmesh can drive: its id, its display name, and whether it is one of the six built-in drivers (claude, codex, agy, grok, kimi, muse) or an added extension.',
            inputSchema: { type: 'object', properties: {} },
        },
        {
            name: 'callmesh_extension_playbook',
            description: 'Returns the playbook for adding a new agent command-line tool to callmesh: the survey checklist, the build steps and the quality bar. Call this first when asked to add a new agent CLI, including yourself.',
            inputSchema: { type: 'object', properties: {} },
        },
        {
            name: 'callmesh_extension_scaffold',
            description: 'Create the starting files for a new driver: a runtime extension (a folder of plain JavaScript, no callmesh change needed) or a built-in driver (TypeScript inside the callmesh repository). Fails if the id is invalid or the files already exist (unless overwrite is true).',
            inputSchema: {
                type: 'object',
                properties: {
                    id: { type: 'string', description: 'New provider id: lower-case letters, digits and dashes, starting with a letter' },
                    displayName: { type: 'string', description: 'Human name, e.g. "Acme Agent CLI"' },
                    binary: { type: 'string', description: "The tool's command name (defaults to the id)" },
                    kind: { type: 'string', enum: ['runtime', 'builtin'], description: "'runtime' (default) or 'builtin'" },
                },
                required: ['id'],
            },
        },
        {
            name: 'callmesh_extension_check',
            description: 'Run the quality check on one driver and return the report: one line per check, each pass, fail or skip. Without live it only inspects the driver; with live it starts the real tool, so use it only when the tool is installed and signed in.',
            inputSchema: {
                type: 'object',
                properties: {
                    id: { type: 'string', description: 'Provider id to check' },
                    live: { type: 'boolean', description: 'Also run the real-tool checks (starts processes)' },
                    cd: { type: 'string', description: 'Working directory for the live checks (default: a fresh temporary folder)' },
                },
                required: ['id'],
            },
        },
    ];
    const printList = (ctx) => {
        const rows = list();
        if (ctx.json)
            return ctx.print({ extensions: rows });
        ctx.print(rows.map((r) => `${r.id.padEnd(16)} ${r.builtIn ? 'built-in' : 'extension'}  ${r.displayName}`).join('\n'));
    };
    return {
        name: 'extensions',
        mcpTools: () => tools,
        async callMcpTool(name, args) {
            switch (name) {
                case 'callmesh_extension_list':
                    return { extensions: list() };
                case 'callmesh_extension_playbook':
                    return { playbook: readPlaybook() };
                case 'callmesh_extension_scaffold':
                    return scaffold(args);
                case 'callmesh_extension_check':
                    return check(requireKnown(str(args.id)), args);
                default:
                    throw new Error(`Unknown extension tool '${name}'`);
            }
        },
        async handleHttp(req) {
            const parts = req.pathname.split('/').filter(Boolean);
            if (parts[0] !== 'extensions' || !req.pathname.startsWith('/extensions'))
                return undefined;
            const method = req.method.toUpperCase();
            try {
                if (parts.length === 1) {
                    if (method === 'GET')
                        return { status: 200, body: { extensions: list() } };
                    return { status: 405, body: { error: 'Method not allowed' } };
                }
                if (parts.length === 2 && parts[1] === 'playbook') {
                    if (method === 'GET')
                        return { status: 200, body: { playbook: readPlaybook() } };
                    return { status: 405, body: { error: 'Method not allowed' } };
                }
                if (parts.length === 2 && parts[1] === 'scaffold') {
                    if (method !== 'POST')
                        return { status: 405, body: { error: 'Method not allowed' } };
                    const body = ((await req.readJson()) || {});
                    return { status: 201, body: scaffold(body) };
                }
                if (parts.length === 3 && parts[2] === 'check') {
                    if (method !== 'POST')
                        return { status: 405, body: { error: 'Method not allowed' } };
                    const id = parts[1];
                    if (!router.listProviders().includes(id))
                        return { status: 404, body: { error: `Unknown provider '${id}'` } };
                    const body = ((await req.readJson()) || {});
                    return { status: 200, body: await check(id, body) };
                }
                return { status: 404, body: { error: 'Not found' } };
            }
            catch (err) {
                return { status: 400, body: { error: err instanceof Error ? err.message : String(err) } };
            }
        },
        cliCommands: () => ['extension'],
        async handleCli(ctx) {
            const [sub, id] = ctx.positionals;
            switch (sub) {
                case 'list':
                    printList(ctx);
                    return;
                case 'playbook': {
                    const playbook = readPlaybook();
                    ctx.print(ctx.json ? { playbook } : playbook);
                    return;
                }
                case 'new': {
                    if (!id)
                        throw new Error(USAGE.new);
                    const result = (0, scaffold_1.scaffoldExtension)({
                        id,
                        displayName: (0, feature_surface_1.flagString)(ctx.flags, 'name'),
                        binary: (0, feature_surface_1.flagString)(ctx.flags, 'binary'),
                        kind: ctx.flags.builtin === true ? 'builtin' : 'runtime',
                        targetDir: (0, feature_surface_1.flagString)(ctx.flags, 'dir'),
                        overwrite: ctx.flags.overwrite === true,
                        manifestOnly: ctx.flags['manifest-only'] === true,
                    });
                    if (ctx.json)
                        return ctx.print(result);
                    ctx.print([
                        `Created ${result.kind} extension '${result.id}' in ${result.dir}`,
                        ...result.files.map((f) => `  ${f}`),
                        'Next:',
                        ...result.nextSteps.map((s, i) => `  ${i + 1}. ${s}`),
                    ].join('\n'));
                    return;
                }
                case 'check': {
                    if (!id)
                        throw new Error(USAGE.check);
                    if (!router.listProviders().includes(id)) {
                        throw new Error(`Unknown provider '${id}'. Registered: ${router.listProviders().join(', ')}`);
                    }
                    const report = await (0, conformance_1.checkExtension)(router, id, {
                        live: ctx.flags.live === true,
                        cd: (0, feature_surface_1.flagString)(ctx.flags, 'cd'),
                    });
                    ctx.print(ctx.json ? report : (0, conformance_1.formatConformanceReport)(report));
                    if (!report.passed) {
                        const failed = report.checks.filter((c) => c.status === 'fail').map((c) => c.key);
                        throw new Error(`Extension '${id}' did not pass: ${failed.join(', ')}`);
                    }
                    return;
                }
                default:
                    throw new Error(USAGE.all);
            }
        },
        cliHelp: () => [
            '  extension list                              every tool callmesh can drive (built-in and added)',
            '  extension playbook                          print the playbook for adding a new agent CLI (start here)',
            '  extension new <id> [--binary <name>] [--name "<Display Name>"] [--builtin] [--dir <path>] [--overwrite]',
            '                                              create the starting files for a new driver (index.js, SURVEY.md and its callmesh-extension.json manifest)',
            '  extension new <id> --manifest-only [--name "<Display Name>"] [--dir <extensions folder>]',
            '                                              write only the manifest for an extension folder that has index.js but no manifest',
            '  extension check <id> [--live] [--cd <dir>]  run the quality check (--live starts the real tool)',
        ].join('\n'),
    };
}
//# sourceMappingURL=extension-surface.js.map