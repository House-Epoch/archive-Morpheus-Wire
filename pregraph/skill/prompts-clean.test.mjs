// Every prompt in studio/skill/prompts/ must use pop-culture examples only.
// A project name in a prompt is a failure: it names a real person in the story.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const promptsDir = join(here, 'prompts');

const FORBIDDEN = [
  'Julie', 'Evan', 'Mercer', 'Grant', 'Last Light', 'June Bell', 'Reed', 'Shah', 'Leena', 'Crane', 'Hale',
];

function escapeRe(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

const files = readdirSync(promptsDir).filter((f) => f.endsWith('.md')).sort();

test('prompts directory has markdown prompts', () => {
  assert.ok(files.length > 0, `no .md files in ${promptsDir}`);
});

for (const file of files) {
  test(`prompt uses no project names: ${file}`, () => {
    const text = readFileSync(join(promptsDir, file), 'utf8');
    for (const word of FORBIDDEN) {
      const re = new RegExp(`(?<![A-Za-z])${escapeRe(word)}(?![A-Za-z])`, 'i');
      const hit = re.exec(text);
      assert.ok(!hit, `${file} contains "${word}" (found "${hit && hit[0]}")`);
    }
  });
}
