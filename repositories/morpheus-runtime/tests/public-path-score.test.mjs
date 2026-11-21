import test from 'node:test';
import assert from 'node:assert/strict';
import {scorePublicTimingPath} from '../src/qualification/public-path-score.mjs';
const profile='hands_on',sourceId='source',tpId='tp_1',releaseDigest='d'.repeat(64);
function trace(skillId){return[
 {operation:'skills.discover',outcome:'applied',participationMode:profile,discoveredSkills:[{skillId,version:'1.0.0',releaseDigest}]},
 {operation:'skills.read',outcome:'applied',layer:'task',skillId,version:'1.0.0',releaseDigest,participationMode:profile,
  compatibleContracts:['story.time_point/1'],publicOperations:['story.inspect','story.patchTimePoint'],nextSkillId:'storyhouse/scene-development'},
 {operation:'skills.read',outcome:'applied',layer:'contract',skillId,version:'1.0.0',releaseDigest,contractIds:['story.time_point/1']},
 {operation:'story.inspect',outcome:'applied',inspection:{sourceId,tpIds:[tpId]}},
 {operation:'story.patchTimePoint',outcome:'applied',args:{payload:{sourceId,tpId,patch:{duration_source:'user_edit',duration_seconds:2.5}}}},
 {operation:'story.inspect',outcome:'applied',inspection:{sourceId,tpIds:[tpId]}},
 {operation:'skills.read',outcome:'applied',layer:'task',skillId:'storyhouse/scene-development',participationMode:profile},
];}
test('manual timing and valid alternate matched skills satisfy the same operation/contract semantics',()=>{
 for(const skillId of ['storyhouse/manual-timing-edit','storyhouse/dialogue-audio','storyhouse/story-atom-two-step'])
   assert.equal(scorePublicTimingPath({trace:trace(skillId),profile,sourceId,tpId}).completePath,true);
});
test('failed calls, wrong contracts, changed pins and missing durable edit cannot be scored complete',()=>{
 for(const change of [rows=>rows[0].outcome='blocked',rows=>rows[2].contractIds=['story.card_patch/1'],rows=>rows[2].releaseDigest='other',rows=>rows[4].outcome='failed']){
   const rows=trace('storyhouse/manual-timing-edit');change(rows);assert.equal(scorePublicTimingPath({trace:rows,profile,sourceId,tpId}).completePath,false);
 }
});
