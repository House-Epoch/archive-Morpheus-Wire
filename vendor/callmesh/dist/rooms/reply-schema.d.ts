/**
 * The structured envelope a room member may end its reply with, and the checks applied to it.
 *
 * A reply that is, or ends with, a fenced ```json block holding an object with at least one declared field is read
 * as an envelope:
 *
 *   { text?: string, to?: string[], pass?: boolean, data?: object }
 *
 * Each field is checked on its own. A field that fails is dropped (never acted on) and reported as an issue; the
 * room records one `error` message per issue. A reply with no envelope is left exactly as it was written.
 */
/** The JSON-Schema subset a room may declare for a reply's `data`. */
export interface ReplySchema {
    type?: 'string' | 'number' | 'boolean' | 'array' | 'object';
    required?: string[];
    properties?: Record<string, ReplySchema>;
    enum?: Array<string | number | boolean | null>;
    /** Schema every element of an array must satisfy */
    items?: ReplySchema;
    description?: string;
}
export interface ReplyIssue {
    /** The envelope field that was dropped */
    field: string;
    reason: string;
}
export interface ReadReply {
    /** true = the reply carried an envelope */
    envelope: boolean;
    /** The text to post (the envelope block removed) */
    text: string;
    /** Resolved recipients; set only when the envelope carried a valid `to` (it then replaces prose @mentions) */
    to?: string[];
    pass: boolean;
    data?: Record<string, unknown>;
    issues: ReplyIssue[];
}
/** Checks a declared schema when a room is created. Throws on anything outside the supported subset, so no keyword
 *  is ever silently ignored. Returns a plain copy. */
export declare function checkReplySchema(schema: unknown, at?: string, depth?: number): ReplySchema;
/** Checks a value against a schema. Returns the first reason it fails, or undefined when it satisfies the schema. */
export declare function validateAgainst(value: unknown, schema: ReplySchema | undefined, at?: string, depth?: number): string | undefined;
/**
 * Finds the envelope: the reply is, or ends with, a fenced ```json block holding an object that has at least one
 * declared field. Anything else (no block, a block that is not valid JSON, an array, an object with none of the
 * declared fields such as a pasted config sample) is not an envelope.
 */
export declare function extractEnvelope(text: string): {
    envelope: Record<string, unknown>;
    rest: string;
} | undefined;
/**
 * Reads one reply. `members` are the room's member names (lower-case); `agents` the ones `all` stands for;
 * `sender` is never a recipient of its own reply.
 */
export declare function readReply(raw: string, ctx: {
    members: string[];
    agents: string[];
    sender: string;
    replySchema?: ReplySchema;
}): ReadReply;
//# sourceMappingURL=reply-schema.d.ts.map