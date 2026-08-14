// The timeline for a comic.
//
// TimelineBar is a *video* timeline: thumbnail width is duration x
// PX_PER_SECOND, and it carries clip segments, drag-resize, extend/trim, and a
// clip modal. A comic page has no duration and no clip — Story Atom's `pages`
// phase replaced beats and frames for that scope, so the page is the render
// unit and the strip is an ordered sequence of drawn pages, not a time axis.
// Bending the video component around that would mean threading "no duration"
// through every one of those paths; a comic strip is a different object, so it
// gets its own component and shares only the chrome.
//
// Pages render 3:4 — the proportions they were drawn at (RESOLUTION_SPECS
// "comic_page" in pipeline/handlers/models.py) and the proportions they print
// at. Sizing them 16:9 like a frame would letterbox every page in the strip.

import { useCallback, useEffect, useMemo, useRef } from 'react';
import { BookOpen, ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from 'lucide-react';

import { useMorpheusStore } from '../store';
import {
  COMPACT_PAGE_HEIGHT,
  EXPANDED_PAGE_HEIGHT,
  comicStripMeta,
  orderComicPages,
  pageWidthForHeight,
} from '../lib/comicPageStrip';
import { useWindowSize } from '../hooks/useWindowSize';

export function ComicPageStrip() {
  const {
    comicPages,
    isTimelineCollapsed,
    setIsTimelineCollapsed,
    isTimelineExpanded,
    setIsTimelineExpanded,
    setActiveTab,
    selectedComicPageId,
    setSelectedComicPageId,
  } = useMorpheusStore();

  const pages = useMemo(() => orderComicPages(comicPages), [comicPages]);
  // Set inline, so App.css cannot reach it — the short-viewport block that
  // trims this strip on a laptop had no effect on the page thumbnails. Same
  // 820px threshold as that media query.
  const { height: windowHeight } = useWindowSize();
  const compactPageHeight = windowHeight <= 820 ? 74 : COMPACT_PAGE_HEIGHT;
  const pageHeight = isTimelineExpanded ? EXPANDED_PAGE_HEIGHT : compactPageHeight;
  const pageWidth = pageWidthForHeight(pageHeight);

  const railRef = useRef<HTMLDivElement | null>(null);
  const selectedIndex = pages.findIndex((page) => page.id === selectedComicPageId);

  // Open a page: point the strip at it and put the operator where the page is
  // actually readable. Selecting without switching tabs would leave the click
  // with nothing to show; switching without selecting is what this strip used
  // to do, and it landed you on page 1 no matter which page you clicked.
  const openPage = useCallback(
    (pageId: string) => {
      setSelectedComicPageId(pageId);
      setActiveTab('pages');
    },
    [setSelectedComicPageId, setActiveTab],
  );

  // Step through the issue. With nothing selected yet, forward opens the first
  // page and back opens the last, so the control does something on first press
  // instead of needing a click into the rail first.
  const stepPage = useCallback(
    (delta: number) => {
      if (!pages.length) return;
      const next =
        selectedIndex < 0
          ? (delta > 0 ? 0 : pages.length - 1)
          : selectedIndex + delta;
      const page = pages[next];
      if (!page) return;
      openPage(page.id);
    },
    [pages, selectedIndex, openPage],
  );

  // Keep the pointed-at page inside the horizontal scroller. A 23-page issue
  // runs well past the rail, so stepping past the edge would otherwise move a
  // selection the operator cannot see.
  useEffect(() => {
    if (!selectedComicPageId) return;
    // Matched on the dataset rather than interpolated into a selector: page
    // ids come from the graph, and a selector needs CSS.escape to take one
    // safely — which is not defined everywhere this renders.
    const item = Array.from(
      railRef.current?.querySelectorAll<HTMLElement>('[data-page-id]') ?? [],
    ).find((node) => node.dataset.pageId === selectedComicPageId);
    item?.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
  }, [selectedComicPageId]);

  const atStart = selectedIndex === 0;
  const atEnd = selectedIndex >= 0 && selectedIndex === pages.length - 1;

  return (
    <div
      className={`timeline-bar comic-page-strip ${isTimelineCollapsed ? 'collapsed' : ''}`.trim()}
      data-testid="comic-page-strip"
    >
      <div className="timeline-bar-header">
        <div className="timeline-bar-side timeline-bar-side-left">
          <button
            type="button"
            className="timeline-header-btn"
            aria-label={isTimelineCollapsed ? 'Expand pages' : 'Collapse pages'}
            title={isTimelineCollapsed ? 'Expand pages' : 'Collapse pages to a bar'}
            onClick={() => {
              if (isTimelineCollapsed) {
                setIsTimelineCollapsed(false);
              } else {
                setIsTimelineCollapsed(true);
                setIsTimelineExpanded(false);
              }
            }}
          >
            {isTimelineCollapsed ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
          <span className="timeline-bar-title">Pages</span>
          <span className="timeline-bar-meta">{comicStripMeta(pages)}</span>
        </div>
        {/* Page-to-page stepping. The video timeline this strip replaces has
            always carried prev/next (stepPlayableClip); a comic had no
            equivalent, so the only way through an issue was to hunt for the
            right thumbnail in the rail. */}
        {!isTimelineCollapsed && pages.length > 1 ? (
          <div className="timeline-bar-side timeline-bar-side-right">
            <button
              type="button"
              className="timeline-clip-nav-btn"
              data-testid="comic-page-prev"
              onClick={() => stepPage(-1)}
              disabled={atStart}
              aria-label="Previous page"
              title="Previous page"
            >
              <ChevronLeft size={16} />
            </button>
            <span className="comic-page-strip-position">
              {selectedIndex >= 0 ? `${selectedIndex + 1} / ${pages.length}` : `${pages.length} pages`}
            </span>
            <button
              type="button"
              className="timeline-clip-nav-btn"
              data-testid="comic-page-next"
              onClick={() => stepPage(1)}
              disabled={atEnd}
              aria-label="Next page"
              title="Next page"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        ) : null}
      </div>

      {!isTimelineCollapsed && (
        <div
          className="comic-page-strip-rail"
          data-testid="comic-page-strip-rail"
          ref={railRef}
        >
          {pages.length === 0 ? (
            <p className="comic-page-strip-empty">
              Pages appear here once the issue renders.
            </p>
          ) : (
            pages.map((page) => {
              const src = page.thumbnailUrl || page.imageUrl;
              return (
                <button
                  key={page.id}
                  type="button"
                  className={`comic-page-strip-item ${
                    page.id === selectedComicPageId ? 'is-selected' : ''
                  }`.trim()}
                  data-testid={`comic-page-${page.id}`}
                  data-page-id={page.id}
                  data-page-status={page.status}
                  aria-current={page.id === selectedComicPageId ? 'true' : undefined}
                  title={`Page ${page.number}`}
                  // The strip is a jump-to control: the Pages tab is where a
                  // page is actually reviewed at size. It has to carry WHICH
                  // page across, or every thumbnail in the rail lands on the
                  // same place.
                  onClick={() => openPage(page.id)}
                >
                  <span
                    className="comic-page-strip-thumb"
                    style={{ width: `${pageWidth}px`, height: `${pageHeight}px` }}
                  >
                    {src ? (
                      <img src={src} alt={`Page ${page.number}`} loading="lazy" />
                    ) : (
                      <span className="comic-page-strip-placeholder" aria-hidden="true">
                        <BookOpen size={16} />
                      </span>
                    )}
                  </span>
                  <span className="comic-page-strip-number">{page.number}</span>
                </button>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}
