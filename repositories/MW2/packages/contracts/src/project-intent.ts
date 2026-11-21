import {z} from 'zod';
export const ProjectIntentSchema=z.object({
  target_duration_seconds:z.number().int().min(1).max(86400).nullable(),
  media_format:z.enum(['illustrated','animated','3d','live_action']),
  creative_freedom:z.enum(['source_faithful','balanced','expansive']),
  quality:z.enum(['low','medium','high']),
  resolution:z.enum(['480p','720p','1080p','4k']),
  aspect_ratio:z.enum(['16:9','9:16','1:1','4:3','3:4','2:3']),
  style:z.object({description:z.string().trim().min(1).max(8000),palette:z.string().max(2000),lighting:z.string().max(2000),materials:z.string().max(2000)}).strict(),
}).strict();
export const IntentProposalSchema=z.object({expected_revision_id:z.string().uuid().nullable(),intent:ProjectIntentSchema}).strict();
export const SaveIntentSchema=IntentProposalSchema.extend({impact_token:z.string().regex(/^[a-f0-9]{64}$/)}).strict();
export type ProjectIntent=z.infer<typeof ProjectIntentSchema>;
export function resolveStylePrefix(intent:ProjectIntent):string {
  return [`Media style: ${intent.media_format}. ${intent.style.description}`,
    intent.style.palette&&`Palette: ${intent.style.palette}`,
    intent.style.lighting&&`Lighting: ${intent.style.lighting}`,
    intent.style.materials&&`Materials and line: ${intent.style.materials}`].filter(Boolean).join('\n');
}
