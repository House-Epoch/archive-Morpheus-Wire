// Layout and ordering for the comic scope's timeline.
//
// Separate from the component so fast refresh keeps working (a module that
// exports both a component and plain helpers loses it), and so the geometry is
// testable without rendering.

import type { ComicPage } from '../types';

// Height is the fixed dimension — the rail is a horizontal scroller — so width
// follows from the page aspect rather than the other way round.
export const COMPACT_PAGE_HEIGHT = 92;
export const EXPANDED_PAGE_HEIGHT = 156;

// A comic page is generated at 3:4 and printed at 3:4
// (RESOLUTION_SPECS "comic_page", pipeline/handlers/models.py). Sizing it like
// a 16:9 frame would letterbox every page in the strip, and the older 9:16
// tile pillarboxed it.
const PAGE_ASPECT_W = 3;
const PAGE_ASPECT_H = 4;

export function pageWidthForHeight(height: number): number {
  return Math.round((height * PAGE_ASPECT_W) / PAGE_ASPECT_H);
}

/** Reading order: page number, with the stable sequence as the tiebreak. */
export function orderComicPages(pages: readonly ComicPage[]): ComicPage[] {
  return [...pages].sort(
    (a, b) => (a.number - b.number) || (a.sequence - b.sequence),
  );
}

/** "12 of 22 pages drawn", or the honest empty state before any render lands. */
export function comicStripMeta(pages: readonly ComicPage[]): string {
  if (!pages.length) return 'No pages yet';
  const drawn = pages.filter((page) => Boolean(page.imageUrl || page.thumbnailUrl)).length;
  return `${drawn} of ${pages.length} page${pages.length === 1 ? '' : 's'} drawn`;
}
