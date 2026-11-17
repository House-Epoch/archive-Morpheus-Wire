"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.HEADLESS_ENV = exports.CHILD_ENV_ALLOWLIST = exports.SESSION_MARKER_ENV = void 0;
exports.stampSessionMarker = stampSessionMarker;
exports.providerEnvNames = providerEnvNames;
exports.inheritedParentEnv = inheritedParentEnv;
exports.buildChildEnv = buildChildEnv;
const legacy_name_1 = require("../migration/legacy-name");
const secret_refs_1 = require("./secret-refs");
/**
 * The environment a provider CLI is started with.
 *
 * A child never inherits the engine's own environment. It gets, in this order (later wins):
 *   1. the parent variables named in `CHILD_ENV_ALLOWLIST` (OS basics, network basics, and the sign-in/config
 *      variables of the ONE provider being started),
 *   2. the fixed headless settings (`HEADLESS_ENV`),
 *   3. the keys explicitly given to that member/session/call (`build.env`, a room member's `env`).
 *
 * Everything else in the parent (other providers' keys, CALLMESH_* settings, tokens of unrelated tools) stays out.
 * The only escape hatch is (3): to hand a child one more variable, give it explicitly on the build or session.
 */
/**
 * THE allowlist of parent environment variables a child may inherit. Extend it only with a name an operating system
 * or a provider CLI needs to run at all, and say why next to it.
 *
 * Names are matched case-insensitively on Windows (where `Path` and `PATH` are the same variable) and exactly
 * elsewhere.
 */
/**
 * The one marker the engine stamps on every process it starts for a room member, a job or a call:
 * `CALLMESH_SESSION=<room-or-job id>:<member>`. It means only "this process was started by Callmesh";
 * the engine reads nothing back from it and names nothing belonging to any other system.
 */
exports.SESSION_MARKER_ENV = 'CALLMESH_SESSION';
/** A copy of `env` carrying the engine's marker with the given value. */
function stampSessionMarker(env, marker) {
    return { ...(env ?? {}), [exports.SESSION_MARKER_ENV]: marker };
}
exports.CHILD_ENV_ALLOWLIST = {
    /**
     * The engine's own declaration (see SESSION_MARKER_ENV). Inherited so a process the engine started
     * that itself starts engine processes (a job worker) keeps declaring the whole tree. This is the
     * one CALLMESH_* name a child may inherit; engine settings still never cross.
     */
    engine: [exports.SESSION_MARKER_ENV],
    /** Operating-system basics: finding programs, the user's home and profile folders, temp folders, locale, terminal. */
    os: [
        // finding and starting programs
        'PATH', 'PATHEXT', 'COMSPEC', 'SHELL',
        // Windows system folders (many programs fail to start without SystemRoot)
        'SystemRoot', 'SystemDrive', 'windir', 'ProgramData', 'ALLUSERSPROFILE', 'PUBLIC',
        'ProgramFiles', 'ProgramFiles(x86)', 'ProgramW6432',
        'CommonProgramFiles', 'CommonProgramFiles(x86)', 'CommonProgramW6432',
        // who is running and where their files are: every CLI keeps its own sign-in under the home/profile folder
        'HOME', 'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH', 'APPDATA', 'LOCALAPPDATA',
        'USERNAME', 'USER', 'LOGNAME', 'USERDOMAIN', 'COMPUTERNAME',
        // temp folders
        'TEMP', 'TMP', 'TMPDIR',
        // locale, time zone, terminal
        'LANG', 'LANGUAGE', 'TZ', 'TERM',
        // machine facts tools read to pick a build or a worker count
        'OS', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE', 'PROCESSOR_ARCHITEW6432', 'PROCESSOR_IDENTIFIER',
        // Linux desktop session bus: where a CLI's sign-in is read from when it is kept in the system keyring
        'DBUS_SESSION_BUS_ADDRESS',
    ],
    /** Whole families of OS basics: `LC_*` (locale) and `XDG_*` (per-user config, data, cache and runtime folders). */
    osPrefixes: ['LC_', 'XDG_'],
    /**
     * Network certificate basics: private certificate authorities (`NODE_EXTRA_CA_CERTS`, `SSL_CERT_*`) and `NO_PROXY`.
     * Proxy routing variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, any case) are stripped from the default child
     * environment so a parent proxy cannot redirect provider traffic unless given explicitly on the build.
     */
    network: [
        'NO_PROXY', 'no_proxy',
        'NODE_EXTRA_CA_CERTS', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
    ],
    /**
     * Each provider's own sign-in and configuration variables. A child gets only the list of the provider it is, so
     * one provider's key is never shown to another provider's CLI. A driver names its list as `inheritEnv` on every
     * process it starts.
     */
    providers: {
        // config folder; sign-in token / key and endpoint; where Git Bash is on Windows (Claude Code needs it to start)
        claude: ['CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_GIT_BASH_PATH'],
        // config and sign-in folder; key and endpoint
        codex: ['CODEX_HOME', 'CODEX_API_KEY', 'OPENAI_API_KEY', 'OPENAI_BASE_URL', 'CODEX_PERMISSION_PROFILE', 'CODEX_SANDBOX_NETWORK_DISABLED', 'CODEX_TASK_WORKSPACE_VERIFYING_IDENTITY'],
        // Antigravity signs in through its own stored browser session; a Gemini key is its documented alternative
        agy: ['GEMINI_API_KEY', 'GOOGLE_API_KEY'],
        grok: ['XAI_API_KEY', 'GROK_API_KEY'],
        // share folder (config and sign-in); key and endpoint
        kimi: ['KIMI_CODE_HOME', 'KIMI_SHARE_DIR', 'KIMI_API_KEY', 'KIMI_BASE_URL'],
        // `META_API_KEY` takes priority over the stored sign-in when set (muse/SURVEY.md, Sign-in)
        muse: ['META_API_KEY'],
    },
};
/** Set on every child so a CLI prints plain, non-interactive output. */
exports.HEADLESS_ENV = {
    NO_COLOR: '1',
    FORCE_COLOR: '0',
    CI: '1',
    TERM: 'dumb',
};
/** The sign-in/config variable names a built-in provider declares (empty for an unknown provider). */
function providerEnvNames(provider) {
    return exports.CHILD_ENV_ALLOWLIST.providers[provider] ?? [];
}
/**
 * The parent variables a child may inherit: the OS and network basics, plus the names in `inheritEnv` (the driver's
 * declared sign-in/config variables). Nothing else from `parent` is copied.
 */
function inheritedParentEnv(inheritEnv = [], parent = process.env, platform = process.platform) {
    const fold = (name) => (platform === 'win32' ? name.toUpperCase() : name);
    const allowed = new Set([...exports.CHILD_ENV_ALLOWLIST.engine, ...exports.CHILD_ENV_ALLOWLIST.os, ...exports.CHILD_ENV_ALLOWLIST.network, ...inheritEnv].map(fold));
    const prefixes = exports.CHILD_ENV_ALLOWLIST.osPrefixes.map(fold);
    const out = {};
    for (const [name, value] of Object.entries(parent)) {
        if (value === undefined)
            continue;
        const key = fold(name);
        if (allowed.has(key) || prefixes.some((p) => key.startsWith(p)))
            out[name] = value;
    }
    return out;
}
/**
 * The full environment for one child: allowlisted parent variables, then the headless settings, then the keys
 * explicitly given to this member/session/call.
 */
function buildChildEnv(explicit, inheritEnv = [], parent = process.env, platform = process.platform) {
    const env = { ...inheritedParentEnv(inheritEnv, parent, platform), ...exports.HEADLESS_ENV };
    for (const [name, value] of Object.entries(explicit ?? {})) {
        if (value === undefined || value === null)
            continue;
        // on Windows an explicit `PATH` replaces an inherited `Path` instead of standing beside it
        if (platform === 'win32') {
            for (const existing of Object.keys(env)) {
                if (existing !== name && existing.toUpperCase() === name.toUpperCase())
                    delete env[existing];
            }
        }
        const strVal = String(value);
        env[name] = (0, secret_refs_1.isSecretRef)(strVal) ? ((0, secret_refs_1.resolveSecretRef)(strVal, parent) ?? '') : strVal;
    }
    // a child never carries a variable of the old prefix, inherited or given: the engine does not read it, and a child that is
    // itself an engine process would refuse to run on it
    return (0, legacy_name_1.withoutFormerVariables)(env);
}
//# sourceMappingURL=child-env.js.map