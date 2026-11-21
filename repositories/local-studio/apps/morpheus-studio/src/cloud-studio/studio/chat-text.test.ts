import test from 'node:test';
import assert from 'node:assert/strict';
import { parseMarkdown, scrubIds } from './chat-text.ts';

const URL = 'https://x.supabase.co/storage/v1/object/sign/mwcp-media/project_abc123/media_dcca0b65/frame_1.png?token=eyJh.b-c_d';

test('a markdown image becomes an image, for https only and never HTML', () => {
  const [list] = parseMarkdown(`1. ![Frame 1](${URL})`) as any[];
  assert.deepEqual(list.items[0], [{ t: 'img', src: URL, alt: 'Frame 1' }]);
  const [p] = parseMarkdown('![x](javascript:alert(1))') as any[];
  assert.ok(!p.inlines.some((n: any) => n.t === 'img'));
});

test('scrubIds hides ids in the words and leaves every link address whole', () => {
  const out = scrubIds(`Frame for project_abc123 (media_dcca0b65): ![Frame 1](${URL}) and [open](${URL})`, { projectId: 'project_abc123', projectName: 'My story' });
  assert.ok(out.includes(`![Frame 1](${URL})`));
  assert.ok(out.includes(`[open](${URL})`));
  assert.ok(out.startsWith('Frame for My story'));
  assert.ok(!/media_dcca0b65\)/.test(out.split('![')[0]));
});
