/**
 * The operation registry (R11). Every operation a door can start is declared here once: its input, its output, the
 * permission it needs, its effect class, whether it mutates, and the resources it writes. CLI, HTTP, MCP and the
 * webhook door all turn their own request shape into the same input object, and every door admits it through
 * `admit`: strict validation, one canonical digest, the admission observers. A door never coerces: a wrong type, an
 * unknown key or a missing field is refused with code invalid_input before anything is written.
 *
 * `writes(input, target)` is computed after the read-only target resolution (room name to id, the room folder) and
 * before any lease is taken. Two operations may run at the same time unless their writes intersect.
 */
/** The schema dialect for operation inputs and outputs. Outputs keep to the subset reply-schema.ts understands. */
export interface OpSchema {
    type?: OpType | OpType[];
    required?: string[];
    properties?: Record<string, OpSchema>;
    /** false = no keys beyond `properties` (the default when `properties` is given); a schema = every extra value */
    additionalProperties?: boolean | OpSchema;
    items?: OpSchema;
    enum?: Array<string | number | boolean | null>;
    const?: string | number | boolean | null;
    anyOf?: OpSchema[];
    minimum?: number;
    exclusiveMinimum?: number;
    uniqueItems?: boolean;
    maximum?: number;
    minLength?: number;
    pattern?: string;
    description?: string;
}
type OpType = 'string' | 'number' | 'integer' | 'boolean' | 'array' | 'object' | 'null';
export type Door = 'cli' | 'http' | 'mcp' | 'webhook';
export type EffectClass = 'read' | 'append' | 'membership' | 'lifecycle' | 'create' | 'lease' | 'promote';
/** reader: anyone who can see the room; writer: a member or principal of the room; operator: the engine's operator */
export type Permission = 'reader' | 'writer' | 'operator';
/** What a door resolved before the operation runs: read-only lookups only. */
export interface ResolvedTarget {
    roomId?: string;
    roomName?: string;
    /** The room folder, when the room has one */
    cwd?: string;
}
export interface OperationSpec {
    name: string;
    input: OpSchema;
    output: OpSchema;
    permission: Permission;
    effectClass: EffectClass;
    mutates: boolean;
    /** The resource keys this operation writes, from its validated input and resolved target. [] = writes nothing. */
    writes: (input: Record<string, unknown>, target: ResolvedTarget) => string[];
}
/**
 * Every code an OperationError carries. The last four belong to the conversation store (operators/session-store.ts): a write
 * fenced by a newer revision, a lock held by a live process, a record that is there but cannot be used, a record the file
 * system refused. The operating guide (src/guide) reads this list and must describe every code in it.
 */
export declare const OPERATION_ERROR_CODES: readonly ["invalid_input", "output_contract_violation", "unknown_operation", "capability_unavailable", "payload_too_large", "stale_session_revision", "conversation_busy", "conversation_damaged", "conversation_unreadable", "capability_unknown", "model_unavailable", "legacy_admission_quarantine", "receipt_corrupt"];
export type OperationErrorCode = (typeof OPERATION_ERROR_CODES)[number];
export declare class OperationError extends Error {
    readonly code: OperationErrorCode;
    constructor(code: OperationErrorCode, message: string);
}
/** The first reason `value` breaks `schema`, or undefined when it conforms. `closed` (inputs): an object with
 *  declared properties takes no other key. Outputs are checked open: a return may carry more than it declares. */
export declare function checkSchema(value: unknown, schema: OpSchema | undefined, at?: string, depth?: number, closed?: boolean): string | undefined;
/** The input with undefined values dropped and keys sorted at every level: the form the digest is taken over. */
export declare function canonical(value: unknown): unknown;
export declare function inputDigest(op: string, input: unknown): string;
export declare const OPERATIONS: Record<string, OperationSpec>;
export declare function getOperation(opName: string): OperationSpec;
/** True when two operations may not run at the same time: their writes intersect. */
export declare function writesIntersect(a: string[], b: string[]): boolean;
export interface Admission {
    door: Door;
    op: string;
    input: Record<string, unknown>;
    digest: string;
}
/** Calls `fn` once per admitted operation at every door, after validation and before the operation runs. */
export declare function observeAdmissions(fn: (e: Admission) => void): () => void;
/**
 * Validates a door's input for `opName` strictly and admits it. Returns the canonical input. Throws invalid_input
 * on any mismatch; nothing has run and nothing has been written when it does.
 */
export declare function admit(door: Door, opName: string, raw: unknown): Admission;
/** Holds a return to the operation's declared output. Throws output_contract_violation when it breaks it. */
export declare function checkOutput(opName: string, value: unknown): unknown;
export {};
//# sourceMappingURL=registry.d.ts.map