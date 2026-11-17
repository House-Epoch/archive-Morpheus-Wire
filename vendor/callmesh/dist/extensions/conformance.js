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
exports.PROVIDER_ID_PATTERN = void 0;
exports.staticContractProblems = staticContractProblems;
exports.checkExtension = checkExtension;
exports.formatConformanceReport = formatConformanceReport;
const fs = __importStar(require("fs"));
const os = __importStar(require("os"));
const path = __importStar(require("path"));
const interaction_composer_1 = require("../core/interaction-composer");
const media_manager_1 = require("../media/media-manager");
const driver_schema_1 = require("../providers/driver-schema");
Object.defineProperty(exports, "PROVIDER_ID_PATTERN", { enumerable: true, get: function () { return driver_schema_1.PROVIDER_ID_PATTERN; } });
/**
 * Lists everything wrong with a driver object against the versioned driver schema (src/providers/driver-schema.ts).
 * An empty list means it has every `CliProviderDriver` member with the right type, a valid provider id, a display
 * name, correctly typed capability fields and no unknown data field. Never starts a process.
 */
function staticContractProblems(driver) {
    return (0, driver_schema_1.driverContractProblems)(driver);
}
const SYSTEM_MARKER = 'CONFORMANCE-SYSTEM-MARKER';
const PROMPT_MARKER = 'CONFORMANCE-PROMPT-MARKER';
const FOLLOWUP_MARKER = 'CONFORMANCE-FOLLOWUP-MARKER';
const SAMPLE_BINARY = process.platform === 'win32' ? 'C:\\conformance\\bin\\tool.exe' : '/conformance/bin/tool';
const SAMPLE_SESSION_ID = 'conformance-session-id';
function haystack(cmd) {
    return [...cmd.args, cmd.stdinText ?? '', ...Object.values(cmd.env ?? {})].join('\n');
}
function inInput(cmd, marker) {
    return cmd.args.some((a) => typeof a === 'string' && a.includes(marker)) || (cmd.stdinText ?? '').includes(marker);
}
function shape(cmd, what) {
    const c = cmd;
    if (!c || typeof c !== 'object')
        throw new Error(`${what} did not return an object`);
    if (typeof c.executable !== 'string' || !c.executable)
        throw new Error(`${what}: 'executable' must be a non-empty string`);
    if (!Array.isArray(c.args) || c.args.some((a) => typeof a !== 'string'))
        throw new Error(`${what}: 'args' must be a string[]`);
    if (typeof c.cwd !== 'string' || !c.cwd)
        throw new Error(`${what}: 'cwd' must be a non-empty string`);
    if (c.stdinText !== undefined && typeof c.stdinText !== 'string')
        throw new Error(`${what}: 'stdinText' must be a string when present`);
    return c;
}
function shellWrapProblem(cmd) {
    for (let i = 0; i < cmd.args.length - 1; i++) {
        const a = cmd.args[i];
        if ((a === '-c' || a === '/c') && cmd.args[i + 1].includes(PROMPT_MARKER)) {
            return `args[${i}] is '${a}' directly followed by an argument holding the prompt: the prompt is being run through a shell`;
        }
    }
    return undefined;
}
function message(e) {
    return e instanceof Error ? e.message : String(e);
}
/**
 * Runs the uniform conformance bar against one registered driver. Static checks never start a process. Live checks
 * (`opts.live`) start the real command-line tool.
 */
async function checkExtension(router, id, opts = {}) {
    const checks = [];
    const live = !!opts.live;
    const push = (key, title, status, detail) => {
        checks.push({ key, title, status, detail });
    };
    const finish = () => ({ id, passed: !checks.some((c) => c.status === 'fail'), live, checks });
    const STATIC = [
        ['contract', 'driver has every CliProviderDriver member'],
        ['id-format', 'provider id is lower-case letters, digits and dashes'],
        ['single-command', 'one-off command has executable, args, cwd and carries the prompt'],
        ['single-system', 'one-off call carries the system instruction'],
        ['turn1-system', 'conversation turn 1 carries the system instruction'],
        ['turn2-no-system', 'conversation turn 2 does not resend the system instruction'],
        ['turn2-prompt', 'conversation turn 2 carries its own prompt'],
        ['no-shell-strings', 'prompt is never handed to a shell'],
    ];
    // 1. registered
    let driver;
    try {
        driver = router.getProvider(id);
        push('registered', 'driver is registered on the router', 'pass', `registered as '${id}' (${router.listProviders().length} providers on this router)`);
    }
    catch (e) {
        push('registered', 'driver is registered on the router', 'fail', message(e));
        for (const [key, title] of STATIC)
            push(key, title, 'skip', 'driver is not registered');
        return finish();
    }
    // 2. contract
    const problems = staticContractProblems(driver);
    if (problems.length) {
        push('contract', STATIC[0][1], 'fail', problems.join('; '));
    }
    else {
        push('contract', STATIC[0][1], 'pass', 'every member present with the right type');
    }
    // 3. id format
    if (driver_schema_1.PROVIDER_ID_PATTERN.test(id))
        push('id-format', STATIC[1][1], 'pass', `'${id}' matches ${driver_schema_1.PROVIDER_ID_PATTERN}`);
    else
        push('id-format', STATIC[1][1], 'fail', `'${id}' does not match ${driver_schema_1.PROVIDER_ID_PATTERN}`);
    // 4-9. command shape checks
    if (problems.length) {
        for (const [key, title] of STATIC.slice(2))
            push(key, title, 'skip', 'contract check failed');
    }
    else {
        const d = driver;
        const singleBuild = {
            id: `conformance-${id}`,
            provider: id,
            mode: 'single-call',
            systemInstruction: SYSTEM_MARKER,
            autoGrantPermissions: true,
        };
        const convBuild = { ...singleBuild, mode: 'conversational' };
        let singleTurn;
        let turn1;
        let turn2;
        let prepareError;
        try {
            const composer = new interaction_composer_1.InteractionComposer(new media_manager_1.MediaPathManager());
            singleTurn = composer.prepareTurn(singleBuild, { userInput: PROMPT_MARKER }, 1, 'conformance');
            turn1 = composer.prepareTurn(convBuild, { userInput: PROMPT_MARKER }, 1, 'conformance');
            turn2 = composer.prepareTurn(convBuild, { userInput: FOLLOWUP_MARKER }, 2, 'conformance');
        }
        catch (e) {
            prepareError = `could not prepare the sample turns: ${message(e)}`;
        }
        const build = (fn) => {
            try {
                return { ok: true, value: fn() };
            }
            catch (e) {
                return { ok: false, error: message(e) };
            }
        };
        const single = prepareError
            ? { ok: false, error: prepareError }
            : build(() => shape(d.buildSingleCallCommand(SAMPLE_BINARY, singleBuild, singleTurn), 'buildSingleCallCommand'));
        const c1 = prepareError
            ? { ok: false, error: prepareError }
            : build(() => shape(d.buildConversationalTurnCommand(SAMPLE_BINARY, convBuild, turn1, SAMPLE_SESSION_ID), 'buildConversationalTurnCommand (turn 1)'));
        const c2 = prepareError
            ? { ok: false, error: prepareError }
            : build(() => shape(d.buildConversationalTurnCommand(SAMPLE_BINARY, convBuild, turn2, SAMPLE_SESSION_ID), 'buildConversationalTurnCommand (turn 2)'));
        const verdict = (key, title, cmd, test, passDetail) => {
            if (!cmd.ok)
                return push(key, title, 'fail', cmd.error);
            const bad = test(cmd.value);
            if (bad)
                push(key, title, 'fail', bad);
            else
                push(key, title, 'pass', passDetail);
        };
        verdict('single-command', STATIC[2][1], single, (c) => (inInput(c, PROMPT_MARKER) ? undefined : 'the prompt appears in neither args nor stdinText'), 'executable, args and cwd present; prompt carried');
        verdict('single-system', STATIC[3][1], single, (c) => (inInput(c, SYSTEM_MARKER) ? undefined : 'the system instruction appears in neither args nor stdinText of the one-off call'), 'system instruction carried on the one-off call');
        verdict('turn1-system', STATIC[4][1], c1, (c) => (inInput(c, SYSTEM_MARKER) ? undefined : 'the system instruction appears in neither args nor stdinText of turn 1'), 'system instruction carried once, on turn 1');
        verdict('turn2-no-system', STATIC[5][1], c2, (c) => haystack(c).includes(SYSTEM_MARKER)
            ? 'the system instruction is sent again on turn 2 (the session must carry it from turn 1)'
            : undefined, 'turn 2 leaves the system instruction to the session');
        verdict('turn2-prompt', STATIC[6][1], c2, (c) => (inInput(c, FOLLOWUP_MARKER) ? undefined : 'turn 2 does not carry its own prompt in args or stdinText'), 'turn 2 carries its own prompt');
        const wraps = [
            ['one-off', single],
            ['turn 1', c1],
            ['turn 2', c2],
        ];
        const shellProblems = [];
        for (const [label, cmd] of wraps) {
            if (!cmd.ok) {
                shellProblems.push(`${label}: ${cmd.error}`);
                continue;
            }
            const p = shellWrapProblem(cmd.value);
            if (p)
                shellProblems.push(`${label}: ${p}`);
        }
        if (shellProblems.length)
            push('no-shell-strings', STATIC[7][1], 'fail', shellProblems.join('; '));
        else
            push('no-shell-strings', STATIC[7][1], 'pass', 'no -c or /c argument is followed by the prompt');
    }
    if (!live)
        return finish();
    // ---------- live checks: each starts real processes ----------
    const d = driver;
    const timeoutMs = opts.timeoutMs ?? 180_000;
    let ownedDir;
    let cd = opts.cd;
    if (!cd) {
        ownedDir = fs.mkdtempSync(path.join(os.tmpdir(), `callmesh-conformance-${id}-`));
        cd = ownedDir;
    }
    const LIVE_TITLES = {
        discover: 'the real tool is found, with a binary path and version',
        auth: 'the sign-in check says signed in',
        models: 'the tool reports its own models',
        'one-shot': 'a real one-off call answers exactly ROUTE-OK and the process is killed',
        conversation: 'a real two-turn conversation remembers a word',
        'auth-truth': 'the sign-in check agrees with what a real call does',
    };
    try {
        // discover
        let binaryPath;
        let discoverOk = false;
        try {
            const found = await d.discover();
            if (found.installed && found.binaryPath && found.version) {
                discoverOk = true;
                binaryPath = found.binaryPath;
                push('discover', LIVE_TITLES.discover, 'pass', `${found.binaryPath} (${found.version})`);
            }
            else {
                push('discover', LIVE_TITLES.discover, 'fail', found.installed
                    ? `installed but ${found.binaryPath ? 'no version was reported (check versionArgs)' : 'no binary path was reported'}`
                    : `not installed (searched ${found.searchedPaths?.length ?? 0} places); run \`callmesh install ${id}\` or install the tool by hand`);
            }
        }
        catch (e) {
            push('discover', LIVE_TITLES.discover, 'fail', `discover() threw: ${message(e)}`);
        }
        if (!discoverOk) {
            for (const key of ['auth', 'models', 'one-shot', 'conversation', 'auth-truth']) {
                push(key, LIVE_TITLES[key], 'skip', 'skipped: discover failed');
            }
            return finish();
        }
        // auth
        let authOk = false;
        try {
            const a = await d.checkAuth(binaryPath);
            authOk = !!a.authenticated;
            if (authOk)
                push('auth', LIVE_TITLES.auth, 'pass', String(a.detail ?? '').trim().slice(0, 200) || 'signed in');
            else
                push('auth', LIVE_TITLES.auth, 'fail', `${String(a.detail ?? '').trim().slice(0, 200)} - run \`callmesh login ${id}\``.trim());
        }
        catch (e) {
            push('auth', LIVE_TITLES.auth, 'fail', `checkAuth() threw: ${message(e)} - run \`callmesh login ${id}\``);
        }
        // models
        if (typeof d.listModels !== 'function') {
            push('models', LIVE_TITLES.models, 'skip', 'this driver does not report its models');
        }
        else {
            try {
                const list = await d.listModels(binaryPath);
                if (list && Array.isArray(list.models) && list.models.length > 0) {
                    push('models', LIVE_TITLES.models, 'pass', `${list.models.length} model${list.models.length === 1 ? '' : 's'} from ${list.source}`);
                }
                else {
                    push('models', LIVE_TITLES.models, 'fail', 'listModels() returned no models');
                }
            }
            catch (e) {
                push('models', LIVE_TITLES.models, 'fail', `listModels() threw: ${message(e)}`);
            }
        }
        let callState = 'other-failure';
        let oneShotDetail = '';
        let oneShotPassed = false;
        try {
            const result = await router.call({ id: `conformance-${id}`, provider: id, mode: 'single-call', cd, timeoutMs }, 'Reply with exactly: ROUTE-OK');
            if (result.status === 'needs_auth') {
                callState = 'needs_auth';
                oneShotDetail = `the call reported needs_auth: ${result.error?.message ?? ''}`.trim();
            }
            else if (result.status !== 'ok') {
                oneShotDetail = `the call reported ${result.status ?? 'no status'}: ${result.error?.message ?? ''}`.trim();
            }
            else if (result.text.trim() !== 'ROUTE-OK') {
                oneShotDetail = `answer extraction returned ${JSON.stringify(result.text.slice(0, 160))} instead of exactly "ROUTE-OK" (the answer, and nothing else)`;
            }
            else if (result.processKilled !== true) {
                oneShotDetail = 'the answer was right but processKilled is not true (the process tree must be killed after the call)';
            }
            else {
                oneShotPassed = true;
                callState = 'ok';
                oneShotDetail = `answered "ROUTE-OK" in ${result.durationMs} ms; process killed`;
            }
        }
        catch (e) {
            oneShotDetail = `router.call threw: ${message(e)}`;
        }
        push('one-shot', LIVE_TITLES['one-shot'], oneShotPassed ? 'pass' : 'fail', oneShotDetail);
        // conversation
        if (!oneShotPassed) {
            push('conversation', LIVE_TITLES.conversation, 'skip', 'skipped: one-shot failed');
        }
        else {
            let detail = '';
            let ok = false;
            let session;
            try {
                session = await router.openSession({ id: `conformance-${id}-chat`, provider: id, mode: 'conversational', cd, timeoutMs }, { cd });
                const first = await session.send('Remember the word PELICAN. Reply with exactly: stored');
                if (first.status !== 'ok') {
                    detail = `turn 1 reported ${first.status ?? 'no status'}: ${first.error?.message ?? ''}`.trim();
                }
                else {
                    const second = await session.send('What word did I ask you to remember? Reply with that one word only.');
                    if (second.status !== 'ok')
                        detail = `turn 2 reported ${second.status ?? 'no status'}: ${second.error?.message ?? ''}`.trim();
                    else if (!/pelican/i.test(second.text))
                        detail = `turn 2 answered ${JSON.stringify(second.text.slice(0, 160))}; it should contain PELICAN (the session did not carry turn 1)`;
                    else if (session.getTurnCount() !== 2)
                        detail = `getTurnCount() is ${session.getTurnCount()}, expected 2`;
                    else {
                        ok = true;
                        detail = 'turn 2 answered PELICAN; 2 turns counted';
                    }
                }
            }
            catch (e) {
                detail = `session threw: ${message(e)}`;
            }
            finally {
                if (session) {
                    try {
                        if (!(await router.closeSession(session.sessionId)))
                            await session.close();
                    }
                    catch {
                        /* closing must not hide the result */
                    }
                }
            }
            push('conversation', LIVE_TITLES.conversation, ok ? 'pass' : 'fail', detail);
        }
        // auth-truth
        if (callState === 'other-failure') {
            push('auth-truth', LIVE_TITLES['auth-truth'], 'skip', 'skipped: the one-off call failed for a reason other than sign-in');
        }
        else if (authOk && callState === 'ok') {
            push('auth-truth', LIVE_TITLES['auth-truth'], 'pass', 'the sign-in check and the real call agree: signed in');
        }
        else if (authOk && callState === 'needs_auth') {
            push('auth-truth', LIVE_TITLES['auth-truth'], 'fail', 'checkAuth() said signed in but the real call reported needs_auth: the check reads something a real call does not (use the command a real call depends on), then run `callmesh login ' + id + '`');
        }
        else if (!authOk && callState === 'ok') {
            push('auth-truth', LIVE_TITLES['auth-truth'], 'fail', 'checkAuth() said not signed in but the real call worked: the check is too strict or reads the wrong place');
        }
        else {
            push('auth-truth', LIVE_TITLES['auth-truth'], 'fail', `both the sign-in check and the real call say not signed in: run \`callmesh login ${id}\` and check again`);
        }
    }
    finally {
        if (ownedDir) {
            try {
                fs.rmSync(ownedDir, { recursive: true, force: true });
            }
            catch {
                /* temp directory cleanup is best effort */
            }
        }
    }
    return finish();
}
/** One line per check: PASS/FAIL/SKIP, key, title and detail; then one result line. */
function formatConformanceReport(report) {
    const lines = report.checks.map((c) => `${c.status.toUpperCase().padEnd(4)}  ${c.key}  ${c.title} - ${c.detail}`);
    lines.push(`RESULT  ${report.id}: ${report.passed ? 'PASSED' : 'FAILED'}${report.live ? '' : ' (static checks only; add --live to start the real tool)'}`);
    return lines.join('\n');
}
//# sourceMappingURL=conformance.js.map