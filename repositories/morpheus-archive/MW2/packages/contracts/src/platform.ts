import { z } from 'zod';
import { OpaqueId } from './ids.js';

export const ProjectCreateSchema = z.object({
  name: z.string().trim().min(1).max(120),
  description: z.string().max(10000).default(''),
}).strict();
export const ProjectUpdateSchema = ProjectCreateSchema.extend({
  expected_revision_id: OpaqueId,
  status: z.enum(['active','archived']),
}).strict();
export const SourceCreateSchema = z.object({
  title: z.string().trim().min(1).max(200),
  authored_text: z.string().min(1).max(2_000_000),
  origin: z.enum(['authored','uploaded_text']).default('authored'),
}).strict();
export const ProductionCreateSchema = z.object({
  name: z.string().trim().min(1).max(120),
  output_mode: z.enum(['video','comic']),
}).strict();
export const AccountCreateSchema = z.object({ display_name: z.string().trim().min(1).max(120) }).strict();
