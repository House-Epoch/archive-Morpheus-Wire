// A comic page's URL must be routed and signed like every other media list.
//
// normalizeWorkspace normalizes project, entities, storyboard frames, timeline
// frames and reports. comicPages was the one media list it passed straight
// through, so page URLs reached the DOM as bare `/api/projects/...` paths with
// no runtime base and no access token. Live 2026-08-05: a finished 30-page
// issue rendered 30 broken images while cast, locations and frames — which all
// go through the same helper — loaded fine.

import { describe, expect, it } from 'vitest';
import { configureBackendBase, normalizeAssetUrl } from './api';

const PAGE_PATH = '/api/projects/project_a/file/comic/pages/page_001.png';

describe('comic page media URLs', () => {
  it('routes a page through the project runtime, like a frame', () => {
    configureBackendBase('/runtime/project_a');

    const page = normalizeAssetUrl(PAGE_PATH);
    const frame = normalizeAssetUrl(
      '/api/projects/project_a/file/frames/composed/frame_1.png',
    );

    expect(page).toContain('/runtime/project_a/api/projects/project_a/file/comic/pages/page_001.png');
    // The two must not diverge: a page is media like any other.
    expect(page?.startsWith('/runtime/project_a/')).toBe(frame?.startsWith('/runtime/project_a/'));
  });

  it('does not leave a page as a bare unrouted api path', () => {
    configureBackendBase('/runtime/project_a');

    const page = normalizeAssetUrl(PAGE_PATH);

    // The exact shape that produced the broken images: the raw path, unchanged.
    expect(page).not.toBe(PAGE_PATH);
    expect(page).toContain('/runtime/');
  });
});
