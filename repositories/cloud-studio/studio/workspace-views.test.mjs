import {test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import postgres from 'postgres';
import {createWorkspaceViews,rememberVerifiedPrincipal,studioRequestScope} from './workspace-views.mjs';

const port=Number(process.env.MORPHEUS_CANARY_PG_PORT);
test('two Studio replicas share the owner view, reject a stale edit, and isolate user lists',
  {skip:!port && 'Set MORPHEUS_CANARY_PG_PORT to a migrated disposable local database'},async () => {
    const options={host:'127.0.0.1',port,username:'postgres',database:'postgres',password:process.env.PGPASSWORD ?? 'postgres'};
    const first=postgres(options), second=postgres(options);
    const a=createWorkspaceViews(first), b=createWorkspaceViews(second);
    const owner=randomUUID(), other=randomUUID(), id='projection_'+randomUUID();
    const as=(user,fn)=>studioRequestScope(null,null,()=>{rememberVerifiedPrincipal(user);return fn();});
    try {
      await as(owner,()=>a.save({project_id:id,name:'First'}));
      const original=await as(owner,()=>a.read(id)), edit=await as(owner,()=>b.read(id));
      edit.name='Reviewed'; await as(owner,()=>b.save(edit));
      original.name='Stale';
      await assert.rejects(as(owner,()=>a.save(original)),{code:'workspace_revision_conflict'});
      assert.equal((await as(owner,()=>a.read(id))).name,'Reviewed');
      assert.equal(await as(other,()=>b.read(id)),null);
      assert.deepEqual(await as(other,()=>b.list()),[]);
    } finally {
      await Promise.all([first.end(),second.end()]);
    }
  });
