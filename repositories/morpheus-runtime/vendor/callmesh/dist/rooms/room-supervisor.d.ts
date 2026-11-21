import { ProgressEvent } from './room-progress';
/**
 * The room supervisor: a thin harness that watches each running member's progress and its budget, asks a model
 * whether the member is getting somewhere, and returns a fixed verdict the engine applies. The model is supplied by
 * the host as a `SupervisorAsk`; the engine owns the verdict contract (`parseVerdict`, `VERDICT_SCHEMA`,
 * `SUPERVISOR_SYSTEM`, `supervisorPrompt`), the spiral check (`detectSpiral`) and the quiet rule
 * (`hasWorkLines`, `QUIET_REASON`). It never edits room messages; every verdict it gives is itself a progress
 * event of kind "supervisor".
 */
export interface MemberCaps {
    turns: number;
    tries: number;
    minutes: number;
}
export interface MemberUsage {
    /** Turns this member has taken in the room */
    turns: number;
    /** Turns that failed (no answer, error, cancelled) */
    tries: number;
}
export declare const DEFAULT_CAPS: MemberCaps;
/** The most any cap can be raised to, by mentions or by the supervisor */
export declare const DEFAULT_MAX_CAPS: MemberCaps;
export interface Budget {
    turnsUsed: number;
    turnsCap: number;
    triesUsed: number;
    triesCap: number;
    minutesUsed: number;
    minutesCap: number;
}
export type Verdict = 'continue' | 'tighten' | 'extend' | 'kill';
export interface SupervisorVerdict {
    member: string;
    verdict: Verdict;
    /** At most 120 characters */
    reason: string;
    new_caps?: {
        turns?: number;
        tries?: number;
    };
}
export interface SupervisorRequest {
    member: string;
    lines: string[];
    budget: Budget;
}
/** Asks the model. Returns its answer (JSON text or an object); the harness validates it. */
export type SupervisorAsk = (req: SupervisorRequest) => Promise<unknown>;
/** Parses caps written as "turns=8,tries=2,minutes=30". Unknown keys are refused. */
export declare function parseCaps(spec: string | undefined): Partial<MemberCaps> | undefined;
export declare function clampCaps(caps: Partial<MemberCaps>, max?: MemberCaps): MemberCaps;
/** Validates the model's answer into the fixed shape. Anything unreadable becomes "continue". */
export declare function parseVerdict(raw: unknown, member: string): SupervisorVerdict;
export declare function detectSpiral(events: Pick<ProgressEvent, 'kind' | 'text'>[], repeats?: number, window?: number): string | undefined;
/** The verdict reason for a member whose recent window holds no work line. */
export declare const QUIET_REASON = "quiet but alive: no work lines to judge; the time limit bounds it";
/**
 * True when the recent window holds at least one line a verdict can rest on: something the member did, said or
 * is waiting for. A window of heartbeats alone (or an empty one) is silence, and silence is never judged.
 */
export declare function hasWorkLines(events: Pick<ProgressEvent, 'kind'>[], window?: number): boolean;
export declare const SUPERVISOR_SYSTEM: string;
export declare const VERDICT_SCHEMA: {
    type: string;
    properties: {
        member: {
            type: string;
        };
        verdict: {
            type: string;
            enum: Verdict[];
        };
        reason: {
            type: string;
        };
        new_caps: {
            type: string;
            properties: {
                turns: {
                    type: string;
                };
                tries: {
                    type: string;
                };
            };
            additionalProperties: boolean;
        };
    };
    required: string[];
    additionalProperties: boolean;
};
export declare function supervisorPrompt(req: SupervisorRequest): string;
/**
 * Some tools stream one reply as many small text fragments, each recorded as its own `found` event. Read one by
 * one they look like repetition. A run of consecutive `found` events (nothing of another kind between them) is
 * joined into a single `found` event: texts trimmed, joined with one space, whitespace collapsed, and cut to the
 * last 600 characters (prefixed with an ellipsis) when longer.
 */
export declare function joinFoundRuns<T extends Pick<ProgressEvent, 'kind' | 'text'>>(events: T[]): T[];
export interface SupervisedMember {
    member: string;
    /** The member's recent progress events */
    events: () => ProgressEvent[];
    budget: () => Budget;
}
/**
 * Watches running members. For each, it asks after every `everyEvents` progress events or every `everyMs`, one
 * question at a time, and hands the verdict to `apply`.
 */
export declare class RoomSupervisor {
    private readonly opts;
    private readonly everyEvents;
    private readonly everyMs;
    private readonly watched;
    constructor(opts: {
        ask?: SupervisorAsk;
        apply: (v: SupervisorVerdict) => void | Promise<void>;
        everyEvents?: number;
        everyMs?: number;
        /** Recent lines sent to the model */
        window?: number;
    });
    watch(m: SupervisedMember): {
        onEvent: (ev: ProgressEvent) => void;
        stop: () => void;
        check: () => Promise<SupervisorVerdict | undefined>;
    };
    /** Runs one check now. Returns the verdict applied, or undefined when a check was already running. */
    check(member: string): Promise<SupervisorVerdict | undefined>;
}
//# sourceMappingURL=room-supervisor.d.ts.map