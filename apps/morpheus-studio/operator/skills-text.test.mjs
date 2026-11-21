// Contract test: Studio SKILL.md files are served verbatim to outside hosts (get_studio_skill / get_skill "studio:<name>"),
// so they must not carry retired routes, retired phrasing or stale approval claims.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SKILLS = join(dirname(fileURLToPath(import.meta.url)), 'skills');
const files = readdirSync(SKILLS, { withFileTypes: true })
  .filter(d => d.isDirectory() && existsSync(join(SKILLS, d.name, 'SKILL.md')))
  .map(d => ({ name: d.name, text: readFileSync(join(SKILLS, d.name, 'SKILL.md'), 'utf8') }));

const FORBIDDEN = [
  /own Higgsfield/i,
  /never disclose/i,
  /(six|6) (approved )?sketches/i,
  /lock(s)? the style sheet/i,
  /five-minute link/i,
  /Seedream/i,
  /gpt-image-2([^.]|$)/i,
  /storyboard approval is not in chat/i,
  /storyboard is not (yet )?approved in chat/i,
  /approving the storyboard is not in chat/i,
];

test('studio skills were found', () => {
  assert.ok(files.length >= 9, `expected at least 9 SKILL.md files, found ${files.length}`);
});

for (const re of FORBIDDEN) {
  test(`no studio SKILL.md matches ${re}`, () => {
    const hits = files.filter(f => re.test(f.text)).map(f => f.name);
    assert.deepEqual(hits, [], `stale text in: ${hits.join(', ')}`);
  });
}

test('build-storyboard skill names the storyboard approval (approve_storyboard)', () => {
  const sb = files.find(f => f.name === 'build-storyboard');
  assert.ok(sb);
  assert.match(sb.text, /approve_storyboard/);
});

// Review assist contract: the review skills tell the agent to review results automatically, advisory only.
const STUDIO = dirname(fileURLToPath(import.meta.url));
const REVIEW_SKILL_FILES = [
  join(STUDIO, 'chat-skills', 'review-storyboard.md'),
  join(STUDIO, 'chat-skills', 'review-references.md'),
  join(SKILLS, 'build-storyboard', 'SKILL.md'),
  join(SKILLS, 'make-references', 'SKILL.md'),
];
const REVIEW_ASSIST_PHRASES = ['REVIEW ASSIST', 'without being asked', 'verbatim text', 'continuity', 'final_prompt', 'the person decides', 'never auto-keep'];

for (const file of REVIEW_SKILL_FILES) {
  test(`review skill carries the REVIEW ASSIST contract: ${file.split(/[\/]/).slice(-2).join('/')}`, () => {
    const text = readFileSync(file, 'utf8');
    for (const p of REVIEW_ASSIST_PHRASES) assert.ok(text.includes(p), `missing "${p}"`);
    for (const re of FORBIDDEN) assert.doesNotMatch(text, re);
  });
}

test('review tool descriptors carry a REVIEW ASSIST: sentence', async () => {
  const { REVIEW_STORYBOARD } = await import('./skills/build-storyboard/index.mjs');
  const { REVIEW_REFERENCES } = await import('./skills/make-references/index.mjs');
  const { TOOLS } = await import('./tools.mjs');
  const review = TOOLS.find(t => t.name === 'review');
  assert.ok(review, 'review tool found');
  for (const d of [REVIEW_STORYBOARD, REVIEW_REFERENCES, review]) assert.ok(d.description.includes('REVIEW ASSIST:'), d.name);
});
