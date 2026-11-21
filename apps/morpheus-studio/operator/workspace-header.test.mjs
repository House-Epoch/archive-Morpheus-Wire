import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { workspaceSettings, workspaceSummary } from '../src/cloud-studio/studio/workspace-settings.ts';

const SHEET = 'media_' + 'f3845e81c90648d18018eac5f5565d4f';
const value = (c, key) => workspaceSettings(c).find(s => s.key === key);

test('an unset first conversation shows all four pillars Not set and asks to set each', () => {
  const settings = workspaceSettings({ id: 'conversation_legacy', title: 'Original chat', workspace_id: null });
  assert.deepEqual(settings.map(s => s.value), [null, null, null, null]);
  assert.equal(settings.some(s => s.sheet), false);
  assert.equal(workspaceSummary({ id: 'conversation_legacy', title: 'Original chat', workspace_id: null }), 'No settings yet');
});

test('the project workspace the chat set (Orchid, 2026-10-30) fills scope, aspect ratio, style and output', () => {
  const first = { id: 'conversation_legacy', title: 'Original chat', workspace_id: 'workspace_the_orchids_gambit', output: 'film', aspect_ratio: '16:9',
    media_style: 'media_style_the_story_look', style_label: null, style_ref: SHEET, style_line: 'Canal-town period drama', scope_label: 'Whole story' };
  assert.deepEqual(workspaceSettings(first).map(s => [s.key, s.value]),
    [['scope', 'Whole story'], ['aspect', '16:9'], ['style', 'The story look'], ['output', 'Film']]);
  assert.equal(workspaceSummary(first), 'Whole story, 16:9, The story look, Film');
});

test('once a style reference sheet is set, the Style cell opens it instead of asking', () => {
  const withSheet = { id: 'c', title: 't', workspace_id: 'workspace_x', style_ref: SHEET };
  assert.equal(value(withSheet, 'style').sheet, true);
  assert.equal(value(withSheet, 'style').value, 'From your picture');
  assert.equal(value(withSheet, 'style').change, 'Change the style.');
  // A look word with no sheet still asks (the composer gets "Change the style.").
  const wordOnly = { id: 'c', title: 't', workspace_id: 'workspace_x', media_style: 'media_style_ink_wash' };
  assert.equal(value(wordOnly, 'style').sheet, false);
  assert.equal(value(wordOnly, 'style').value, 'Ink wash');
  for (const key of ['scope', 'aspect', 'output']) assert.equal(value(withSheet, key).sheet, false);
});

test('the header renders the sheet popover from the Style cell and loads it through the Studio', () => {
  const header = readFileSync(new URL('../src/cloud-studio/studio/WorkspaceHeader.tsx', import.meta.url), 'utf8');
  assert.match(header, /s\.sheet \? \(sheet \? closeSheet\(\) : openSheet\(\)\) : onAsk/);
  assert.match(header, /data-testid="studio-style-reference"/);
  assert.match(header, /<img src=\{sheet\.ref\.url\} alt="Style reference" \/>/);
  const room = readFileSync(new URL('../src/cloud-studio/studio/StudioRoom.tsx', import.meta.url), 'utf8');
  assert.match(room, /loadStyleReference=\{\(\) => studio<StyleReference>\(token, '\/projects\/' \+ encodeURIComponent\(project\) \+ '\/style-reference'/);
  const server = readFileSync(new URL('./server.mjs', import.meta.url), 'utf8');
  assert.match(server, /app\.get\('\/studio-api\/projects\/:id\/style-reference'/);
  assert.match(server, /conversations\.styleReference\(person, project/);
  assert.match(server, /deliveryLink\(mediaTools\(person, mcp\), project, media_id\)/);
});
