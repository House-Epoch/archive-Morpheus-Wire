import {z} from 'zod';
export const ModelPlanSchema=z.object({reference_id:z.string().uuid(),expected_reference_revision_id:z.string().uuid(),height_meters:z.number().finite().positive().max(10000),max_native_credits:z.number().int().min(30).max(1000)}).strict();
export const ApproveModelPlanSchema=z.object({expected_revision_id:z.string().uuid()}).strict();
