import { describe, expect, it } from 'vitest';
import {
  assetKindForRelativePath,
  configureBackendBase,
  markProjectRuntimeSelectStarted,
  normalizeAssetUrl,
} from './api';

describe('project-scoped media routing', () => {
  it('derives the runtime from the asset endpoint instead of a stale selected runtime', () => {
    configureBackendBase('/runtime/project_a');

    const normalized = normalizeAssetUrl(
      '/api/projects/project_b/file/frames/composed/frame_1.png',
    );

    expect(normalized).toContain(
      '/runtime/project_b/api/projects/project_b/file/frames/composed/frame_1.png',
    );
    expect(normalized).not.toContain('/runtime/project_a/api/projects/project_b/');
  });

  it('optimistically binds the runtime when a new project selection starts', () => {
    configureBackendBase('/runtime/project_a');
    markProjectRuntimeSelectStarted('project_b');

    const normalized = normalizeAssetUrl('/api/projects/project_b/file/video/clip_1.webm');

    expect(normalized).toContain('/runtime/project_b/api/projects/project_b/file/video/clip_1.webm');
  });

  it('routes project covers from reports/ through the cover project runtime, not a stale base', () => {
    configureBackendBase('/runtime/project_a');

    const normalized = normalizeAssetUrl(
      '/api/projects/project_b/file/reports/project_cover.png',
    );

    expect(normalized).toContain(
      '/runtime/project_b/api/projects/project_b/file/reports/project_cover.png',
    );
    expect(normalized).not.toContain('/runtime/project_a/api/projects/project_b/');
  });

  it('does not classify arbitrary report images as the canonical cover', () => {
    expect(assetKindForRelativePath('reports/project_cover.png')).toBe('covers');
    expect(assetKindForRelativePath('reports/uploaded.png')).toBeNull();
    expect(assetKindForRelativePath('reports/project_cover_meta.json')).toBeNull();
  });
});
