import { describe, expect, it } from 'vitest';
import type { Project } from '../types';
import { mergeProjectListMetadata, mergeProjectMetadata } from './projectMetadata';

const current = { id: 'project_01j00000000000000000000000', name: 'Accepted name', metadataRevision: 8,
  progress: 30, updatedAt: new Date('2026-10-08T12:00:00Z') } as Project;

describe('metadata revision is separate from workflow projections', () => {
  it.each([undefined, null, 7, 8])('does not roll back an accepted name when an older or unversioned projection arrives (%s)', revision => {
    const incoming = { ...current, name: 'Old scaffold name', metadataRevision: revision, progress: 53 } as Project;
    const merged = mergeProjectMetadata(current, incoming);
    expect(merged.name).toBe('Accepted name');
    expect(merged.metadataRevision).toBe(8);
    expect(merged.progress).toBe(53);
    expect(mergeProjectListMetadata([current], [incoming])).toEqual([merged]);
  });

  it('accepts a newer canonical metadata revision', () => {
    const newer = { ...current, name: 'Later name', metadataRevision: 9 };
    expect(mergeProjectMetadata(current, newer)).toEqual(newer);
  });

  it('does not import cloud name authority into a local card with the same canonical ID', () => {
    const local = { ...current, name: 'Saved local title', localPath: 'C:\\MorpheusFixture', metadataRevision: 2 };
    expect(mergeProjectListMetadata([current], [local])).toEqual([local]);
    expect(mergeProjectListMetadata([local], [current])).toEqual([current]);
  });
});
