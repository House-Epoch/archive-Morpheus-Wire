import test from 'node:test';
import assert from 'node:assert/strict';
import {stages, workflowContract} from '../src/core/tools/doctrine.js';
import {ROUTES} from '../src/core/execution/routes.js';
import {WAVES, STAGE} from '../src/core/execution/waves.js';

// Owner flow: the cover is a STAGE after the style reference and before cast images, made through Story Atom (story_atom_projects
// action cover). Morpheus Wire has no cover route or wave.
test('the cover is a stage, with no cover route or wave in Morpheus Wire; references wait for the media style', () => {
  assert.ok(!stages.some(s=>s.id==='project_cover'));
  assert.ok(stages.some(s=>s.id==='cover'));
  const order=stages.map(s=>s.id);
  assert.ok(order.indexOf('media_style')<order.indexOf('cover') && order.indexOf('cover')<order.indexOf('references'),'style reference, cover, then cast images');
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

test('the deployed agent skill makes the cover a stage after the style reference, through Story Atom, with no cover wave', async()=>{
  const {readFileSync}=await import('node:fs');
  const content=readFileSync(new URL('../skills/morpheus-workflow-orchestrator/SKILL.md',import.meta.url),'utf8');
  assert.match(content,/The cover comes after the style reference and before cast images/);
  assert.match(content,/story_atom_projects` action `cover`/);
  assert.match(content,/There is no cover wave and no cover route in this connector/);
  assert.doesNotMatch(content,/Never demand cover completion|not a mandatory gate|never a required completion gate/i);
  assert.doesNotMatch(content,/cover_edit/);
});
