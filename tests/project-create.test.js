import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,resource,users,createPayload} from './helpers.js';

test('canonical project creation is scoped, idempotent, and produces an openable workspace',async()=>{
 const db=await fixture();
 try{
  await db.exec('set role service_role');
  const payload=createPayload('julie-create-20261020');
  const created=(await db.query('select public.mwcp_create_project($1,$2::jsonb,$3) result',['token0',JSON.stringify(payload),resource])).rows[0].result;
  assert.match(created.id,/^project_test_[a-z0-9]+$/);
  assert.equal(created.name,'Test');
  const replay=(await db.query('select public.mwcp_create_project($1,$2::jsonb,$3) result',['token0',JSON.stringify(payload),resource])).rows[0].result;
  assert.deepEqual(replay,created);
  const list=(await db.query('select public.mwcp_list_projects($1,30,0,$2) result',['token0',resource])).rows[0].result;
  assert.deepEqual(list.projects.map(p=>p.id),[created.id]);
  const snap=(await db.query('select public.mwcp_workspace_snapshot($1,$2,$3) result',['token0',created.id,resource])).rows[0].result;
  assert.equal(snap.project.id,created.id);
  assert.equal(snap.graph.schema,'storyatom.graph/v1.5');
  assert.deepEqual(snap.graph.nodes,[]);
  assert.deepEqual(snap.chr_window.points,[]);
  assert.deepEqual(snap.media,[]);
  const other=(await db.query('select public.sa_ensure_user($1) id',[users[1]])).rows[0].id;
  const otherList=(await db.query('select public.mwcp_list_projects($1,30,0,$2) result',['token1',resource])).rows[0].result;
  assert.deepEqual(otherList.projects,[]);
  await assert.rejects(db.query('select public.mwcp_workspace_snapshot($1,$2,$3)',['token1',created.id,resource]),/not_found/);
  await db.query("update public.mwcp_connections set scopes=array['projects:read'] where owner_user_id=$1",[users[1]]);
  const changed=createPayload('julie-create-20261020');changed.manifest.name='Different';
  await assert.rejects(db.query('select public.mwcp_create_project($1,$2::jsonb,$3)',['token0',JSON.stringify(changed),resource]),/idempotency_conflict/);
  await assert.rejects(db.query('select public.mwcp_create_project($1,$2::jsonb,$3)',['token1',JSON.stringify(createPayload('julie-create-other')),resource]),/unauthorized|scope/);
 }finally{await db.close();}
});
