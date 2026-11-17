import type { WindowsJobObservation } from './windows-job';
export interface ContainedExecutionContext {
    observations: WindowsJobObservation[];
    launched: number;
    beforeSpawn?: () => void;
}
export declare function withContainedExecution<T>(context: ContainedExecutionContext, run: () => Promise<T>): Promise<T>;
export declare function currentContainedExecution(): ContainedExecutionContext | undefined;
//# sourceMappingURL=contained-context.d.ts.map