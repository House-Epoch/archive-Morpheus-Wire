import { it, expect } from 'vitest';
import { OpaqueId, mintRecordId, ProjectCreateSchema, ProjectUpdateSchema } from './index.js';
it('accepts legacy identities and native UUIDs without rewriting either', () => {
  for (const id of [mintRecordId('Project'),'00000000-0000-4000-8000-000000000001']) expect(OpaqueId.parse(id)).toBe(id);
  expect(OpaqueId.safeParse('project_unsafe').success).toBe(false);
});
it('rejects authorization injection and requires an exact revision for edits', () => {
  expect(ProjectCreateSchema.safeParse({ name: 'Story', account_id: 'forged' }).success).toBe(false);
  expect(ProjectUpdateSchema.safeParse({ name: 'Story', status: 'active' }).success).toBe(false);
});
