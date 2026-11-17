export declare function requireSeam(rel: string, step: number): any;
export declare function seamExport<T = any>(rel: string, name: string, step: number): T;
/**
 * Step 1 (R11 operation registry), module `src/ops/registry.ts`:
 *   OPERATIONS: Record<string, OperationSpec> | OperationSpec[]   every declared op, keyed/named 'room.create' ...
 *     OperationSpec = { name, input: ReplySchema, output: ReplySchema, permission, effectClass, mutates, writes }
 *   observeAdmissions(fn: (e: { door: 'cli'|'http'|'mcp'|'webhook'; op: string; input: unknown; digest: string }) => void): () => void
 *     called once per admitted operation at every door, after strict validation, before the op runs
 *   Errors: invalid input throws (CLI, MCP) an Error with code 'invalid_input'; HTTP answers 400 { code: 'invalid_input' }.
 *           an op whose return breaks op.output throws/answers code 'output_contract_violation'.
 */
export declare const REGISTRY_MODULE = "ops/registry";
export interface OperationSpecView {
    name: string;
    input?: unknown;
    output?: unknown;
    permission?: unknown;
    effectClass?: string;
    mutates?: boolean;
    writes?: unknown;
}
export declare function registryOperations(): OperationSpecView[];
export type AdmissionEvent = {
    door: string;
    op: string;
    input: unknown;
    digest: string;
};
export declare function observeAdmissions(fn: (e: AdmissionEvent) => void): () => void;
/** The error code an engine error carries: err.code, or body.code for an HTTP answer. */
export declare function errorCode(errOrBody: unknown): string | undefined;
//# sourceMappingURL=seams.d.ts.map