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
