export type Ref = {
    ref: string;
    revision: string;
};
export type Seat = {
    actor: string;
    actor_instance: string;
    actor_soul: Ref;
    concerns: Ref;
    role: Ref;
    model: Ref;
    connector: Ref;
    policy: Ref;
    requested_policy: Record<string, unknown>;
    engine_member: {
        name: string;
        provider: string;
        model: string;
        effort: string;
        sandbox: string;
        confinement: string;
        toolless: boolean;
    };
};
export type RoomMetadata = {
    schema: 'opstead-room.v1';
    name: string;
    scope: {
        domain: string;
        subject: string;
    };
    work_ref: string;
    purpose: string;
    goal: string;
    topic: string;
    actor: string;
    actor_instance: string;
    plan: Ref;
    policy: Ref;
    shared_soul: Ref;
    profile: Ref & {
        effort: string;
        weight: string;
    };
    lead: string;
    participants: Seat[];
    direction_revision: number;
};
export declare function validateRoomMetadata(input: unknown): RoomMetadata;
export declare function updateRoomDirection(metadata: RoomMetadata, expectedRevision: number, changes: {
    goal?: string;
    topic?: string;
}): RoomMetadata;
export type FinalTurn = {
    operation_key: string;
    status: 'reserved' | 'completed';
    receipt_ref?: string;
};
export type ConclusionState = {
    schema: 'opstead-conclusion.v1';
    status: 'concluding' | 'closed';
    deadline_ms: number;
    max_closing_turns: number;
    participants: string[];
    lead: string;
    finals: Record<string, FinalTurn>;
};
export type ConclusionRequest = {
    deadline_ms: number;
    max_closing_turns: number;
    participants: string[];
    lead: string;
};
export declare function beginConclusion(request: ConclusionRequest, nowMs: number): ConclusionState;
export declare function reserveFinal(state: ConclusionState, participant: string, operationKey: string, nowMs: number): ConclusionState;
export declare function completeFinal(state: ConclusionState, participant: string, operationKey: string, receiptRef: string, nowMs: number): ConclusionState;
export type LeadSynthesis = {
    participant: string;
    receipt_ref: string;
};
export type ConclusionReport = {
    state: ConclusionState;
    completed: {
        participant: string;
        receipt_ref: string;
    }[];
    missing: string[];
    unknown: string[];
    evidence: string[];
    semantic_conclusion: LeadSynthesis | null;
    semantic_status: 'not_produced' | 'produced';
};
export declare function finishConclusion(state: ConclusionState, nowMs: number, engineEvidence: string[], leadSynthesis?: LeadSynthesis): ConclusionReport;
export type HoldRecord = {
    kind: 'review_hold';
    lifecycle: 'pending' | 'archived';
    target: string;
    affected_dependants: string[];
    coverage: 'complete' | 'incomplete';
    dependency_snapshot: string;
    resolution?: {
        eligible_for_release: boolean;
    };
    resolution_evidence?: string[];
};
export type DependencyEdge = {
    type: 'blocks' | 'related';
    prerequisite: string;
    dependent: string;
};
export type HoldSnapshot = {
    available: boolean;
    complete: boolean;
    revision: string;
    current_revision: string;
    work_refs: string[];
    dependencies: DependencyEdge[];
    holds: HoldRecord[];
};
export type HoldDecision = {
    decision: 'allowed' | 'blocked' | 'unknown';
    dispatch_allowed: boolean;
    reason: string;
    hold_target?: string;
};
export declare function holdAdmission(workRef: string, snapshot: HoldSnapshot): HoldDecision;
//# sourceMappingURL=opstead-coordination.d.ts.map