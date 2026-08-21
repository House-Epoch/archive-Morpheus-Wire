import { describe, expect, it } from 'vitest';
import { configureBackendBase, normalizeAssetUrl } from './api';

const FRAME_PATH = '/api/projects/project_a/file/frames/composed/frame_1.png';

describe('normalizeAssetUrl idempotency', () => {
  // Captured live from the timeline strip: every thumbnail 404'd on a
  // src of `/runtime/<id>/runtime/<id>/api/projects/<id>/file/...`, so the
  // routing prefix had been applied twice to the same value. Normalizing an
  // already-routed URL has to be a no-op, because the render path reads
  // straight off the store and cannot tell how many times the value was
  // normalized on its way in.
  it('does not re-prefix a url it has already routed', () => {
    configureBackendBase('/runtime/project_a');

    const once = normalizeAssetUrl(FRAME_PATH);
    const twice = normalizeAssetUrl(once);

    expect(once).toContain('/runtime/project_a/api/projects/project_a/file/frames/composed/frame_1.png');
    expect(twice).toBe(once);
    expect(twice).not.toContain('/runtime/project_a/runtime/project_a/');
  });

  // The stale-runtime rebind in api.mediaRouting.test.ts must keep working:
  // an already-routed URL names its own runtime, and that binding wins over
  // whatever project happens to be selected right now.
  it('keeps an already-routed url on its own runtime, not the selected one', () => {
    configureBackendBase('/runtime/project_a');

    const routedForB = `/runtime/project_b/api/projects/project_b/file/frames/composed/frame_1.png`;

    expect(normalizeAssetUrl(routedForB)).toContain(routedForB);
    expect(normalizeAssetUrl(routedForB)).not.toContain('/runtime/project_a/runtime/project_b/');
  });
});
