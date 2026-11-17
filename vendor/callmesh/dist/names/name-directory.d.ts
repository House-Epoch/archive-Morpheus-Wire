import { SelectionRequest } from '../selection/resolve';
export interface NameEntry {
    /** The persona name, lower-case. 'all', 'everyone' and 'room' are reserved. */
    alias: string;
    /** agent = a provider callmesh runs; external = a person, app or cloud agent */
    kind: 'agent' | 'external';
    provider?: string;
    /** An exact model, as the program names it. Not together with weight. */
    model?: string;
    /** The family a weight is chosen in (optional: a connector with one family uses it) */
    family?: string;
    /** light, medium or heavy */
    weight?: string;
    /** low, normal or high */
    effort?: string;
    /** The program's own level name, when a name wants exactly that level. Not together with effort. */
    nativeEffort?: string;
    /** 1 on a record written under the selection contract. A record without it holds the program's own level in `effort`; reading it gives that level as nativeEffort, and writing it back keeps that meaning. */
    selectionContract?: 1;
    designation?: string;
    /** Persona / standing instruction text given to the model */
    persona?: string;
    /** true = may use its tools in a room; default false (talk-only) */
    tools?: boolean;
    /** undefined = isolated (the default); false = run with the tool's own setup (its instruction file, hooks, skills) */
    isolated?: boolean;
    /** Extra environment variables for the tool's process. Values go to the child process only. */
    env?: Record<string, string>;
    createdAt: string;
    updatedAt: string;
}
export type NameInput = Omit<NameEntry, 'createdAt' | 'updatedAt' | 'kind'> & {
    kind?: 'agent' | 'external';
};
export interface RoomMemberSpec {
    name: string;
    kind: 'agent' | 'external';
    provider?: string;
    /** The saved selection words, lowest layer when the member is added: explicit words given with it win, field by field */
    savedSelection?: SelectionRequest;
    designation?: string;
    systemInstruction?: string;
    toolless?: boolean;
    isolated?: boolean;
    env?: Record<string, string>;
}
export declare const NAME_PATTERN: RegExp;
/** The selection words a saved name holds, as the lowest layer of a resolution. */
export declare function selectionLayer(e: NameEntry): SelectionRequest;
export declare class NameDirectory {
    private readonly file;
    private readonly knownProviders?;
    constructor(opts?: {
        stateDir?: string;
        knownProviders?: () => string[];
    });
    /** Changes made by set/remove/setSelf that have not been written yet, keyed by the data they produced. */
    private readonly pending;
    /** The names file text as it is on disk right now, or undefined when there is no file. */
    private readRaw;
    private parse;
    private load;
    /**
     * Read, change, write. The change is remembered together with the file text it started from, so
     * save() can tell when another writer got in between and redo the change on top of their version.
     */
    private mutate;
    /**
     * Holds the names file for one writer at a time, across processes. Returns the release function.
     * A lock whose process is gone, or that is older than LOCK_STALE_MS, is taken over.
     */
    private acquireLock;
    private save;
    private writeFile;
    set(input: NameInput): NameEntry;
    get(alias: string): NameEntry | undefined;
    list(): NameEntry[];
    remove(alias: string): boolean;
    getSelf(): string | undefined;
    setSelf(alias: string | undefined): void;
    channelIdentity(): string | undefined;
    resolveSender(explicit?: string): {
        from: string;
        source: 'channel' | 'explicit' | 'self';
    };
    toRoomMember(alias: string): RoomMemberSpec;
}
//# sourceMappingURL=name-directory.d.ts.map