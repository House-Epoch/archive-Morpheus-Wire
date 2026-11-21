// agent: Roxy
import test from 'node:test';
import assert from 'node:assert/strict';
import {deleteStudioProject} from './project-deletion.mjs';
const fixture=()=>{
  const calls=[];
  const db={from(table){const q={select(){return q;},eq(){return q;},limit(){return q;},range(){calls.push(['read',table]);return Promise.resolve({data:[]});},delete(){calls.push(['delete',table]);return q;},then(resolve){return Promise.resolve({data:[]}).then(resolve);}};return q;}};
  return {calls,db,person:{id:'u'},project:'project_p',confirmation:'project_p',sa:async(name,args)=>{calls.push(['sa',args.action]);return {structuredContent:{deleted:true}};},media:async(name,args)=>{calls.push(['media',args.dry_run]);return {structuredContent:{ready:true}};}};
};
test('preview performs no deletion; confirmation mismatch stops before dependency calls',async()=>{
  const x=fixture();await assert.rejects(deleteStudioProject({...x,confirmation:'wrong'}),/confirmation_required/);assert.deepEqual(x.calls,[]);
  await deleteStudioProject({...x,dryRun:true});assert.ok(!x.calls.some(c=>c[0]==='delete'||c[1]==='delete'||(c[0]==='media'&&c[1]===false)));
});
test('dependency refusal preserves story and Studio; canonical story is removed after cleanup',async()=>{
  const x=fixture();await assert.rejects(deleteStudioProject({...x,media:async()=>{throw Error('active');}}),/active/);assert.ok(!x.calls.some(c=>c[0]==='delete'||c[1]==='delete'));
  const y=fixture();await deleteStudioProject(y);
  assert.ok(y.calls.findIndex(c=>c[0]==='media'&&c[1]===false)<y.calls.findIndex(c=>c[1]==='delete'));
  assert.deepEqual(y.calls.at(-1),['delete','studio_projects']);
});
