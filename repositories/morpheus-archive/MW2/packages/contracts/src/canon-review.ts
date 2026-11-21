import { z } from 'zod';
import { OpaqueId } from './ids.js';
import { EntityDossierSchema } from './story-understanding.js';

const review = { expected_revision_id: OpaqueId, reason: z.string().trim().min(1).max(10000) };
export const EntityReviewSchema = z.object({
  ...review, display_name: z.string().trim().min(1).max(160),
  identity_status: z.enum(['established', 'unresolved']),
  summary: z.string().max(10000), appearance: z.string().max(10000),
  psychology: z.string().max(10000), voice: z.string().max(10000),
  /** Typed dossier correction. Omitted keeps the current dossier untouched. */
  dossier: EntityDossierSchema.optional(),
}).strict();
export const ClaimReviewSchema = z.object({
  ...review, value: z.string().trim().min(1).max(10000),
  certainty: z.enum(['established', 'inferred', 'disputed', 'unknown']),
}).strict();
export const FindingReviewSchema = z.object({
  ...review, kind: z.enum(['contradiction', 'uncertainty']),
  status: z.enum(['unresolved', 'resolved']), resolution: z.string().trim().max(10000),
}).strict().superRefine((value, ctx) => {
  if (value.status === 'resolved' && !value.resolution) ctx.addIssue({code: 'custom', path: ['resolution'], message: 'Describe the resolution before closing this item.'});
  if (value.status === 'unresolved' && value.resolution) ctx.addIssue({code: 'custom', path: ['resolution'], message: 'An open item cannot have a final resolution.'});
});
export const DialogueReviewSchema = z.object({
  ...review, speaker_kind: z.enum(['cast', 'narrator', 'unknown']), speaker_entity_id: OpaqueId.nullable(),
  speaker_revision_id: OpaqueId.nullable(),event_id: OpaqueId.nullable(),event_revision_id: OpaqueId.nullable(), text: z.string().trim().min(1).max(10000),
  language: z.string().trim().min(2).max(40), delivery_intent: z.string().max(2000),
}).strict().superRefine((value, ctx) => {
  if ((value.speaker_kind === 'cast') !== (value.speaker_entity_id !== null)) ctx.addIssue({code: 'custom', path: ['speaker_entity_id'], message: 'Choose an existing cast identity for cast speech; narrator and unknown speakers must have no cast identity.'});
  if((value.speaker_entity_id===null)!==(value.speaker_revision_id===null))ctx.addIssue({code:'custom',path:['speaker_revision_id'],message:'Pin the revision of the chosen speaker.'});
  if((value.event_id===null)!==(value.event_revision_id===null))ctx.addIssue({code:'custom',path:['event_revision_id'],message:'Pin the revision of the chosen event.'});
});

/** Unknown identity must never become canonical speech just because it has an Entity ID. */
export function dialogueNeedsReview(input: {speaker_kind: string; event_id: string | null; identity_status?: string | null}): boolean {
  return input.speaker_kind === 'unknown' || !input.event_id ||
    (input.speaker_kind === 'cast' && input.identity_status !== 'established');
}
