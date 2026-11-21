import { z } from 'zod';
import { OpaqueId } from './ids.js';
import { RecordRefSchema } from './scope.js';

/** User-imported audio only. Suno and generated-music providers are out of scope (D-AUDIO; owner confirmed 2026-09-20, no API support). */
export const AudioPlacementSchema = z.object({
  id: OpaqueId,
  revision_id: OpaqueId,
  schema_version: z.literal('1.0'),
  production_id: OpaqueId,
  track_id: OpaqueId,
  source_artifact: RecordRefSchema.refine(ref => ref.record_type === 'Artifact', 'Audio must reference an Artifact revision'),
  source_duration_ticks: z.number().int().positive().safe(),
  source_in_tick: z.number().int().nonnegative().safe(),
  source_out_tick: z.number().int().positive().safe(),
  start_tick: z.number().int().nonnegative().safe(),
  gain_db: z.number().finite(),
  muted: z.boolean(),
  fade_in_ticks: z.number().int().nonnegative().safe(),
  fade_out_ticks: z.number().int().nonnegative().safe(),
}).strict().superRefine((placement, ctx) => {
  const duration = placement.source_out_tick - placement.source_in_tick;
  if (duration <= 0 || placement.source_out_tick > placement.source_duration_ticks) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ['source_out_tick'], message: 'Trim range must be positive and within the original audio duration' });
  }
  if (placement.fade_in_ticks + placement.fade_out_ticks > duration) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ['fade_out_ticks'], message: 'Fades must fit within the trimmed placement' });
  }
  if (!Number.isSafeInteger(placement.start_tick + duration)) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ['start_tick'], message: 'Placement end exceeds safe integer time' });
  }
});
export type AudioPlacement = z.infer<typeof AudioPlacementSchema>;
