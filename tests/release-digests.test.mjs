import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {computeSkillReleaseDigest,createFoundryRegistry,buildContractFragment} from '../src/index.mjs';

test('skill fingerprints bind body, identity and participation instructions while canonical key order is stable',()=>{
  const entry={skillId:'storyhouse/digest-probe',version:'1.0.1',role:'worker',participationProfiles:{hands_on:{checkpointRule:'Review before adoption.'}}};
  const original=computeSkillReleaseDigest(entry,'# Body');
  assert.equal(original,computeSkillReleaseDigest({role:entry.role,version:entry.version,skillId:entry.skillId,participationProfiles:entry.participationProfiles},'# Body'));
  assert.notEqual(original,computeSkillReleaseDigest(entry,'# Changed body'));
  assert.notEqual(original,computeSkillReleaseDigest({...entry,skillId:'storyhouse/another'},'# Body'));
  assert.notEqual(original,computeSkillReleaseDigest({...entry,participationProfiles:{hands_on:{checkpointRule:'Different checkpoint.'}}},'# Body'));
  assert.equal(original,computeSkillReleaseDigest({...entry,releaseDigest:'ignored-self-field'},'# Body'));
});
test('active releases have distinct verified content digests and explicitly reject obsolete untrusted pins',()=>{
  const foundry=createFoundryRegistry(), entries=foundry.listPlaybooks();
  assert.equal(entries.length,19);assert.equal(new Set(entries.map(x=>x.releaseDigest)).size,19);
  assert.ok(entries.every(x=>x.version===(x.skillId==='storyhouse/manual-timing-edit'?'1.0.0':'1.0.1')&&x.lifecycleState==='fixture-tested'));
  assert.throws(()=>foundry.loadTask('storyhouse/story-atom-two-step',{pinnedVersion:'1.0.0'}),/unavailable.*active: "1.0.1"/);
});
test('adding manual timing preserves every existing1.0.1 release pin and introduces a narrow fixture-tested worker task',()=>{
  const prior=JSON.parse(readFileSync(new URL('./fixtures/pre-manual-timing-releases.json',import.meta.url),'utf8'));
  const foundry=createFoundryRegistry();
  for(const[id,pin]of Object.entries(prior)){
    const current=foundry.getPlaybook(id,pin.version);assert.equal(current.version,pin.version);assert.equal(current.releaseDigest,pin.releaseDigest);
  }
  assert.equal(Object.keys(prior).length,18);
  const timing=foundry.loadTask('storyhouse/manual-timing-edit',{participationProfile:'hands_on'});
  assert.equal(timing.role,'worker');assert.match(timing.playbookMarkdown,/No|does not/);
  assert.match(timing.playbookMarkdown,/duration_source: "user_edit"/);
});
test('generated contract fragment digests bind actual schema variants and remain deterministic',()=>{
  const worker=buildContractFragment('story.card_patch/1',{audience:'worker_input'});
  const stored=buildContractFragment('story.card_patch/1',{audience:'stored'});
  const timepoint=buildContractFragment('story.time_point/1');
  assert.equal(worker.fragmentDigest,buildContractFragment('story.card_patch/1',{audience:'worker_input'}).fragmentDigest);
  assert.notEqual(worker.fragmentDigest,stored.fragmentDigest);
  assert.notEqual(worker.fragmentDigest,timepoint.fragmentDigest);
  assert.notEqual(timepoint.fragmentDigest,'f41c00b7fbccb500a1bd30754ee4150563441ae6c2900f5d917c80962428b48a');
});
