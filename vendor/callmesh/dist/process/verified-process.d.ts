/** Capture the exact Windows creation FILETIME only while the spawning host still owns the live child. */
export declare function captureWindowsIdentity(pid: number, stillOwned: () => boolean): Promise<string | undefined>;
/** The process can capture its own OS identity once and reuse it throughout its lifetime. */
export declare function captureSelfWindowsIdentity(): Promise<string | undefined>;
/** Terminate only the process whose opened Windows handle has the captured exact creation FILETIME. */
export declare function terminateVerifiedWindowsProcess(pid: number, identity: string): Promise<'exited' | 'unknown'>;
/** Terminate a captured Windows root and descendants through identity-checked handles; ambiguity stays unknown. */
export declare function terminateVerifiedWindowsTree(pid: number, identity: string): Promise<'observed_descendants_exit' | 'unknown'>;
//# sourceMappingURL=verified-process.d.ts.map