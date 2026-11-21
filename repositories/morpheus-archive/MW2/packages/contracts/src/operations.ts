import { z } from "zod";
import { CONTRACT_SCHEMA_VERSION } from "./compiler-decisions.js";
import { OpaqueId } from "./ids.js";
import {
  ApprovalStateSchema,
  OperationLifecycleSchema,
  PublicationStateSchema,
  SettlementStateSchema,
  ValidationStateSchema,
} from "./lifecycle.js";
import { RecordRefSchema, ScopeSchema, type RecordRef, type Scope } from "./scope.js";

export const CommandEnvelopeSchema = z
  .object({
    schema_version: z.literal(CONTRACT_SCHEMA_VERSION),
    operation_type: z.string().min(1),
    scope: ScopeSchema,
    plan_id: OpaqueId.optional(),
    snapshot_id: OpaqueId.optional(),
    idempotency_key: z.string().min(8).max(200),
    expected_revisions: z.array(RecordRefSchema).default([]),
    input: z.record(z.unknown()),
  })
  .strict()
  .superRefine((cmd, ctx) => {
    if (
      "actor" in cmd.input ||
      "role" in cmd.input ||
      "payer" in cmd.input ||
      "account_id" in cmd.input
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message:
          "client-supplied actor, role, payer, or account_id is not authorization evidence",
      });
    }
  });

export type CommandEnvelope = z.infer<typeof CommandEnvelopeSchema>;

export const OperationPlanSchema = z
  .object({
    id: OpaqueId,
    capability_id: z.string().min(1),
    scope: ScopeSchema,
    target_refs: z.array(RecordRefSchema),
    snapshot_id: OpaqueId,
    effects: z.array(z.string()),
    output_contract_id: z.string().min(1),
    price_revision_id: OpaqueId.optional(),
    budget_ceiling_millicredits: z.number().int().nonnegative(),
    required_approvals: z.array(z.string()),
    timeout_ms: z.number().int().positive(),
    retry_policy: z.enum(["none", "bounded_same_payload", "reconcile_unknown"]),
    creative_intent: z.string(),
  })
  .strict();

export const OperationResultSchema = z
  .object({
    operation_id: OpaqueId,
    lifecycle: OperationLifecycleSchema,
    validation: ValidationStateSchema,
    approval: ApprovalStateSchema,
    publication: PublicationStateSchema,
    settlement: SettlementStateSchema,
    outputs: z.array(RecordRefSchema).default([]),
    validation_report_id: OpaqueId.optional(),
    publication_revision: RecordRefSchema.optional(),
    warnings: z.array(z.string()).default([]),
    next_actions: z.array(z.string()).default([]),
  })
  .strict();

export type OperationResult = z.infer<typeof OperationResultSchema>;

export function requestFingerprint(envelope: CommandEnvelope): string {
  return JSON.stringify({
    operation_type: envelope.operation_type,
    scope: envelope.scope,
    input: envelope.input,
    expected_revisions: envelope.expected_revisions,
    plan_id: envelope.plan_id ?? null,
    snapshot_id: envelope.snapshot_id ?? null,
  });
}

export type IdempotencyDecision =
  | { kind: "reuse"; reason: "same_key_same_payload" }
  | { kind: "conflict"; reason: "same_key_different_payload" }
  | { kind: "accept"; reason: "new_key" };

export function decideIdempotency(args: {
  existingKey?: string | undefined;
  existingFingerprint?: string | undefined;
  key: string;
  fingerprint: string;
}): IdempotencyDecision {
  if (!args.existingKey) {
    return { kind: "accept", reason: "new_key" };
  }
  if (args.existingKey === args.key && args.existingFingerprint === args.fingerprint) {
    return { kind: "reuse", reason: "same_key_same_payload" };
  }
  if (args.existingKey === args.key) {
    return { kind: "conflict", reason: "same_key_different_payload" };
  }
  return { kind: "accept", reason: "new_key" };
}

export type { RecordRef, Scope };
