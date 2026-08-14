// The Pages tab lettering row's class names must exist in the stylesheet.
//
// Pages used to be a 4-up card grid whose .storyboard-card* names were
// missing from App.css, so "Page {number}" + "{n} panels" read as
// "Page 11 panels". It is now a lettering row (art + dlg_ list) so the
// balloons can be checked against the drawn page.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = join(__dirname, '..');
const css = readFileSync(join(SRC, 'App.css'), 'utf8');
const detailPanel = readFileSync(join(__dirname, 'DetailPanel.tsx'), 'utf8');

/** Class names the Pages tab lettering row renders with. */
const PAGE_ROW_CLASSES = [
  'comic-pages-lettering',
  'comic-page-lettering-row',
  'comic-page-lettering-art',
  'storyboard-card-label',
];

describe('comic page card styling', () => {
  it.each(PAGE_ROW_CLASSES)('defines a rule for .%s', (className) => {
    // Match the selector at a rule boundary so `.storyboard-card` does not
    // count `.storyboard-card-label` as its definition.
    const selector = new RegExp(`\\.${className}(?![\\w-])`);
    expect(selector.test(css)).toBe(true);
  });

  it('still renders those classes, so the test tracks the real markup', () => {
    for (const className of PAGE_ROW_CLASSES) {
      expect(detailPanel).toMatch(new RegExp(`\\b${className}(?![\\w-])`));
    }
  });

  it('captions a page with one short line and nothing else', () => {
    // The panel count that used to sit beside the number is on the art's
    // tooltip and under the page in the lightbox instead.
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

  it('lists lettered lines beside the page, not in a card grid', () => {
    // Pages is the check surface for balloons. A 4-up grid hid the lines
    // that used to live only in reports/.
    expect(detailPanel).toMatch(/className="comic-pages-lettering"/);
    expect(detailPanel).toMatch(/className="comic-page-dialogue"/);
    expect(detailPanel).not.toMatch(/className="storyboard-grid comic-pages-grid"/);
    const row = css.slice(css.indexOf('.comic-page-lettering-row'));
    const block = row.slice(0, row.indexOf('}'));
    expect(block).toMatch(/grid-template-columns:/);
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
