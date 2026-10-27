import test from 'node:test';
import assert from 'node:assert/strict';
import {stages, workflowContract} from '../src/core/tools/doctrine.js';
import {ROUTES} from '../src/core/execution/routes.js';
import {WAVES, STAGE} from '../src/core/execution/waves.js';

// The project cover lives in the graph, owned by Story Atom; the Studio runs it (Rule-Clear-Authority detail 10).
// Morpheus Wire has no cover stage, route or wave.
test('no cover stage, route or wave in Morpheus Wire; references still wait only for the media style', () => {
  assert.ok(!stages.some(s=>s.id==='project_cover'));
  assert.equal(ROUTES.cover_edit,undefined);
  assert.equal(WAVES.cover,undefined);
  assert.equal(STAGE.cover,undefined);
  assert.deepEqual([STAGE.references,STAGE.storyboards,STAGE.output],[1,3,4],'stored stage numbers keep their meaning');
  const contract=workflowContract({executionEnabled:true,queueRunner:true});
  assert.ok(!contract.routes.includes('cover_edit'));
  assert.deepEqual(contract.stages.find(s=>s.id==='references').requires,['media_style']);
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

test('the deployed agent skill keeps cast references free of any cover gate and names the cover\'s owner', async()=>{
  const {readFileSync}=await import('node:fs');
  const content=readFileSync(new URL('../skills/morpheus-workflow-orchestrator/SKILL.md',import.meta.url),'utf8');
  assert.match(content,/cast references can be proposed, approved and produced while the cover is still being explored/);
  assert.match(content,/Never demand cover completion/);
  assert.match(content,/The project cover belongs to Story Atom and the Studio/);
  assert.doesNotMatch(content,/cover_edit/);
});
