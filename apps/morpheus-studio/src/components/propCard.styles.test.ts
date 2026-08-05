// A prop renders square, so its card is square.
//
// A prop's one final image is the all-states grid, and the pipeline draws that
// at 1:1 (PROP_REFERENCE_ASPECT_RATIO) because a grid of equal cells wants a
// square canvas — not the 9:16 the cast lane it rides defaults to.
//
// Populated prop cards only ever got 1:1 incidentally, from
// `.entity-card.has-image:not(.entity-card-wide)`, and empty ones got neither:
// they were sized by a 3:4 image slot plus the info block beneath it, so a
// pending prop stood taller than its rendered siblings in the same grid.
// `.entity-card-prop` pins the box for both.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = join(__dirname, '..');
const css = readFileSync(join(SRC, 'App.css'), 'utf8');

/** Every component that draws a prop card. */
const PROP_CARD_VIEWS = [
  'DetailPanel.tsx',
  'LeftPanel.tsx',
  'MainStage.tsx',
  'FeaturedDemoPreview.tsx',
];

/** The rule block for `selector`, up to its closing brace.
 *
 * Anchored to the start of a line so a compound selector does not match a
 * longer one that merely ends with it — `.entity-card-image.prop` would
 * otherwise find the `:not(.has-image)` override first. */
function ruleBlock(selector: string): string {
  const start = css.indexOf(`\n${selector} {`);
  expect(start, `${selector} is not defined in App.css`).toBeGreaterThan(-1);
  return css.slice(start, css.indexOf('}', start));
}

describe('prop card styling', () => {
  it('boxes the prop card at 1:1', () => {
    expect(ruleBlock('.entity-card-prop')).toMatch(/aspect-ratio:\s*1\s*\/\s*1/);
  });

  it('boxes the prop image slot at 1:1', () => {
    // Cast is 9:16 and locations are 16:9 — a prop must match neither.
    const block = ruleBlock('.entity-card-image.prop');
    expect(block).toMatch(/aspect-ratio:\s*1\s*\/\s*1/);
    expect(block).not.toMatch(/9\s*\/\s*16/);
  });

  it('lets the empty card fill the same box instead of growing past it', () => {
    // Without this the 3:4 slot plus the info block set the height, and a
    // pending prop rendered taller than a rendered one in the same row.
    const block = ruleBlock('.entity-card-prop:not(.has-image) .entity-card-image.prop');
    expect(block).toMatch(/aspect-ratio:\s*auto/);
    expect(block).toMatch(/flex:\s*1 1 auto/);
  });

  it.each(PROP_CARD_VIEWS)('%s tags its prop cards with the class', (view) => {
    const source = readFileSync(join(__dirname, view), 'utf8');
    expect(source).toContain('entity-card-prop');
  });
});
