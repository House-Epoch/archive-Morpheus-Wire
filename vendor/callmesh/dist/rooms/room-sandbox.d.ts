export interface MemberSandbox {
    /** Folder the member's CLI should run in. */
    cwd: string;
    /** Sandbox root: `<roomCd>/.room/<member>`. */
    root: string;
    mode: 'worktree' | 'copy';
    /** Copy mode only: names left out of the copy (`['node_modules']`), when the room folder has them. */
    skipped?: string[];
}
export interface SandboxOptions {
    /** Copy mode only: most files a room folder may hold. Default 5000. */
    maxFiles?: number;
    /** Copy mode only: most bytes a room folder may hold. Default 200 MB. */
    maxBytes?: number;
}
export declare function sandboxRoot(roomCd: string, member: string): string;
export declare function prepareMemberSandbox(roomCd: string, member: string, opts?: SandboxOptions): MemberSandbox;
export declare function removeMemberSandbox(roomCd: string, member: string): void;
export interface ArchivedSandbox {
    mode: 'worktree' | 'copy';
    /** Where the folder is now: the archive path when it was moved, the sandbox root when it was left. */
    path: string;
    moved: boolean;
    /** Why it was left in place, when it was. */
    reason?: string;
}
/**
 * Puts a removed member's sandbox away under `<roomCd>/.room/.archive/<member>-<timestamp>/`. Nothing is ever
 * deleted: a worktree is moved with `git worktree move` (so git keeps tracking it), a copy is renamed. A folder that
 * cannot be moved (a file in it is open, the worktree is locked) is left where it is, and the result says so.
 * Returns undefined when the member has no sandbox folder.
 */
export declare function archiveMemberSandbox(roomCd: string, member: string, now?: Date): ArchivedSandbox | undefined;
//# sourceMappingURL=room-sandbox.d.ts.map