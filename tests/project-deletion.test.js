// agent: Roxy
import test from 'node:test';
import assert from 'node:assert/strict';
import {purgeMediaProject} from '../src/core/delete-project.js';
import {toolByName,descriptor} from '../src/core/tools/index.js';
function fixture({active=false,storageError=false,owned=true}={}) {
  const calls=[],scope=[];
  const db={from(table){let deleting=false;const q={select(){return q;},delete(){deleting=true;return q;},eq(k,v){scope.push([k,v]);return q;},not(){return q;},in(){return q;},limit(){return q;},contains(){return q;},then(resolve){calls.push([deleting?'delete':'read',table]);return Promise.resolve({data:table==='sa_projects'&&owned?[{owner_id:'owner'}]:table==='mwcp_execution_jobs'&&!deleting&&active?[{state:'submitted'}]:[]}).then(resolve);}};return q;},storage:{from(bucket){assert.equal(bucket,'mwcp-media');return {
    list:async(prefix)=>({data:prefix==='project_p'?[{name:'media_a',id:null}]:[{name:'image.png',id:'obj'}]}),
    remove:async(paths)=>{calls.push(['storage',paths]);return storageError?{error:{message:'offline'}}:{data:paths};}
  };}}};return {db,calls,scope};
}
test('active provider work and failed storage prevent relational deletion',async()=>{
  const other=fixture({owned:false});await assert.rejects(purgeMediaProject(other.db,'other','project_p'),/not_found/);assert.deepEqual(other.calls,[['read','sa_projects']]);
  const a=fixture({active:true});await assert.rejects(purgeMediaProject(a.db,'owner','project_p'),/active_media_jobs/);assert.ok(!a.calls.some(c=>c[0]==='delete'||c[0]==='storage'));
  const b=fixture({storageError:true});await assert.rejects(purgeMediaProject(b.db,'owner','project_p'),/cleanup_failed/);assert.ok(!b.calls.some(c=>c[0]==='delete'));
});
test('preview is inert; deletion scopes every table and erases only the project storage subtree',async()=>{
  const x=fixture();await purgeMediaProject(x.db,'owner','project_p',{dry_run:true});assert.ok(!x.calls.some(c=>c[0]==='delete'||c[0]==='storage'));
  const y=fixture();await purgeMediaProject(y.db,'owner','project_p');
  assert.deepEqual(y.calls.find(c=>c[0]==='storage'),['storage',['project_p/media_a/image.png']]);
  assert.ok(y.scope.some(([k,v])=>k==='owner_user_id'&&v==='owner'));
  assert.ok(y.scope.some(([k,v])=>k==='project_id'&&v==='project_p'));
  assert.equal(descriptor(toolByName('delete_project_media'),{surface:'chat_exposed'}).annotations.destructiveHint,true);
});
