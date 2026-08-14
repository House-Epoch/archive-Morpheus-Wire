import { describe, expect, it } from 'vitest';
import {
  MEDIA_ENTITY_THUMBNAIL_TRANSFORM,
  MEDIA_PREVIEW_TRANSFORM,
  projectThumbnailProxyUrl,
} from './api';

describe('project thumbnail proxy routing', () => {
  it('rewrites a project file URL to the immutable gateway preview profile', () => {
    const result = projectThumbnailProxyUrl(
      'https://app.test/runtime/project_a/api/projects/project_a/file/frames/composed/frame_1.png?v=42',
      MEDIA_PREVIEW_TRANSFORM,
    );
    const parsed = new URL(result!);

    expect(parsed.pathname).toBe(
      '/runtime/project_a/api/projects/project_a/thumbnail/frames/composed/frame_1.png',
    );
    expect(Object.fromEntries(parsed.searchParams)).toMatchObject({
      v: '42',
      w: '960',
      h: '540',
      fit: 'inside',
      format: 'webp',
      q: '80',
    });
  });

  it('overrides an existing server thumbnail profile for the requested surface', () => {
    const result = projectThumbnailProxyUrl(
      'https://app.test/api/projects/project_a/thumbnail/cast/hero.png?w=200&h=113&fit=cover&format=webp&q=82',
      MEDIA_ENTITY_THUMBNAIL_TRANSFORM,
    );
    const parsed = new URL(result!);

    expect(parsed.pathname).toContain('/thumbnail/cast/hero.png');
    expect(parsed.searchParams.get('w')).toBe('320');
    expect(parsed.searchParams.get('h')).toBe('320');
    expect(parsed.searchParams.get('fit')).toBe('inside');
    expect(parsed.searchParams.get('q')).toBe('75');
  });

  it('does not route video or non-project assets through the image proxy', () => {
    expect(
      projectThumbnailProxyUrl(
        'https://app.test/api/projects/project_a/file/video/clips/clip.mp4',
        MEDIA_PREVIEW_TRANSFORM,
      ),
    ).toBeUndefined();
    expect(
      projectThumbnailProxyUrl('https://cdn.test/reference.png', MEDIA_PREVIEW_TRANSFORM),
    ).toBeUndefined();
  });
});
