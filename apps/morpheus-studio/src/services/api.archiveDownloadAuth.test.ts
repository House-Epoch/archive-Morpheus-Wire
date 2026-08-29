// Every downloadable file the Output tab offers has to carry its access token.
//
// The gateway authenticates with a bearer token, not a cookie. `OutputTab`
// downloads a deliverable with a bare `fetch(item.url)` — it needs the blob so
// it can name the file — which sends no Authorization header, so the ONLY
// thing making these requests authenticated is the `?access_token=` that
// `normalizeAssetUrl` -> `withAccessTokenQuery` appends. That in turn happens
// only for paths `shouldAttachAccessToken` recognises.
//
// The allowlist had two storyboard routes in it. `web/routes/frame_review.py`
// had since added three more archives, and every one of them 401'd: live
// 2026-08-08, a finished 23-page issue showed a red `HTTP 401` in place of its
// pages ZIP, and `video/clips.zip` and `bible/entities.zip` were broken the
// same way with nobody having reported them.
//
// The coverage test below is the point of this file. Bugs of this shape are
// invisible in review — the route is added correctly, the read model links to
// it correctly, and the thing that breaks is a list in a different language in
// a different directory.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { PROJECT_ARCHIVE_ENDPOINTS, shouldAttachAccessToken } from './api';

const REPO = join(__dirname, '..', '..', '..', '..');
const routes = readFileSync(join(REPO, 'web', 'routes', 'frame_review.py'), 'utf8');

/** `/api/projects/{project_id}/<tail>` archive routes the gateway serves. */
function declaredArchiveRoutes(): string[] {
  const pattern =
    /@router\.get\(\s*["']\/api\/projects\/\{project_id\}\/([^"']+\.(?:zip|pdf|mp4))["']/g;
  return [...routes.matchAll(pattern)].map((match) => match[1]);
}

describe('project archive downloads carry their access token', () => {
  it('finds the archive routes it is asserting against', () => {
    // A regex that silently matched nothing would make every assertion below
    // vacuously pass, which is exactly the failure mode being guarded.
    expect(declaredArchiveRoutes().length).toBeGreaterThanOrEqual(5);
  });

  it('authenticates the authored script download', () => {
    expect(
      shouldAttachAccessToken(
        new URL('https://studio.test/api/projects/proj_1/script.md'),
      ),
    ).toBe(true);
  });

  it.each(PROJECT_ARCHIVE_ENDPOINTS)('attaches the token to /%s', (endpoint) => {
    const url = new URL(`https://studio.test/api/projects/proj_1/${endpoint}`);
    expect(shouldAttachAccessToken(url)).toBe(true);
  });

  it.each(PROJECT_ARCHIVE_ENDPOINTS)(
    'attaches the token to the runtime-scoped /%s',
    (endpoint) => {
      // Project runtimes are reached through /runtime/<id>/... and download
      // the same deliverables.
      const url = new URL(`https://studio.test/runtime/pod_7/api/projects/proj_1/${endpoint}`);
      expect(shouldAttachAccessToken(url)).toBe(true);
    },
  );

  it('covers every archive route the gateway declares', () => {
    const declared = declaredArchiveRoutes();
    const missing = declared.filter(
      (endpoint) =>
        !shouldAttachAccessToken(
          new URL(`https://studio.test/api/projects/proj_1/${endpoint}`),
        ),
    );
    // A route added without an entry here downloads as HTTP 401 and nothing
    // else in the build says so.
    expect(missing).toEqual([]);
  });

  it('does not hand the token to an arbitrary project path', () => {
    // The allowlist is a security boundary, not a convenience: the token goes
    // in a URL, which lands in logs and Referer headers, so it is attached to
    // named endpoints rather than to `/api/projects/**`.
    for (const path of [
      '/api/projects/proj_1/output',
      '/api/projects/proj_1/comic/pages.zip/../../secrets',
      '/api/projects/proj_1/storyboard',
      '/evil/api/projects/proj_1/comic/pages.zip',
    ]) {
      expect(shouldAttachAccessToken(new URL(`https://studio.test${path}`))).toBe(false);
    }
  });
});
