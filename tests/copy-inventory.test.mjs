import test from 'node:test';
import assert from 'node:assert/strict';
import { inventory } from '../scripts/copy-inventory.mjs';
import { validateChromeCopy } from '../src/design/foundations/copyValidator.mjs';

// PLAN-022 T-17 / T42: every product-chrome string under src/ (JSX text and title, placeholder, aria-label, alt, label), not a
// fixed list of files, passes the zero ghost copy and legacy wallet rules. A regex cannot certify copy on its own; this guards
// against reintroducing what review removed.
test('every chrome string under src/ passes the zero ghost copy and wallet rules', () => {
  const rows = inventory();
  assert.ok(rows.length > 500, 'inventory found the Studio chrome');
  const { violations } = validateChromeCopy(rows.map(r => ({ text: r.text, location: `${r.file}:${r.line}` })));
  assert.deepEqual(violations, []);
});

test('no placeholder plants an example prompt', () => {
  const planted = inventory().filter(r => r.kind === 'placeholder' && /^(e\.g\.|for example)/i.test(r.text));
  assert.deepEqual(planted, []);
});
