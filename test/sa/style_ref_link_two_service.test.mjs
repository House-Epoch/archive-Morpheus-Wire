// REGRESSION (connector style reference): on a FRESH story (no media_style node anywhere) the call generate_style_reference tells the
// agent to make, link_node_media {node: <workspace id>, workspace_id, role: style_ref, slot: style_reference}, must succeed through the
// real Morpheus Wire service and the real Story Atom service: Story Atom files "The story look" and points the workspace at it.
// Skipped when the Morpheus checkout is absent (MW1_DIR, default ../mw1).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { startStoryAtom, SERVICE_TOKEN } from '../helpers/sa_server.mjs';
import { createProject, findOrCreateUser } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { currentLinks } from '../../service/sa/stale.mjs';
import { timePointId } from '../../service/sa/ids.mjs';

const root = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const MW = resolve(process.env.MW1_DIR || (existsSync(resolve(root, '../morpheus-media/tests/stack.js')) ? resolve(root, '../morpheus-media') : resolve(root, '../mw1')));
const present = existsSync(resolve(MW, 'tests/stack.js')) && existsSync(resolve(MW, 'node_modules/@electric-sql/pglite'));
const skip = present ? false : 'Morpheus Wire checkout (with node_modules) not found (set MW1_DIR)';
const mw = rel => import(pathToFileURL(resolve(MW, rel)).href);
const WS = 'workspace_trailer';

test('fresh workspace: link_node_media style_ref on the workspace id files the look node, points the workspace at it and the next link reuses it', { skip }, async t => {
  const [{ stack, mcpService }, { readyMedia }] = await Promise.all([mw('tests/stack.js'), mw('tests/helpers.js')]);
  let mwUrl = null;
  const sa = await startStoryAtom({ mwUrl: () => mwUrl }); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN } }); t.after(s.close);
  mwUrl = s.url;
  const user = (await findOrCreateUser(sa.store, { name: 'Julie Writer', auth_subject: 'web_home:julie' })).id;
  const token = (await issueToken(sa.store, { user_id: user })).access_token;
  const p = await createProject(sa.store, { owner_id: user, name: 'Julie' });
  for (let i = 1; i <= 2; i++) await sa.store.insert('sa_time_points', { project_id: p.id, id: timePointId(i), order: i, text: `moment ${i}`, source_span: {}, cast: [], props: [], dialogue: [], media: [] });
  await createWorkspace(sa.store, { project_id: p.id, name: 'Trailer', output: 'trailer' });
  assert.equal((await sa.store.list('sa_nodes', { project_id: p.id, kind: 'media_style' })).length, 0, 'a fresh story has no media style');

  const link = async (m, key) => {
    const r = await s.call('link_node_media', { project_id: p.id, workspace_id: WS, node: WS, media_id: m.media_id, role: 'style_ref', slot: 'style_reference', idempotency_key: key }, { client: 'chatgpt', auth: token });
    assert.equal(r?.isError, undefined, JSON.stringify(r?.content?.[0]?.text));
    return r;
  };
  const first = await readyMedia(s.db, { project_id: p.id, owner: user });
  await link(first, 'style-link-fresh-0001');
  const styles = await sa.store.list('sa_nodes', { project_id: p.id, kind: 'media_style' });
  assert.equal(styles.length, 1);
  assert.equal((await sa.store.get('sa_workspaces', { project_id: p.id, id: WS })).media_style, styles[0].id);
  assert.deepEqual(currentLinks(styles[0].media).filter(l => l.role === 'style_ref').map(l => l.media_id), [first.media_id]);
  const read = await sa.internal('/internal/graph_fields', { project_id: p.id, workspace_id: WS }, { user });
  assert.equal(read.body.style_ref, first.media_id);

  const second = await readyMedia(s.db, { project_id: p.id, owner: user });
  await link(second, 'style-link-fresh-0002');
  assert.equal((await sa.store.list('sa_nodes', { project_id: p.id, kind: 'media_style' })).length, 1, 'the look node is reused');
  const after = await sa.store.get('sa_nodes', { project_id: p.id, id: styles[0].id });
  assert.deepEqual(currentLinks(after.media).filter(l => l.role === 'style_ref').map(l => l.media_id), [second.media_id]);
});
