/**
 * The hand-written part of the operating guide: meanings and rules, and nothing else. Everything the code can say for itself
 * (operations, tools, field names and types, enums, defaults, error code lists, protocol versions, the recovery messages)
 * is read from the code in guide.ts when the guide is built. A test fails when an operation, a core tool or an error code
 * exists in the engine and has no entry here.
 *
 * Writing rules: the engine's own words (conversation, member, membership, connector); current state only; a thing the code
 * does not do is said not to exist, and a thing nobody can determine from the code is listed in UNKNOWNS.
 */
export declare const GUIDE_VERSION = 1;
export interface GuideTerm {
    name: string;
    /** Other words for the same term, on any door or in older text */
    aliases?: string[];
    meaning: string;
    /** The correct-use rule: what to do with it, what to read it as */
    use: string;
    /** What it is not (the confusions seen in practice) */
    notThis: string[];
    /** Other terms it is tied to */
    relations: Array<{
        term: string;
        how: string;
    }>;
    /** built: the engine has it and a door takes it; vocabulary: a word the engine does not yet have a field or operation for */
    status: 'built' | 'rules-only' | 'vocabulary-only';
}
export declare const TERMS: GuideTerm[];
export interface OperationNote {
    summary: string;
    /** Error codes this operation can raise beyond the ones every operation can */
    errors?: string[];
    notes?: string[];
}
/** Every registry operation has an entry. A registry operation without one makes the completeness test fail. */
export declare const OPERATION_NOTES: Record<string, OperationNote>;
export interface CoreToolNote {
    /** What the tool does to the world */
    effect: 'reads' | 'changes' | 'runs_agent';
    /** Names on the other doors; each is checked against the code by a test */
    cli: string[];
    http: string[];
    errors: string[];
    /** The input fields that carry a retry key, or empty when none applies */
    retryKeyFields: string[];
    notes?: string[];
}
export declare const CORE_TOOL_NOTES: Record<string, CoreToolNote>;
/** Other tool families served by tools/list. Their tools are not described operation by operation here (see unknowns). */
export declare const OTHER_TOOL_FAMILIES: Array<{
    prefix: string;
    what: string;
}>;
/** Ordered recipes over the operations, for a client that starts with nothing. Every operation named is checked to exist. */
export declare const FLOWS: Array<{
    name: string;
    steps: Array<{
        operation: string;
        note: string;
    }>;
}>;
export type RetryAdvice = 'yes' | 'no' | 'after_change' | 'after_reading' | 'look_first';
export interface ErrorNote {
    meaning: string;
    retry: RetryAdvice;
    /** What to do next: an operation or a plain step */
    next: string;
    /** The HTTP status the engine serves it with, when a code decides it */
    http?: number;
    where: 'operation' | 'auth' | 'room' | 'conversation' | 'lease' | 'server' | 'job' | 'names' | 'receipt';
}
/** Every code the engine can raise or serve. A code found in the engine (its lists, or a scan of its source) with no entry here fails a test. */
export declare const ERROR_NOTES: Record<string, ErrorNote>;
/** Codes that exist in the source only for tests. The guide does not describe them. */
export declare const INTERNAL_ONLY_CODES: string[];
/** Refusals that carry no code: read the message. */
export declare const UNCODED_REFUSALS: string[];
export declare const AGENT_STATE_MEANINGS: Record<string, string>;
export declare const HEALTH_MEANINGS: Record<string, string>;
export declare const JOB_STATE_MEANINGS: Record<string, string>;
export declare const CLOSE_CAUSE_MEANINGS: Record<string, string>;
export declare const STATE_RULES: string[];
export declare const ENVELOPE_RULES: {
    retryKey: {
        purpose: string;
        repeatSameRequest: string;
        repeatDifferentRequest: string;
        repeatAfterUnknownOutcome: string;
        howToLookUp: string;
        notAKey: string[];
        scope: string;
    };
    accessToken: {
        purpose: string;
        notInput: string;
        mintedBy: string;
        webhook: string;
        bridgeApiKey: string;
    };
};
export declare const ACCESS_RULES: {
    talkOnly: string;
    isolated: string;
    declaredIsNotSandbox: string;
    tokenCeiling: string;
    controls: string;
    readOnly: string;
    noBypass: string;
    workspaceWrite: string;
    unknownFields: string;
    receipt: string;
    memberReach: string;
    folders: string;
    claims: string;
};
export declare const SELECTION_FACTS: {
    doorsThatApplyTheRules: string[];
    effortOnDoors: string;
    weightOnDoors: string;
    modelOnDoors: string;
    rulesModule: string;
    difference: string;
    rules: string[];
};
export interface StartupNote {
    id: string;
    when: string;
    whatToDo: string;
}
export declare const STARTUP_NOTES: StartupNote[];
export declare const PROTOCOL_FACTS: {
    transports: string[];
    offers: string;
    toolErrors: string;
    protocolErrors: string;
    notSupported: string;
    structuredContent: string;
};
export declare const UNKNOWNS: Array<{
    about: string;
    what: string;
}>;
export declare const ENGINE_PURPOSE = "Callmesh runs agent command-line tools (claude, codex, agy, grok, kimi, muse and extensions) on your behalf: single calls, retained conversations, background jobs and rooms where several agents and people talk and work together. This guide is the engine's own description of its words, operations, limits and recovery, served the same on every door.";
export declare const HOW_TO_USE: string[];
export declare const SECTION_SUMMARIES: Record<string, string>;
export declare const PERMISSION_MEANINGS: Record<string, string>;
export declare const ERROR_SHAPES: {
    command: string;
    http: string;
    mcp: string;
    library: string;
    rule: string;
};
export declare const FRAME: {
    vocabularyNote: string;
    doors: {
        command: string;
        http: string;
        mcp: string;
        webhook: string;
        library: string;
        sameEverywhere: string;
    };
    corePermission: string;
    providerField: string;
    roomRetryKey: {
        http: string;
        command: string;
    };
    lookupInput: string;
    retryKeyFields: {
        mcpNote: string;
        http: {
            rooms: string[];
            call: string[];
        };
        command: {
            rooms: string;
            roomPost: string;
            call: string[];
        };
        library: string;
    };
    tokenFields: {
        command: string;
        http: string;
        environment: string;
    };
    tokenClaims: string[];
    permissionsNote: string;
    agentStateParts: string[];
    recoveryWhat: string;
    recoveryNote: string;
    conversationState: string;
    retryMeaning: {
        yes: string;
        after_change: string;
        after_reading: string;
        look_first: string;
        no: string;
    };
    memberSandboxField: string;
    startupExit: string;
    unknownVersion: (newest: string) => string;
    discovery: {
        mcp: string;
        http: string;
        command: string;
    };
};
export declare const LIMIT_NOTES: Record<string, {
    meaning: string;
    change: Record<string, string>;
}>;
//# sourceMappingURL=guide-data.d.ts.map