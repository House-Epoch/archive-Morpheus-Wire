import test from 'node:test';
import assert from 'node:assert/strict';
import {stages, workflowContract} from '../src/core/tools/doctrine.js';

test('SAMO cover remains a conversational discovery task, not a hard reference-wave prerequisite', () => {
  const ids=stages.map(s=>s.id);
  assert.ok(ids.indexOf('media_style')<ids.indexOf('project_cover'));
  assert.ok(ids.indexOf('project_cover')<ids.indexOf('references'));
  const contract=workflowContract({executionEnabled:true,queueRunner:true});
  const cover=contract.stages.find(s=>s.id==='project_cover');
  const references=contract.stages.find(s=>s.id==='references');
  assert.deepEqual(cover.requires,[],'cover discovery must not impose a technical prerequisite');
  assert.deepEqual(cover.recommended_after,['media_style'],'the agent should naturally lead with style and cover ideas');
  assert.equal(cover.discovery_task,true,'cover is an agent task, not a mandatory media job');
  assert.ok(references.requires.includes('media_style'));
  assert.ok(!references.requires.includes('project_cover'),'reference work must not wait for a finalized cover');
  assert.match(cover.outputs.join(' '),/2:3 project cover/);
  assert.match(cover.limitation,/Cover completion is not required/);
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

test('the deployed agent skill drives cover discovery and cast references together without a hard gate', async()=>{
  const {readFileSync}=await import('node:fs');
  const content=readFileSync(new URL('../skills/morpheus-workflow-orchestrator/SKILL.md',import.meta.url),'utf8');
  assert.match(content,/Ask open questions about tone/);
  assert.match(content,/show exploratory images/);
  assert.match(content,/cast references can be proposed, approved and produced while the cover is still being explored/);
  assert.match(content,/Never demand cover completion/);
  assert.match(content,/paid.*cover_edit/);
});
