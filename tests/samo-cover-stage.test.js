import test from 'node:test';
import assert from 'node:assert/strict';
import {stages, workflowContract} from '../src/core/tools/doctrine.js';

test('SAMO project cover follows style and gates references in the model-visible workflow', () => {
  const ids=stages.map(s=>s.id);
  assert.ok(ids.indexOf('media_style')<ids.indexOf('project_cover'));
  assert.ok(ids.indexOf('project_cover')<ids.indexOf('references'));
  const contract=workflowContract({executionEnabled:true,queueRunner:true});
  const cover=contract.stages.find(s=>s.id==='project_cover');
  const references=contract.stages.find(s=>s.id==='references');
  assert.deepEqual(cover.requires,['media_style']);
  assert.ok(references.requires.includes('project_cover'));
  assert.match(cover.outputs.join(' '),/2:3 project cover/);
  assert.match(cover.limitation,/host conversation/);
  assert.equal(contract.queue_runner_enabled,true);
  assert.equal(contract.provider_dispatch,true);
  assert.ok(contract.approval_options.actions.includes('retry_delivery'));
});
test('queue and dispatch status stay independent and never imply approved spend',()=>{
  const contract=workflowContract({executionEnabled:false,queueRunner:true});
  assert.equal(contract.queue_runner_enabled,true);
  assert.equal(contract.provider_dispatch,false);
  assert.equal(contract.native_engine_execution,false);
});
