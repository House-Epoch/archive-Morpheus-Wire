import { type ChildProcessWithoutNullStreams } from 'node:child_process';
/** Scope: the root and ordinary descendants inherited into its Windows job, not WMI/out-of-job launches. */
export type WindowsJobObservation = {
    status: 'empty';
    executionId: string;
    cancelled: boolean;
    exitCode: number;
    coverage: 'windows-job';
} | {
    status: 'unknown';
    executionId: string;
    coverage: 'windows-job';
};
export type WindowsJobLaunch = {
    status: 'started';
    executionId: string;
    pid: number;
    guardian: ChildProcessWithoutNullStreams;
    completion: Promise<WindowsJobObservation>;
    cancel(): Promise<WindowsJobObservation>;
} | {
    status: 'unknown' | 'unsupported';
    executionId: string;
};
/** The helper owns the only job handle. Persist received observations in the caller's existing store. */
export declare function launchWindowsJob(command: string, args: string[], options?: {
    cwd?: string;
    env?: NodeJS.ProcessEnv;
    helperPath?: string;
}): Promise<WindowsJobLaunch>;
//# sourceMappingURL=windows-job.d.ts.map