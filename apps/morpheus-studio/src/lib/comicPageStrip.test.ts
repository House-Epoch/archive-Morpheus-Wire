import { describe, expect, it } from 'vitest';

import {
  comicStripMeta,
  orderComicPages,
  pageWidthForHeight,
} from '../lib/comicPageStrip';
import { showsComicPageStrip } from '../lib/projectScopes';
import type { ComicPage } from '../types';

function page(overrides: Partial<ComicPage> & { id: string; number: number }): ComicPage {
  return {
    sceneId: 'scene_1',
    sequence: overrides.number,
    frameIds: [],
    beatIds: [],
    imageUrl: null,
    thumbnailUrl: null,
    imagePath: '',
    status: 'pending',
    ...overrides,
  };
}

describe('pageWidthForHeight', () => {
  // A page is generated at 2:3 (RESOLUTION_SPECS "comic_page") — the portrait
  // GPT Image 2 offers. Sizing the tile like a 16:9 frame would letterbox
  // every page in the strip; sizing it at the old 3:4 now crops it.
  it('derives a portrait width from the rail height', () => {
    expect(pageWidthForHeight(150)).toBe(100);
    expect(pageWidthForHeight(90)).toBe(60);
  });

  it('is always narrower than it is tall', () => {
    for (const height of [64, 92, 156, 240]) {
      expect(pageWidthForHeight(height)).toBeLessThan(height);
    }
  });
});

describe('orderComicPages', () => {
  it('reads in page-number order, not array order', () => {
    const ordered = orderComicPages([
      page({ id: 'c', number: 3 }),
      page({ id: 'a', number: 1 }),
      page({ id: 'b', number: 2 }),
    ]);

    expect(ordered.map((item) => item.id)).toEqual(['a', 'b', 'c']);
  });

  it('breaks a tie on sequence so the order is stable', () => {
    const ordered = orderComicPages([
      page({ id: 'second', number: 1, sequence: 2 }),
      page({ id: 'first', number: 1, sequence: 1 }),
    ]);

    expect(ordered.map((item) => item.id)).toEqual(['first', 'second']);
  });

  it('does not mutate the input', () => {
    const input = [page({ id: 'b', number: 2 }), page({ id: 'a', number: 1 })];
    orderComicPages(input);
    expect(input.map((item) => item.id)).toEqual(['b', 'a']);
  });
});

describe('comicStripMeta', () => {
  it('counts only the pages actually drawn', () => {
    const pages = [
      page({ id: 'a', number: 1, imageUrl: '/a.png' }),
      page({ id: 'b', number: 2, thumbnailUrl: '/b_thumb.png' }),
      page({ id: 'c', number: 3 }),
    ];

    expect(comicStripMeta(pages)).toBe('2 of 3 pages drawn');
  });

  it('says so plainly when nothing has rendered', () => {
    expect(comicStripMeta([])).toBe('No pages yet');
  });

  it('reads naturally for a single page', () => {
    expect(comicStripMeta([page({ id: 'a', number: 1, imageUrl: '/a.png' })]))
      .toBe('1 of 1 page drawn');
  });
});

describe('showsComicPageStrip', () => {
  it('replaces the video timeline for a comic-only project', () => {
    expect(showsComicPageStrip(['comic'])).toBe(true);
  });

  it('keeps the video timeline for every other scope', () => {
    for (const scope of ['film', 'short_story', 'trailer'] as const) {
      expect(showsComicPageStrip([scope])).toBe(false);
    }
  });

  it('keeps the video timeline for a mix that still renders clips', () => {
    // A legacy multi-scope row that includes film has real clips to lay out on
    // a time axis; the page strip would drop them.
    expect(showsComicPageStrip(['comic', 'film'])).toBe(false);
  });

  it('keeps the video timeline when the scope is unknown', () => {
    expect(showsComicPageStrip(null)).toBe(false);
    expect(showsComicPageStrip([])).toBe(false);
  });

  it('ignores casing and padding', () => {
    expect(showsComicPageStrip([' Comic ' as never])).toBe(true);
  });
});
