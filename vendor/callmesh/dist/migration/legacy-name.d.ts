/** The former spellings. */
export declare const LEGACY: {
    readonly envPrefix: "CLI_ROUTE_";
    readonly stateFolder: ".cli-route";
    /** The start of a room ledger's first hash, for a room written without a genesis record */
    readonly roomHashDomain: "cli-route-room:";
    /** The start of a room ledger's first hash, for a room written with a version 3 genesis record */
    readonly roomHashDomainV3: "cli-route-room-v3:";
};
/** Written inside the new state folder after a move: where it came from, when and how. */
export declare const MOVE_MARKER_FILE = "moved-from-former-name.json";
/**
 * One line for every variable set under the old prefix whose new-prefix twin is not set: the old variable, and the exact new name
 * to set. The value is never read into the line. A variable whose twin is set is ignored without comment: the new one is used.
 */
export declare function oldVariableProblems(env?: NodeJS.ProcessEnv): string[];
/**
 * A setting under the old name must never be dropped silently (an old API key or token dropped would leave a server open with
 * nobody having decided that). Before anything starts, a process with such a variable prints the lines and exits non-zero.
 */
export declare function refuseOldVariables(env?: NodeJS.ProcessEnv, write?: (line: string) => void, exit?: (code: number) => void): void;
/** The same check for a library caller that starts something: throws one error naming every variable, with no values. */
export declare function assertNoOldVariables(env?: NodeJS.ProcessEnv): void;
/** An environment without any variable of the old prefix: what an engine-started child is handed, so a leftover never reaches it. */
export declare function withoutFormerVariables<T extends Record<string, string | undefined>>(env: T): T;
export interface StateMoveResult {
    action: 'none' | 'explicit_state_dir' | 'moved' | 'copied' | 'already_moved';
    from?: string;
    to?: string;
    line?: string;
}
/** Written first in the destination of a copy: the move has begun and is not finished. A folder carrying only this is not trusted. */
export declare const MOVE_IN_PROGRESS_FILE = "move-in-progress.json";
/**
 * The text printed when both state folders exist and the new one carries no record of having been moved from the old one. The
 * engine never chooses between two folders and never merges them: which one holds the real keys and grants is the operator's call.
 */
export declare function stateConflictMessage(to: string, from: string): string;
/**
 * The saved state, on start, when no explicit state folder is set:
 *  - only the old folder exists: move it. Rename it when the system allows; otherwise write a "move in progress" marker in the
 *    destination first, copy, verify every file byte for byte (a lost or altered key or enforcement marker is a failed move: the
 *    destination is removed, the source kept and the process refuses to start), mark the copy verified, rename the source to a
 *    tombstone name, write the final marker, and remove the tombstone last;
 *  - both exist and the new one carries the final marker: the move finished; use the new folder, say the old one can be deleted;
 *  - both exist and the new one carries only the "in progress" marker: a copy marked verified is the trusted one and is never
 *    deleted (what is left of the source goes and the move is finished); an unverified one is redone, but only from a source whose
 *    files and sizes still match the list the marker recorded when the copy began, otherwise the process refuses and names what is missing;
 *  - both exist and the new one carries no marker: refuse (throws). Never chosen for the operator, never merged.
 * An explicit CALLMESH_STATE_DIR is used as given and none of this runs.
 */
export declare function migrateLegacyState(opts?: {
    home?: string;
    env?: NodeJS.ProcessEnv;
    write?: (line: string) => void;
    now?: () => Date;
}): StateMoveResult;
/**
 * A saved record as the engine reads it back: a key under the old variable prefix becomes the new one, and a path that goes
 * through the old state folder goes through the new one. Everything else is left as it is. Run on load, it is safe to repeat.
 */
export declare function convertLegacyRecord<T>(value: T): T;
//# sourceMappingURL=legacy-name.d.ts.map