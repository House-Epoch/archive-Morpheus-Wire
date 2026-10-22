import { test } from 'node:test';
import assert from 'node:assert/strict';
import { schemas } from '../src/core/tools/schemas.js';

// Story Atom owns project creation and workspace selection; Morpheus accepts its canonical project IDs at the media boundary.
test('canonical Story Atom project IDs are accepted by Morpheus media tools', () => {
  const accepted = schemas.list_media.safeParse({ project_id: 'project_julie' });
  assert.equal(accepted.success, true);
  assert.equal(accepted.data.project_id, 'project_julie');

  const uuid = schemas.list_media.safeParse({ project_id: '11111111-1111-4111-8111-111111111111' });
  assert.equal(uuid.success, false);

  const displayName = schemas.list_media.safeParse({ project_id: 'Project Julie' });
  assert.equal(displayName.success, false);
});
