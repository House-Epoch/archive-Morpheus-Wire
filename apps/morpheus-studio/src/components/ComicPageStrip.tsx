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
// Pages render 9:16 — the proportions they were drawn at (RESOLUTION_SPECS
// "comic_page" in pipeline/handlers/models.py) and the proportions they print
// at. Sizing them 16:9 like a frame would letterbox every page in the strip.

import { useMemo } from 'react';
import { BookOpen, ChevronDown, ChevronUp } from 'lucide-react';

import { useMorpheusStore } from '../store';
import {
  COMPACT_PAGE_HEIGHT,
  EXPANDED_PAGE_HEIGHT,
  comicStripMeta,
  orderComicPages,
  pageWidthForHeight,
} from '../lib/comicPageStrip';

export function ComicPageStrip() {
  const {
    comicPages,
    isTimelineCollapsed,
    setIsTimelineCollapsed,
    isTimelineExpanded,
    setIsTimelineExpanded,
    setActiveTab,
  } = useMorpheusStore();

  const pages = useMemo(() => orderComicPages(comicPages), [comicPages]);
  const pageHeight = isTimelineExpanded ? EXPANDED_PAGE_HEIGHT : COMPACT_PAGE_HEIGHT;
  const pageWidth = pageWidthForHeight(pageHeight);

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
      </div>

      {!isTimelineCollapsed && (
        <div className="comic-page-strip-rail" data-testid="comic-page-strip-rail">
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
                  className="comic-page-strip-item"
                  data-testid={`comic-page-${page.id}`}
                  data-page-status={page.status}
                  title={`Page ${page.number}`}
                  // The strip is a jump-to control: the Pages tab is where a
                  // page is actually reviewed at size.
                  onClick={() => setActiveTab('pages')}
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
