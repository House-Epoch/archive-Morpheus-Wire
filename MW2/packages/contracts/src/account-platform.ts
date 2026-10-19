import { z } from 'zod';

const id = z.string().uuid();
export const AccountPreferencesSchema = z.object({
  locale: z.enum(['en']).default('en'),
  timezone: z.string().min(1).max(100).refine(value => {
    try { new Intl.DateTimeFormat('en', { timeZone: value }); return true; } catch { return false; }
  }, 'Use a valid IANA timezone').default('UTC'),
  notifications: z.object({
    production_completed: z.boolean(), operation_failed: z.boolean(), product_updates: z.boolean(),
    approvals_requested: z.boolean().default(true), change_propagation_done: z.boolean().default(true),
    budget_thresholds: z.boolean().default(true), email_enabled: z.boolean().default(false),
    quiet_hours: z.object({enabled: z.boolean(), start: z.string().regex(/^\d{2}:\d{2}$/), end: z.string().regex(/^\d{2}:\d{2}$/)}).strict().default({enabled: false, start: '22:00', end: '08:00'}),
    batching: z.enum(['immediate', 'hourly', 'daily']).default('immediate'),
  }).strict().default({ production_completed: true, operation_failed: true, product_updates: false, approvals_requested: true, change_propagation_done: true, budget_thresholds: true, email_enabled: false, quiet_hours: {enabled: false, start: '22:00', end: '08:00'}, batching: 'immediate' }),
}).strict();
export const AccountSettingsUpdateSchema = z.object({
  expected_revision_id: id,
  display_name: z.string().trim().min(1).max(120),
  preferences: AccountPreferencesSchema,
}).strict();
export const LegalAcceptanceInputSchema = z.object({
  document_id: id, content_hash: z.string().regex(/^[a-f0-9]{64}$/), accepted: z.literal(true),
}).strict();
export const ConsentDecisionSchema = z.object({
  purpose: z.enum(['training', 'diagnostics', 'marketing']),
  decision: z.enum(['granted', 'withdrawn']),
  document_id: id.optional(),
}).strict().superRefine((value, ctx) => {
  if (value.decision === 'granted' && !value.document_id) ctx.addIssue({ code: z.ZodIssueCode.custom, path: ['document_id'], message: 'A published purpose notice is required to grant consent' });
});
export const LibrarySaveSchema = z.object({
  project_id: id, entity_id: id, expected_revision_id: id,
  rights_note: z.string().trim().min(1).max(4000),
}).strict();
export const LibraryImportSchema = z.object({
  resource_id: id, expected_revision_id: id,
  display_name: z.string().trim().min(1).max(160),
  fields: z.array(z.enum(['aliases', 'summary', 'appearance', 'voice'])).max(4).refine(fields => new Set(fields).size === fields.length, 'Choose each field only once'),
  mode: z.enum(['fork', 'pin']).default('fork'),
}).strict();
export const ProjectDeletionSchema = z.object({
  expected_revision_id: id, confirmation_name: z.string().min(1).max(120),
}).strict();
export const PlatformRoleSchema = z.enum(['member','beta','promoter','it','admin','super_admin']);
export type PlatformRole = z.infer<typeof PlatformRoleSchema>;
export function hasPlatformPermission(roles: readonly PlatformRole[], permission: 'admin' | 'operations' | 'promotions'): boolean {
  if (roles.includes('super_admin') || roles.includes('admin')) return true;
  return permission === 'operations' ? roles.includes('it') : permission === 'promotions' && roles.includes('promoter');
}
