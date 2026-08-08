// The comic page card's class names must actually exist in the stylesheet.
//
// The Pages grid referenced .storyboard-card, .storyboard-card-label and
// .storyboard-card-sub — none of which were ever added to App.css. The frames
// grid beside it uses .storyboard-panel*, which is fully styled, so the
// mismatch was invisible in review.
//
// With no rules, the card was a bare button and the nested sub-label rendered
// inline immediately after the page number. JSX drops the whitespace between
// an expression and a following element, so "Page {number}" + "{n} panels"
// came out as "Page 11 panels" / "Page 23 panels" — which reads as a wrong
// page number, not as two labels that lost their separator. (Page 1 has 1
// panel, page 2 has 3, page 3 has 4.)

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = join(__dirname, '..');
const css = readFileSync(join(SRC, 'App.css'), 'utf8');
const detailPanel = readFileSync(join(__dirname, 'DetailPanel.tsx'), 'utf8');

/** Class names the comic page card renders with. */
const PAGE_CARD_CLASSES = [
  'storyboard-card',
  'storyboard-card-label',
];

describe('comic page card styling', () => {
  it.each(PAGE_CARD_CLASSES)('defines a rule for .%s', (className) => {
    // Match the selector at a rule boundary so `.storyboard-card` does not
    // count `.storyboard-card-label` as its definition.
    const selector = new RegExp(`\\.${className}(?![\\w-])`);
    expect(selector.test(css)).toBe(true);
  });

  it('still renders those classes, so the test tracks the real markup', () => {
    for (const className of PAGE_CARD_CLASSES) {
      // Matched as a class token rather than as a quoted attribute: the card's
      // class list is a template literal now, because it carries `is-selected`
      // when the strip is pointed at that page.
      expect(detailPanel).toMatch(new RegExp(`\\b${className}(?![\\w-])`));
    }
  });

  it('captions a page with one short line and nothing else', () => {
    // `.detail-content` is 360px tall and the page image alone is 360px, so
    // every row the caption takes is a row of artwork pushed off screen. The
    // panel count that used to sit beside the number is on the card's tooltip
    // and under the page in the lightbox instead.
    expect(detailPanel).not.toContain('storyboard-card-sub');
    expect(detailPanel).toMatch(
      /className="storyboard-card-label">Page \{page\.number\}<\/span>/,
    );
    const label = css.slice(css.indexOf('.storyboard-card-label'));
    const block = label.slice(0, label.indexOf('}'));
    expect(block).toMatch(/white-space:\s*nowrap/);
    // A caption taller than a line is the thing this guards against, so only
    // the VERTICAL padding is bounded — the horizontal inset costs no height.
    const padding = (block.match(/padding:\s*([^;]+);/)?.[1] ?? '').trim().split(/\s+/);
    const [top = '', right = '', bottom = top] = padding;
    void right;
    for (const side of [top, bottom]) {
      expect(Number.parseFloat(side)).toBeLessThanOrEqual(6);
    }
  });

  it('shows a page at the proportions it was drawn', () => {
    // 2:3 — the portrait GPT Image 2 offers, and what RESOLUTION_SPECS
    // "comic_page" asks for. The tile said 3:4, the US trim this lane wanted
    // before the model that draws it turned out not to take that ratio, so the
    // grid disagreed with the render (and with lib/comicPageStrip.ts, which
    // had already been corrected). A tile that disagrees with the render
    // letterboxes or pillarboxes every page in it.
    const img = css.slice(css.indexOf('.storyboard-card img'));
    const block = img.slice(0, img.indexOf('}'));
    expect(block).toMatch(/aspect-ratio:\s*2\s*\/\s*3/);
  });

  it('runs narrower columns than the frames grid it shares a class with', () => {
    // A 2:3 tile at the frames grid's width is 405px tall in a 360px panel, so
    // the aspect correction only helps if the tile narrows with it. Without
    // this the page ends up LESS visible than it was at the wrong aspect.
    expect(detailPanel).toMatch(/className="storyboard-grid comic-pages-grid"/);
    const grid = css.slice(css.indexOf('.comic-pages-grid'));
    const block = grid.slice(0, grid.indexOf('}'));
    const columns = Number(block.match(/repeat\((\d+),/)?.[1]);
    expect(columns).toBeGreaterThanOrEqual(4);
  });

  it('agrees with the strip about the page aspect', () => {
    // Two surfaces drawing the same object from two different constants is
    // how they came to disagree in the first place.
    const strip = readFileSync(join(SRC, 'lib', 'comicPageStrip.ts'), 'utf8');
    const aspectW = strip.match(/PAGE_ASPECT_W\s*=\s*(\d+)/)?.[1];
    const aspectH = strip.match(/PAGE_ASPECT_H\s*=\s*(\d+)/)?.[1];
    expect([aspectW, aspectH]).toEqual(['2', '3']);
  });
});
