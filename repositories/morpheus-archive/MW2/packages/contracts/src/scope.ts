import { z } from "zod";
import { OpaqueId } from "./ids.js";

export const AccountScope = z
  .object({
    kind: z.literal("account"),
    account_id: OpaqueId,
  })
  .strict();

export const ProjectScope = z
  .object({
    kind: z.literal("project"),
    account_id: OpaqueId,
    project_id: OpaqueId,
  })
  .strict();

export const ProductionScope = z
  .object({
    kind: z.literal("production"),
    account_id: OpaqueId,
    project_id: OpaqueId,
    production_id: OpaqueId,
  })
  .strict();

export const PlatformScope = z
  .object({
    kind: z.literal("platform"),
  })
  .strict();

export const ScopeSchema = z.discriminatedUnion("kind", [
  AccountScope,
  ProjectScope,
  ProductionScope,
  PlatformScope,
]);

export type Scope = z.infer<typeof ScopeSchema>;

export const RecordRefSchema = z
  .object({
    record_type: z.string().min(1),
    id: OpaqueId,
    revision_id: OpaqueId,
  })
  .strict();

export type RecordRef = z.infer<typeof RecordRefSchema>;

export const Uncertainty = z.enum([
  "established",
  "inferred",
  "disputed",
  "unknown",
]);

export const ProvenanceSchema = z
  .object({
    uncertainty: Uncertainty,
    source_refs: z.array(RecordRefSchema).default([]),
    note: z.string().optional(),
  })
  .strict();
