// agent: Roxy
import test from 'node:test';
import assert from 'node:assert/strict';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject,deleteProject} from '../../service/sa/projects.mjs';
import {createCommitStore} from '../../service/sa/store/commit.mjs';
import {callTool} from '../../service/sa/tools.mjs';

test('deletion drains graph commits and clears loaded copies without writing into a deleting graph',async()=>{
  const base=createMemoryStore(),owner=await createUser(base,{name:'Lifecycle owner'});
  const p=await createProject(base,{owner_id:owner.id,name:'Erase journal too'});
  const store=createCommitStore({base});
  await store.insert('sa_nodes',{project_id:p.id,id:'character_a',fields:{}});
  const insert=base.insert.bind(base);
  base.insert=async(table,row)=>{
    if(table==='sa_runs' && (await base.get('sa_project_deletions',{project_id:p.id})))throw Error('PROJECT_DELETING');
    return insert(table,row);
  };
  const invoke=action=>callTool({store},owner.id,'story_atom_projects',{action,project_id:p.id,confirm_project_id:p.id});
  await invoke('delete_begin');
  assert.ok((await base.get('sa_projects',{id:p.id})).deletion_started_at);
  await invoke('delete_commit');
  await invoke('delete');
  assert.equal(await store.get('sa_projects',{id:p.id}),null);
  assert.deepEqual(await base.list('sa_runs',{project_id:p.id}),[]);
  assert.equal((await base.get('sa_project_deletions',{project_id:p.id})).phase,'deleted');
});
test('permanent deletion requires ownership, exact confirmation and no active run; keeps other projects',async()=>{
  const store=createMemoryStore(),owner=await createUser(store,{name:'Owner'}),other=await createUser(store,{name:'Other'});
  const p=await createProject(store,{owner_id:owner.id,name:'Delete me'}),q=await createProject(store,{owner_id:owner.id,name:'Keep me'});
  await store.insert('sa_nodes',{project_id:p.id,id:'character_a',fields:{}});
  await store.insert('sa_nodes',{project_id:q.id,id:'character_b',fields:{}});
  await assert.rejects(deleteProject(store,other.id,p.id,p.id),/NO_SUCH_PROJECT/);
  await assert.rejects(deleteProject(store,owner.id,p.id,'yes'),/CONFIRMATION_REQUIRED/);
  await store.insert('sa_runs',{id:'run_live',project_id:p.id,status:'running'});
  await assert.rejects(deleteProject(store,owner.id,p.id,p.id),/ACTIVE_RUN/);
  assert.ok(await store.get('sa_projects',{id:p.id}));
  await store.update('sa_runs',{id:'run_live'},{status:'done'});
  assert.equal((await deleteProject(store,owner.id,p.id,p.id,true)).ready,true);
  assert.ok(await store.get('sa_projects',{id:p.id}));
  await deleteProject(store,owner.id,p.id,p.id);
  assert.equal(await store.get('sa_projects',{id:p.id}),null);
  assert.deepEqual(await store.list('sa_nodes',{project_id:p.id}),[]);
  assert.ok(await store.get('sa_nodes',{project_id:q.id,id:'character_b'}));
});
