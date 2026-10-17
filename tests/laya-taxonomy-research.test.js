import test from 'node:test';
import assert from 'node:assert/strict';
import {TAXONOMY} from '../src/core/laya/taxonomy.js';
import {FIGMA_RESEARCH_TAXONOMY,compareTaxonomyDraft}
  from '../src/core/laya/taxonomy-research.js';

test('Figma notes are a versioned draft, not a silent canonical schema migration', () => {
  const old = JSON.parse(JSON.stringify(TAXONOMY));
  const changes = compareTaxonomyDraft();
  assert.deepEqual(changes.moved, [
    {kind:'progression',from:6,to:2},
    {kind:'ambience',from:3,to:6},
    {kind:'wardrobe',from:5,to:6},
  ]);
  assert.deepEqual(changes.added.map(x=>x.kind), [
    'time','space','genre','theme','story_time','information',
    'narrator','motif','character_interior','camera','narrative_voice',
  ]);
  assert.equal(changes.unchanged, 25);
  assert.deepEqual(changes.retired,[]);
  assert.equal(changes.policy,'research_only_no_canonical_schema_change');
  assert.deepEqual(TAXONOMY,old);
  assert.equal(FIGMA_RESEARCH_TAXONOMY[1][0],'time');
  assert.equal(FIGMA_RESEARCH_TAXONOMY[6].includes('camera'),true);
});
