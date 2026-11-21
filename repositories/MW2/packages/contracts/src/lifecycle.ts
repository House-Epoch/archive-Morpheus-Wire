import { z } from "zod";
import { RecordRefSchema, ScopeSchema } from "./scope.js";

export const TypedErrorSchema = z
  .object({
    code: z.string().min(1),
    message: z.string().min(1),
    retryable: z.boolean(),
    scope: ScopeSchema.optional(),
    target: RecordRefSchema.optional(),
    failed_check: z.string().optional(),
    observed_revisions: z.array(RecordRefSchema).default([]),
    expected_revisions: z.array(RecordRefSchema).default([]),
    safe_user_message: z.string().min(1),
  })
  .strict()
  .superRefine((err, ctx) => {
    const blob = JSON.stringify(err);
    if (/sk-|Bearer |password|secret|api_key/i.test(blob)) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "typed errors must not include secrets or traces",
      });
    }
  });

export type TypedError = z.infer<typeof TypedErrorSchema>;

export const OperationLifecycleSchema = z.enum([
  "requested",
  "planning",
  "blocked",
  "awaiting_approval",
  "ready",
  "queued",
  "running",
  "collecting",
  "validating",
  "publishing",
  "succeeded",
  "failed",
  "cancelled",
  "paused",
  "superseded",
  "recovering",
]);

export type OperationLifecycle = z.infer<typeof OperationLifecycleSchema>;

export const LIFECYCLE_TRANSITIONS: Record<
  OperationLifecycle,
  OperationLifecycle[]
> = {
  requested: ["planning", "failed", "cancelled"],
  planning: ["blocked", "awaiting_approval", "ready", "failed", "cancelled"],
  blocked: ["planning", "cancelled", "failed"],
  awaiting_approval: ["ready", "cancelled", "superseded", "planning"],
  ready: ["queued", "cancelled", "superseded"],
  queued: ["running", "cancelled", "paused", "failed"],
  running: ["collecting", "paused", "failed", "cancelled", "recovering"],
  collecting: ["validating", "failed", "recovering"],
  validating: ["publishing", "failed", "recovering"],
  publishing: ["succeeded", "failed", "recovering"],
  recovering: ["collecting", "validating", "failed", "cancelled"],
  succeeded: [],
  failed: ["recovering"],
  cancelled: [],
  paused: ["queued", "cancelled", "failed"],
  superseded: [],
};

export function canTransition(
  from: OperationLifecycle,
  to: OperationLifecycle,
): boolean {
  return LIFECYCLE_TRANSITIONS[from].includes(to);
}

export const SettlementStateSchema = z.enum([
  "not_billed",
  "quoted",
  "reserved",
  "pending_provider",
  "settled",
  "released",
  "correction_required",
]);

export const ValidationStateSchema = z.enum([
  "not_tested",
  "inconclusive",
  "invalid",
  "valid",
]);

export const PublicationStateSchema = z.enum([
  "unpublished",
  "candidate",
  "published",
  "superseded",
]);

export const ApprovalStateSchema = z.enum([
  "not_required",
  "required",
  "granted",
  "denied",
  "expired",
]);

export const AttemptStateSchema = z.enum([
  "pending_dispatch",
  "dispatched",
  "submission_unknown",
  "provider_running",
  "provider_completed",
  "provider_failed",
  "reconciled",
]);
