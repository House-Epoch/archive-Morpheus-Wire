import { ProviderId } from '../../types/interaction';
export type ClaimState = 'supported' | 'unsupported' | 'unknown' | 'conditional';
export type EvidenceClass = 'documented' | 'advertised' | 'configured' | 'implemented' | 'verified';
export interface Evidence {
    id: string;
    kind: EvidenceClass;
    source: string;
    observedAt: string;
    expiresAt: string;
    fingerprint: string;
}
export interface CapabilityClaim {
    name: string;
    state: ClaimState;
    scope: string;
    condition?: string;
    evidence: Evidence[];
}
export interface ConnectorDescriptor {
    schemaVersion: 1;
    provider: ProviderId;
    product: string;
    adapterRevision: string;
    capabilities: CapabilityClaim[];
}
export interface AdmissionIssue {
    field: string;
    reason: string;
}
export interface AdmissionResult {
    admitted: boolean;
    issues: AdmissionIssue[];
}
/** Conservative seeds are identities, not proof that an installed route can execute. */
export declare const BUILTIN_DESCRIPTORS: Readonly<Record<ProviderId, ConnectorDescriptor>>;
/** Validate untrusted data without interpreting any source text as commands. */
export declare function admitDescriptor(value: unknown, currentFingerprints?: Readonly<Record<string, string>>, now?: Date): AdmissionResult;
export interface EffectiveRoot {
    path: string;
    provenance: string;
    product: string;
}
/** Resolve against the environment actually passed to the worker; never consult legacy Kimi roots. */
export declare function effectiveConfigRoot(provider: ProviderId, env: NodeJS.ProcessEnv, home: string): EffectiveRoot;
/** Only explicit scalar keys are retained; callers cannot accidentally persist hooks or credentials. */
export declare function projectEffectiveSettings(layers: ReadonlyArray<{
    source: string;
    values: Record<string, unknown>;
}>, allowedKeys: readonly string[]): {
    values: Record<string, string | number | boolean>;
    provenance: Record<string, string>;
    fingerprint: string;
};
/** Compile reviewed workbook projection rows as conditional claims; they are not execution receipts.
 * Caller supplies the parsed, hash-verified projection and a revision fingerprint. */
export declare function compileKnowledgeProjection(projection: unknown, revision: string): ConnectorDescriptor[];
export interface KnowledgePack {
    descriptors: ConnectorDescriptor[];
    fingerprint?: string;
    issues: AdmissionIssue[];
}
/** Verify every referenced source rather than silently treating an installed package as source-complete. */
export declare function loadKnowledgePack(root: string): KnowledgePack;
//# sourceMappingURL=index.d.ts.map