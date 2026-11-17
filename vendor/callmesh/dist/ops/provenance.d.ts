import { KeyObject } from 'node:crypto';
export declare const OWNER_PROOF_VERSION: "opstead.owner-proof/1";
export declare function isVerifiedOwnerProof(value: unknown): value is VerifiedOwnerProof;
export type OwnerProofScope = Readonly<Record<string, string>>;
export interface OwnerProofEnvelope {
    version: typeof OWNER_PROOF_VERSION;
    keyId: string;
    payload: string;
    signature: string;
}
export interface OwnerProofExpected {
    scope: OwnerProofScope;
    operation: string;
    operationKey: string;
    requestBody: Record<string, unknown>;
}
export type OwnerProofPublicKey = string | Buffer | Uint8Array | KeyObject;
export interface VerifyOwnerProofOptions {
    publicKeys: Readonly<Record<string, OwnerProofPublicKey>>;
    expected: OwnerProofExpected;
    nowSeconds?: number;
}
export interface VerifiedOwnerProof {
    readonly principal: 'Nik';
    readonly keyId: string;
    readonly issuer: string;
    readonly session: string;
    readonly interface: string;
    readonly messageId: string;
    readonly forwardedBy: string;
    readonly delegation: Readonly<{
        kind: 'direct' | 'narrow';
        allowedOperation: string;
    }>;
    readonly scope: OwnerProofScope;
    readonly operation: string;
    readonly operationKey: string;
    readonly bodyDigest: string;
    readonly nonce: string;
    readonly issuedAt: number;
    readonly expiresAt: number;
}
export type OwnerProofErrorCode = 'invalid_envelope' | 'unsupported_version' | 'unknown_key' | 'invalid_encoding' | 'invalid_payload' | 'invalid_signature' | 'wrong_author' | 'invalid_delegation' | 'wrong_scope' | 'wrong_operation' | 'wrong_operation_key' | 'body_mismatch' | 'invalid_timestamp' | 'not_yet_valid' | 'expired' | 'invalid_expiry';
export declare class OwnerProofError extends Error {
    readonly code: OwnerProofErrorCode;
    constructor(code: OwnerProofErrorCode, message: string);
}
export declare function canonicalOwnerJson(value: unknown): string;
/** Verify a signed owner envelope against trusted route scope/action/body facts.
 *
 * This validates proof; the kernel still binds operationKey and replay identity
 * in its existing operation transaction. No nonce store is created here.
 */
export declare function verifyOwnerProof(envelope: OwnerProofEnvelope, options: VerifyOwnerProofOptions): VerifiedOwnerProof;
//# sourceMappingURL=provenance.d.ts.map