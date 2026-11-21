import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProject, createUser, ownedProject } from '../../service/sa/projects.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';

test('listing projects in production commit mode does not hydrate their graphs', async () => {
  const base=createMemoryStore();
  await base.insert('sa_projects',{id:'project_shelf',owner_id:'user_owner',name:'Shelf'});
  await base.insert('sa_nodes',{project_id:'project_shelf',id:'character_a',fields:{}});
  const store=createCommitStore({base});
  const listed=await callTool({store},'user_owner','story_atom_projects',{action:'list'});
  assert.equal(listed.projects[0].project_id,'project_shelf');
  assert.deepEqual(store.stats().loaded,[]);
  await assert.rejects(ownedProject(store,'other','project_shelf'),/NO_SUCH_PROJECT/);
  await store.update('sa_projects',{id:'project_shelf'},{name:'Updated'});
  assert.equal((await callTool({store},'user_owner','story_atom_projects',{action:'list'})).projects[0].name,'Updated');
});

test('new project IDs are opaque and stable while the name-derived key remains an owner-scoped alias', async () => {
  const store = createMemoryStore();
  const owner = await createUser(store, { name: 'Project Owner' });
  const first = await createProject(store, { owner_id: owner.id, name: 'Orchids Gambit' });
  const second = await createProject(store, { owner_id: owner.id, name: 'Orchids Gambit' });

  assert.match(first.id, /^project_[a-f0-9]{32}$/);
  assert.notEqual(first.id, second.id);
  assert.equal(first.legacy_id, 'project_orchids_gambit');
  assert.equal(second.legacy_id, 'project_orchids_gambit_2');
  assert.equal((await ownedProject(store, owner.id, first.legacy_id)).id, first.id);
  await assert.rejects(ownedProject(store, 'user_someone_else', first.legacy_id), /NO_SUCH_PROJECT/);

  const opened = await callTool({ store }, owner.id, 'story_atom_graph', { project_id: first.legacy_id });
  assert.equal(opened.project_id, first.id, 'tool calls normalize legacy aliases before reading project-scoped rows');
});

test('existing project IDs continue to resolve unchanged without a migration rewrite', async () => {
  const store = createMemoryStore();
  await store.insert('sa_users', { id: 'user_owner' });
  await store.insert('sa_projects', { id: 'project_existing_story', owner_id: 'user_owner', name: 'Renamed Story' });
  assert.equal((await ownedProject(store, 'user_owner', 'project_existing_story')).id, 'project_existing_story');
});

test('a migrated existing project gains a UUID public identity while every old reference still resolves to its original row', async () => {
  const store = createMemoryStore();
  await store.insert('sa_users', { id: 'user_owner' });
  const original = await store.insert('sa_projects', {
    id: 'project_existing_story', identity_id: 'project_0123456789abcdef0123456789abcdef',
    legacy_id: 'project_existing_story', owner_id: 'user_owner', name: 'Renamed Story',
  });

  assert.equal((await ownedProject(store, 'user_owner', original.id)).id, original.id);
  assert.equal((await ownedProject(store, 'user_owner', original.legacy_id)).id, original.id);
  assert.equal((await ownedProject(store, 'user_owner', original.identity_id)).id, original.id);
  assert.equal((await ownedProject(store, 'user_owner', original.identity_id)).identity_id,
    'project_0123456789abcdef0123456789abcdef');

  const listed = (await callTool({ store }, 'user_owner', 'story_atom_projects', { action: 'list' })).projects[0];
  assert.deepEqual(listed, {
    project_id: original.id,
    identity_id: original.identity_id,
    storage_project_id: original.id,
    legacy_project_id: original.legacy_id,
    name: original.name,
    cover_media_id: null,
    // Phase 4 trust gate: every listed project carries its trust state (canonical unless flagged staging_of).
    trust: 'canonical',
    staging_of: null,
    promoted_at: null,
  }, 'the list separates stable identity from the original Studio storage key');
  const openedByLegacy = await callTool({ store }, 'user_owner', 'story_atom_graph', { project_id: original.legacy_id });
  const openedByUuid = await callTool({ store }, 'user_owner', 'story_atom_graph', { project_id: original.identity_id });
  assert.equal(openedByLegacy.project_id, original.id);
  assert.equal(openedByLegacy.identity_id, original.identity_id);
  assert.deepEqual(openedByUuid, openedByLegacy, 'both aliases read the same canonical graph');
});

test('projects can still be created during a rolling deploy before the alias migration lands', async () => {
  const store = createMemoryStore();
  const owner = await createUser(store, { name: 'Project Owner' });
  const list = store.list.bind(store), insert = store.insert.bind(store);
  store.list = async (table, where, options) => {
    if (table === 'sa_projects' && Object.hasOwn(where || {}, 'legacy_id')) throw Object.assign(new Error('PGRST204 legacy_id'), { code: 'PGRST204' });
    return list(table, where, options);
  };
  store.insert = async (table, row) => {
    if (table === 'sa_projects' && Object.hasOwn(row, 'legacy_id')) throw Object.assign(new Error('PGRST204 legacy_id'), { code: 'PGRST204' });
    return insert(table, row);
  };
  const project = await createProject(store, { owner_id: owner.id, name: 'Rolling Deploy' });
  assert.match(project.id, /^project_[a-f0-9]{32}$/);
  assert.equal(project.legacy_id, undefined);
  assert.equal((await ownedProject(store, owner.id, project.id)).id, project.id);
});
