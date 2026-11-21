import { EvalContext } from './harness';
export interface EvalCase {
    /** E1 ... E14 (E6 is split into E6a, E6b, E6c) */
    id: string;
    /** The build step whose landing this case gates */
    step: number;
    title: string;
    /** Longest the case may run before it is failed as hung, ms */
    timeoutMs?: number;
    run(ctx: EvalContext): Promise<string | void>;
}
export interface CaseResult {
    id: string;
    step: number;
    title: string;
    status: 'pass' | 'fail';
    ms: number;
    detail: string;
    orphans: number[];
}
export interface EvalRunResult {
    results: CaseResult[];
    totalMs: number;
    passed: boolean;
    orphans: number[];
}
/** The repository root: the folder above dist/ (or above src/ when run from source). */
export declare function defaultRoot(): string;
export declare function selectCases(all: EvalCase[], opts: {
    upToStep?: number;
    only?: string[];
}): EvalCase[];
/** Runs cases one after another (timing bounds are measured, so never two at once). */
export declare function runCases(cases: EvalCase[], opts?: {
    root?: string;
    onResult?: (r: CaseResult) => void;
}): Promise<EvalRunResult>;
export declare function formatCaseLine(r: CaseResult): string;
export declare function formatSummary(run: EvalRunResult, budgetMs?: number): string;
//# sourceMappingURL=runner.d.ts.map