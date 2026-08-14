import { describe, expect, it } from 'vitest';
import {
  pendingStateCount,
  pendingUploadsForProject,
  referenceUploadLockTitle,
  type PendingReferenceUpload,
} from './referenceUploads';

function upload(overrides: Partial<PendingReferenceUpload> = {}): PendingReferenceUpload {
  return {
    id: 'reference-upload:project_1:cast_1:base',
    projectId: 'project_1',
    entityId: 'cast_1',
    label: 'Nadia',
    stateCount: 1,
    ...overrides,
  };
}

describe('pendingUploadsForProject', () => {
  it('scopes the lock to one project', () => {
    const uploads = [
      upload({ id: 'a', projectId: 'project_1' }),
      upload({ id: 'b', projectId: 'project_2' }),
    ];
    expect(pendingUploadsForProject(uploads, 'project_1').map((item) => item.id)).toEqual(['a']);
    expect(pendingUploadsForProject(uploads, 'project_2').map((item) => item.id)).toEqual(['b']);
  });

  it('locks nothing without a project — a home surface has no gate to hold', () => {
    expect(pendingUploadsForProject([upload()], null)).toEqual([]);
    expect(pendingUploadsForProject(undefined, 'project_1')).toEqual([]);
  });
});

describe('pendingStateCount', () => {
  it('counts the state cards a fan-out is still writing', () => {
    expect(pendingStateCount([upload({ stateCount: 5 }), upload({ id: 'b', stateCount: 2 })])).toBe(7);
  });

  it('floors a malformed count at the card that was dropped on', () => {
    expect(pendingStateCount([upload({ stateCount: 0 })])).toBe(1);
  });
});

describe('referenceUploadLockTitle', () => {
  it('is empty when nothing is in flight, so no lock copy can leak', () => {
    expect(referenceUploadLockTitle([])).toBe('');
  });

  it('names the single upload it is waiting on', () => {
    expect(referenceUploadLockTitle([upload({ label: 'Nadia — casual' })])).toBe(
      'Uploading Nadia — casual — approve unlocks when the upload finishes',
    );
  });

  it('reports the state cards when one drop occupies a whole branch', () => {
    expect(referenceUploadLockTitle([upload({ stateCount: 6 })])).toContain('(6 state cards)');
  });

  it('counts uploads rather than naming them once there are several', () => {
    const title = referenceUploadLockTitle([upload(), upload({ id: 'b', label: 'Rook' })]);
    expect(title).toContain('Uploading 2 references');
    // Two single-card uploads: the state count adds nothing the count did not.
    expect(title).not.toContain('state cards');
  });
});
