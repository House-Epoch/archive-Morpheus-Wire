import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,resource,users} from './helpers.js';

test('canonical project reader uses Story Atom ownership, pagination and Morpheus scope checks',async()=>{
 const db=await fixture();
 try{
  const owner=(await db.query('select public.sa_ensure_user($1) id',[users[0]])).rows[0].id;
  const other=(await db.query('select public.sa_ensure_user($1) id',[users[1]])).rows[0].id;
  await db.query('insert into public.sa_projects(id,owner_id,name) values($1,$2,$3),($4,$5,$6),($7,$8,$9)',[
   'project_01',owner,'Julie', 'project_02',owner,'Other story', 'project_03',other,'Private story'
  ]);
  await db.exec('set role service_role');
  const page=(await db.query('select public.mwcp_list_projects($1,1,1,$2) result',['token0',resource])).rows[0].result;
  assert.deepEqual(page.projects.map(p=>p.id),['project_02']);
  assert.equal(page.offset,1);
  assert.equal(page.limit,1);
  await assert.rejects(db.query('select public.mwcp_list_projects($1,30,0,$2) result',['bad-token',resource]),/unauthorized/);
  await assert.rejects(db.query('select public.mwcp_list_projects($1,30,1000001,$2) result',['token0',resource]),/invalid_offset/);
 }finally{await db.close();}
});
