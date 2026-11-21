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
export declare const SESSION_MARKER_ENV = "CALLMESH_SESSION";
/** A copy of `env` carrying the engine's marker with the given value. */
export declare function stampSessionMarker(env: Record<string, string> | undefined, marker: string): Record<string, string>;
export declare const CHILD_ENV_ALLOWLIST: {
    /**
     * The engine's own declaration (see SESSION_MARKER_ENV). Inherited so a process the engine started
     * that itself starts engine processes (a job worker) keeps declaring the whole tree. This is the
     * one CALLMESH_* name a child may inherit; engine settings still never cross.
     */
    readonly engine: readonly ["CALLMESH_SESSION"];
    /** Operating-system basics: finding programs, the user's home and profile folders, temp folders, locale, terminal. */
    readonly os: readonly ["PATH", "PATHEXT", "COMSPEC", "SHELL", "SystemRoot", "SystemDrive", "windir", "ProgramData", "ALLUSERSPROFILE", "PUBLIC", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "USERNAME", "USER", "LOGNAME", "USERDOMAIN", "COMPUTERNAME", "TEMP", "TMP", "TMPDIR", "LANG", "LANGUAGE", "TZ", "TERM", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "PROCESSOR_IDENTIFIER", "DBUS_SESSION_BUS_ADDRESS"];
    /** Whole families of OS basics: `LC_*` (locale) and `XDG_*` (per-user config, data, cache and runtime folders). */
    readonly osPrefixes: readonly ["LC_", "XDG_"];
    /**
     * Network certificate basics: private certificate authorities (`NODE_EXTRA_CA_CERTS`, `SSL_CERT_*`) and `NO_PROXY`.
     * Proxy routing variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, any case) are stripped from the default child
     * environment so a parent proxy cannot redirect provider traffic unless given explicitly on the build.
     */
    readonly network: readonly ["NO_PROXY", "no_proxy", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR"];
    /**
     * Each provider's own sign-in and configuration variables. A child gets only the list of the provider it is, so
     * one provider's key is never shown to another provider's CLI. A driver names its list as `inheritEnv` on every
     * process it starts.
     */
    readonly providers: Record<string, readonly string[]>;
};
/** Set on every child so a CLI prints plain, non-interactive output. */
export declare const HEADLESS_ENV: Readonly<Record<string, string>>;
/** The sign-in/config variable names a built-in provider declares (empty for an unknown provider). */
export declare function providerEnvNames(provider: string): readonly string[];
/**
 * The parent variables a child may inherit: the OS and network basics, plus the names in `inheritEnv` (the driver's
 * declared sign-in/config variables). Nothing else from `parent` is copied.
 */
export declare function inheritedParentEnv(inheritEnv?: readonly string[], parent?: NodeJS.ProcessEnv, platform?: NodeJS.Platform): Record<string, string>;
/**
 * The full environment for one child: allowlisted parent variables, then the headless settings, then the keys
 * explicitly given to this member/session/call.
 */
export declare function buildChildEnv(explicit: Record<string, string> | undefined, inheritEnv?: readonly string[], parent?: NodeJS.ProcessEnv, platform?: NodeJS.Platform): Record<string, string>;
//# sourceMappingURL=child-env.d.ts.map