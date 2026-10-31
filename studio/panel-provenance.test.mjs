import test from 'node:test';
import assert from 'node:assert/strict';
import { detailHtml } from '../src/vendor/graph-navigator/mw-panel.js';

const render = (props) => {
  const e = { id: 'n1', type: 'Character', label: 'Evan', props };
  const nav = {
    nodes: new Map([[e.id, e]]), adj: new Map(), opts: {}, mwpOpen: new Set(),
    inWindow: () => false, scopedNeighbours: () => [],
  };
  return detailHtml(nav, e, { typeHue: () => 0, looks: () => '' });
};
const kind = (html) => html.match(/<p class="mwp-kind">.*?<\/p>/s)[0];

test('panel shows an Evidence badge next to the kind', () => {
  assert.match(kind(render({ provenance: 'evidence' })), /<span class="mwp-tag" data-provenance="evidence">Evidence<\/span>/);
});
test('panel shows an Inferred badge next to the kind', () => {
  assert.match(kind(render({ provenance: 'inferred' })), /data-provenance="inferred">Inferred<\/span>/);
});
test('no badge for missing or unknown provenance, and not listed under Details', () => {
  assert.doesNotMatch(kind(render({})), /mwp-tag/);
  assert.doesNotMatch(kind(render({ provenance: '<b>x</b>' })), /mwp-tag/);
  assert.doesNotMatch(render({ provenance: 'inferred' }), /<dt>Provenance/);
});
