export declare const POLICY_RUNTIME_FILES: string[];
/** Matches only the tested executable and adapter bytes; it does not attest each tool effect. */
export declare function policyEvidence(discover: () => Promise<{
    binaryPath?: string | null;
    version?: string | null;
}>, evidenceFile?: string, root?: string): Promise<{
    available: boolean;
    evidenceRef?: string;
    reason?: string;
    profiles?: string[];
    providerVersion?: string;
}>;
//# sourceMappingURL=policy-evidence.d.ts.map