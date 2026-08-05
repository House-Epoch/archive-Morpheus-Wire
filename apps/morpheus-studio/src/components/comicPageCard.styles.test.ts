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
  'storyboard-card-sub',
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
      expect(detailPanel).toContain(`"${className}"`);
    }
  });

  it('separates the page number from the panel count', () => {
    // The label is a flex row; without a layout the two spans butt together.
    const label = css.slice(css.indexOf('.storyboard-card-label'));
    const block = label.slice(0, label.indexOf('}'));
    expect(block).toMatch(/display:\s*flex/);
  });

  it('shows a page at the proportions it was drawn', () => {
    // 9:16 (RESOLUTION_SPECS "comic_page"). A 16:9 tile crops panels off.
    const img = css.slice(css.indexOf('.storyboard-card img'));
    const block = img.slice(0, img.indexOf('}'));
    expect(block).toMatch(/aspect-ratio:\s*9\s*\/\s*16/);
  });
});
