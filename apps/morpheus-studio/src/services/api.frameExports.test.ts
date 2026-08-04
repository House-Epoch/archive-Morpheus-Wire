import { afterEach, describe, expect, it } from 'vitest';
import API, { configureBackendBase, setApiAccessToken } from './api';

// Both Frames-tab export styles are blob endpoints the browser reaches
// directly (export wizard / Output tab hand the URL to fetch), so each one has
// to be on the access-token allowlist or the download 401s. The zip endpoint
// was already listed; the PDF is easy to add and easy to forget.
describe('frames tab export endpoints', () => {
  afterEach(() => {
    setApiAccessToken(null);
    configureBackendBase('');
  });

  it('carries the access token on both export styles', () => {
    configureBackendBase('');
    setApiAccessToken('token-123');

    expect(API.storyboard.downloadImagesZipUrl('project_a')).toContain('access_token=token-123');
    expect(API.storyboard.downloadStoryboardPdfUrl('project_a')).toContain('access_token=token-123');
  });

  it('routes both export styles to the project runtime', () => {
    configureBackendBase('/runtime/project_a');

    expect(API.storyboard.downloadImagesZipUrl('project_b')).toContain(
      '/runtime/project_b/api/projects/project_b/storyboard/images.zip',
    );
    expect(API.storyboard.downloadStoryboardPdfUrl('project_b')).toContain(
      '/runtime/project_b/api/projects/project_b/storyboard/storyboard.pdf',
    );
  });
});
