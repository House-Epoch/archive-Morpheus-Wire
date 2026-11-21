/**
 * The turn envelope (R9). Every turn a member is sent fits its driver's delivery limit, and what was left out is
 * accounted for in a context receipt on the ledger.
 *
 *  - bytes(final composed turn: prompt + briefing) <= ENVELOPE_MAX_BYTES, always;
 *  - chars carried on the command line <= maxArgvChars: the whole turn on an argv route, the briefing when the
 *    driver puts it on argv (systemOnArgv), nothing on a file or stdin route.
 *
 * The overhead is reserved first: the briefing, the framing lines and the message that addressed the member are
 * never cut. When they alone do not fit, the turn is refused (framing_too_large) before anything is spawned. What is
 * left is filled in order: steers first, then direct messages oldest first (a direct message that does not fit waits
 * for the member's next turn), then room history newest first. History left out is named by range; a member with
 * tools gets the exact read command for it, a talk-only member only the range.
 */
export declare const ENVELOPE_MAX_BYTES = 65536;
export interface DeliveryLimit {
    /** How the turn's prompt reaches the CLI */
    promptRoute: 'argv' | 'file' | 'stdin';
    /** The longest command-line text the platform takes, in UTF-16 units */
    maxArgvChars: number;
    /** true = the briefing (system instruction) is passed as a command-line argument */
    systemOnArgv: boolean;
    /** The launcher the CLI is started through, when known (a Windows .cmd cuts an argument at a line break) */
    launcherPath: string | undefined;
}
/** What a turn carried, by section, and what it left out. Its section bytes add up to the delivered turn. */
export interface ContextReceipt {
    sections: Record<string, number>;
    includedSeqs: number[];
    omittedRanges: Array<[number, number]>;
    route: DeliveryLimit['promptRoute'];
    /** bytes of prompt + briefing */
    totalBytes: number;
    /** chars carried on the command line */
    argvChars: number;
    /** direct messages that did not fit and wait for the next turn */
    deferredDirect?: number;
    stopReason?: string;
}
export interface EnvelopeMessage {
    seq: number;
    from: string;
    text: string;
    kind?: string;
}
export interface PackInput {
    roomName: string;
    /** The briefing sent as the system instruction */
    system: string;
    limit: DeliveryLimit;
    /** true = the member can run commands, so it is given read commands for what was left out */
    toolEnabled: boolean;
    /** Steers that interrupted the previous attempt of this turn: they go first */
    steersFirst?: EnvelopeMessage[];
    /** Direct messages not yet delivered, oldest first */
    direct: EnvelopeMessage[];
    /** Room messages the member has not seen, oldest first */
    history: EnvelopeMessage[];
    /** The message that addressed the member: always shown in full, never cut */
    triggerSeq?: number;
    /** The closing lines: who addressed the member, what to do, any cap note */
    tail: string[];
    /** Longest single message pasted, in bytes; the rest is cut with a note */
    messageMaxBytes: number;
}
export type PackResult = {
    ok: true;
    prompt: string;
    receipt: ContextReceipt;
    inboxUpTo: number;
    steerUpTo: number;
} | {
    ok: false;
    receipt: ContextReceipt;
    reason: string;
};
export declare function packTurn(input: PackInput): PackResult;
/**
 * Checks a briefing at member-add: it must leave room for a turn on its route. Returns the reason it does not, or
 * undefined when it fits.
 */
export declare function briefingProblem(system: string, limit: DeliveryLimit): string | undefined;
//# sourceMappingURL=envelope.d.ts.map