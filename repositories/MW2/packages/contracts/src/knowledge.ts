import { z } from "zod";
import { OpaqueId } from "./ids.js";
import { ProvenanceSchema } from "./scope.js";

export const EntityKindSchema = z.enum([
  "cast",
  "location",
  "prop",
  "vehicle",
  "animal",
  "other",
]);

export const EntitySchema = z
  .object({
    id: OpaqueId,
    revision_id: OpaqueId,
    schema_version: z.literal("1.0"),
    project_id: OpaqueId,
    entity_kind: EntityKindSchema,
    tag: z.string().min(1).max(64),
    display_name: z.string().min(1),
    aliases: z.array(z.string()).default([]),
    summary: z.string(),
    descriptive_payload: z.record(z.unknown()),
    provenance: ProvenanceSchema,
  })
  .strict();

export const EventSchema = z
  .object({
    id: OpaqueId,
    revision_id: OpaqueId,
    schema_version: z.literal("1.0"),
    project_id: OpaqueId,
    kind: z.string().min(1),
    description: z.string(),
    parent_event_id: OpaqueId.optional(),
    participant_entity_ids: z.array(OpaqueId),
    provenance: ProvenanceSchema,
  })
  .strict();

export const SpeakerSchema = z.discriminatedUnion("kind", [
  z
    .object({
      kind: z.literal("cast"),
      speaker_entity_id: OpaqueId,
    })
    .strict(),
  z.object({ kind: z.literal("narrator") }).strict(),
  z.object({ kind: z.literal("unknown") }).strict(),
]);

export const DialogueSchema = z
  .object({
    id: OpaqueId,
    revision_id: OpaqueId,
    schema_version: z.literal("1.0"),
    project_id: OpaqueId,
    speaker: SpeakerSchema,
    event_id: OpaqueId.optional(),
    candidate: z.boolean().default(false),
    text: z.string().min(1),
    language: z.string().min(2),
    delivery_intent: z.string().optional(),
    editorial_instruction: z.string().optional(),
    provenance: ProvenanceSchema,
  })
  .strict();

export type Dialogue = z.infer<typeof DialogueSchema>;

export function assertCanonicalDialogue(dialogue: Dialogue): string[] {
  const errors: string[] = [];
  if (!dialogue.candidate) {
    if (dialogue.speaker.kind === "unknown") {
      errors.push("canonical Dialogue cannot use unknown speaker");
    }
    if (!dialogue.event_id) {
      errors.push("canonical Dialogue requires a committed Event identity");
    }
    if (dialogue.speaker.kind === "cast" && !dialogue.speaker.speaker_entity_id) {
      errors.push("cast speaker requires speaker_entity_id");
    }
  }
  return errors;
}

export const AgePlateRequestSchema = z
  .object({
    root_plate_revision_id: OpaqueId,
    age_branch_id: OpaqueId,
    extra_image_revision_ids: z.array(OpaqueId).default([]),
  })
  .strict()
  .superRefine((req, ctx) => {
    if (req.extra_image_revision_ids.length > 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message:
          "age derivation accepts exactly one image input: the selected root identity plate",
      });
    }
  });

export const SourceMediaTypeSchema = z.enum([
  "text/plain",
  "text/markdown",
  "image/jpeg",
  "image/png",
  "image/webp",
  "application/pdf",
]);
