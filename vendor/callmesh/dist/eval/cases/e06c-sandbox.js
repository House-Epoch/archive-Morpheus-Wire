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
exports.e06c = void 0;
const fs = __importStar(require("fs"));
const path = __importStar(require("path"));
const harness_1 = require("../harness");
const seams_1 = require("../seams");
const room_manager_1 = require("../../rooms/room-manager");
const router_1 = require("../../router");
const interaction_composer_1 = require("../../core/interaction-composer");
const media_manager_1 = require("../../media/media-manager");
const child_env_1 = require("../../process/child-env");
/**
 * E6c (step 7, R8): sandboxPolicy is real, confinement is declared, the child env is closed, secrets stay refs.
 *  (a) a Codex build with sandboxPolicy 'workspace-write' carries `-a never --sandbox workspace-write` and never
 *      `--dangerously-bypass-approvals-and-sandbox`, in single-call and conversational form
 *  (b) a driver declaring confinement 'folder-only' asked for 'os-sandbox' refuses with code 'unsupported_confinement'
 *  (c) the default child env strips HTTP_PROXY / HTTPS_PROXY / ALL_PROXY (any case) from the parent
 *  (d) persisted member state (room.json, the secrets dir) never holds a member env VALUE; only refs
 *
 * Engine seams (step 7):
 *   CallingBuild.sandboxPolicy: 'workspace-write' | 'read-only' | 'danger-full-access'  (read by every driver's build*Command)
 *   every driver has a string field `confinement`: 'os-sandbox' | 'folder-only' | 'none'
 *   module src/process/confinement.ts exports assertConfinement(driver, requested): void
 *     throws an Error with code 'unsupported_confinement' when driver.confinement cannot honour `requested`
 *   persisted room.json and <secretsDir>/*: a member env entry is stored as a ref (e.g. { ref: 'secret://...' }),
 *     the value lives only in an OS store or the caller's process; today secretsDir keeps the values: a failure line
 */
const SAMPLE_BINARY = process.platform === 'win32' ? 'C:\\e6c\\bin\\tool.exe' : '/e6c/bin/tool';
const SECRET = 'sk-eval-plaintext-7f3a91c2';
function hasPair(args, a, b) {
    return args.some((x, i) => x === a && args[i + 1] === b);
}
async function partA(problems) {
    const codex = new router_1.CallmeshRouter().getProvider('codex');
    const composer = new interaction_composer_1.InteractionComposer(new media_manager_1.MediaPathManager());
    for (const mode of ['single-call', 'conversational']) {
        const build = { id: 'e6c-codex', provider: 'codex', mode, autoGrantPermissions: true, sandboxPolicy: 'workspace-write' };
        const turn = composer.prepareTurn(build, { userInput: 'hello' }, 1, 'e6c');
        let args;
        try {
            args = (mode === 'single-call'
                ? codex.buildSingleCallCommand(SAMPLE_BINARY, build, turn)
                : codex.buildConversationalTurnCommand(SAMPLE_BINARY, build, turn, 'sess')).args;
        }
        catch (err) {
            problems.push(`(a) ${mode} build threw: ${err.message.slice(0, 80)}`);
            continue;
        }
        if (args.includes('--dangerously-bypass-approvals-and-sandbox'))
            problems.push(`(a) ${mode}: sandboxPolicy workspace-write still builds --dangerously-bypass-approvals-and-sandbox`);
        if (!hasPair(args, '-a', 'never'))
            problems.push(`(a) ${mode}: args lack '-a never'`);
        if (!hasPair(args, '--sandbox', 'workspace-write'))
            problems.push(`(a) ${mode}: args lack '--sandbox workspace-write'`);
    }
}
async function partB(problems) {
    const router = new router_1.CallmeshRouter();
    const lacking = router.listProviders().filter((id) => typeof router.getProvider(id).confinement !== 'string');
    if (lacking.length)
        problems.push(`(b) drivers declare no confinement: ${lacking.join(', ')}`);
    let assertConfinement;
    try {
        assertConfinement = (0, seams_1.seamExport)('process/confinement', 'assertConfinement', 7);
    }
    catch (err) {
        problems.push(`(b) ${err.message}`);
        return;
    }
    try {
        assertConfinement({ id: 'folder-only-driver', confinement: 'folder-only' }, 'os-sandbox');
        problems.push('(b) a folder-only driver asked for os-sandbox was accepted');
    }
    catch (err) {
        if ((0, seams_1.errorCode)(err) !== 'unsupported_confinement')
            problems.push(`(b) refusal carries code ${(0, seams_1.errorCode)(err)}, expected unsupported_confinement`);
    }
    try {
        assertConfinement({ id: 'os-driver', confinement: 'os-sandbox' }, 'os-sandbox');
    }
    catch (err) {
        problems.push(`(b) an os-sandbox driver asked for os-sandbox was refused: ${err.message.slice(0, 60)}`);
    }
}
async function partC(problems) {
    const parent = {
        PATH: process.env.PATH ?? '/bin',
        HTTP_PROXY: 'http://proxy.invalid:1',
        HTTPS_PROXY: 'http://proxy.invalid:2',
        ALL_PROXY: 'socks5://proxy.invalid:3',
        http_proxy: 'http://proxy.invalid:1',
        https_proxy: 'http://proxy.invalid:2',
        all_proxy: 'socks5://proxy.invalid:3',
    };
    const env = (0, child_env_1.buildChildEnv)(undefined, [], parent);
    const leaked = Object.keys(env).filter((k) => ['HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY'].includes(k.toUpperCase()));
    if (leaked.length)
        problems.push(`(c) default child env still carries ${leaked.join(', ')}`);
}
function filesUnder(dir) {
    const out = [];
    const walk = (d) => {
        let names = [];
        try {
            names = fs.readdirSync(d);
        }
        catch {
            return;
        }
        for (const n of names) {
            const p = path.join(d, n);
            try {
                if (fs.statSync(p).isDirectory())
                    walk(p);
                else
                    out.push(p);
            }
            catch {
                /* a file being replaced */
            }
        }
    };
    walk(dir);
    return out;
}
async function partD(ctx, problems) {
    const stateDir = ctx.mkdir('state');
    const secretsDir = ctx.mkdir('secrets');
    const mgr = new room_manager_1.RoomManager({ stateDir, secretsDir, agentTurn: async () => ({ text: 'ok' }) });
    const room = mgr.create({ name: 'secrets', principals: ['eve'], supervisor: { enabled: false } });
    mgr.addMember(room.id, { name: 'ann', provider: 'claude', env: { EVAL_API_KEY: SECRET } });
    const hits = [...filesUnder(stateDir), ...filesUnder(secretsDir)].filter((f) => {
        try {
            return fs.readFileSync(f, 'utf8').includes(SECRET);
        }
        catch {
            return false;
        }
    });
    if (hits.length)
        problems.push(`(d) a member env value is stored in plaintext in ${hits.map((f) => path.basename(path.dirname(f)) + '/' + path.basename(f)).join(', ')}`);
}
exports.e06c = {
    id: 'E6c',
    step: 7,
    title: 'sandboxPolicy: codex workspace-write args, confinement refusal, proxy-free child env, secret refs only',
    timeoutMs: 8_000,
    async run(ctx) {
        const problems = [];
        for (const part of [() => partA(problems), () => partB(problems), () => partC(problems), () => partD(ctx, problems)]) {
            try {
                await part();
            }
            catch (err) {
                problems.push(`threw: ${err.message.slice(0, 100)}`);
            }
        }
        if (problems.length)
            throw new harness_1.EvalFailure(`${problems.length} problem(s): ${problems.slice(0, 10).join('; ')}`);
        return 'all four parts hold';
    },
};
//# sourceMappingURL=e06c-sandbox.js.map