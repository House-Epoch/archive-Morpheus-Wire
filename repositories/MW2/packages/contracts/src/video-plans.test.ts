import {describe,it,expect} from 'vitest';
import {segmentIntervals,segmentCoverage,videoRoute,sequentialReadiness,flattenVideoPrompt,VideoPlanSchema,seedanceInputMapping,seedanceEstimateUsd,VideoSegmentDispatchSchema,machineValidateClip,SEEDANCE_MODEL,VIDEO_CAPABILITY_EVIDENCE,type VideoCoverage} from './video-plans.js';
const id='00000000-0000-4000-8000-000000000001';
const appearance:VideoCoverage={entity_id:id,entity_revision_id:id,reference_id:id,reference_revision_id:id,start_tick:6*24000,end_tick:10*24000,visibility:'visible',person:'yes',note:'Late entrance'};
describe('video sequence interval and capability contracts',()=>{
 it('covers the full master exactly, including a short final segment',()=>{
  const segments=segmentIntervals(17*24000,8);expect(segments.map(s=>s.duration_ticks)).toEqual([8*24000,8*24000,24000]);expect(segments[1]?.start_tick).toBe(segments[0]?.end_tick);expect(segments.at(-1)?.end_tick).toBe(17*24000);
  expect(()=>segmentIntervals(24001,8)).toThrow('video_segment_timing_invalid');
 });
 it('retains a late entrance in every overlapping interval with exact local timing',()=>{
  expect(segmentCoverage([appearance],0,8*24000)).toMatchObject([{local_start_tick:6*24000,local_end_tick:8*24000}]);expect(segmentCoverage([appearance],8*24000,16*24000)).toMatchObject([{local_start_tick:0,local_end_tick:2*24000}]);expect(segmentCoverage([appearance],0,5*24000)).toEqual([]);
 });
 it('routes visible people to xAI only for live action and never invents absence',()=>{
  expect(videoRoute('live_action',[appearance],true)).toBe('xai');expect(videoRoute('3d',[appearance],true)).toBe('seedance');expect(videoRoute('animated',[appearance],false)).toBe('seedance');
  expect(videoRoute('live_action',[],false)).toBe('coverage_unknown');expect(videoRoute('live_action',[{...appearance,visibility:'unknown'}],true)).toBe('coverage_unknown');expect(videoRoute('live_action',[],true)).toBe('seedance');
 });
 it('routes illustrated styles in motion to the synthetic provider',()=>{expect(videoRoute('illustrated',[appearance],false)).toBe('seedance');});
 it('applies the probed Seedance limits and keeps xAI combined continuation constraints blocking',()=>{
  expect(SEEDANCE_MODEL.slug).toBe('bytedance/seedance-2.0-fast');expect(VIDEO_CAPABILITY_EVIDENCE.seedance.fallback).toEqual({provider:'xai',slug:'grok-imagine-video-1.5',role:'live_action_person_visible',automatic_failover:false});
  expect(sequentialReadiness('seedance',2,0,4)).toEqual([]);expect(sequentialReadiness('seedance',2,0,4)).not.toContain('seedance_2_5_lite_exact_mapping_unverified');expect(sequentialReadiness('seedance',2,0,3)).toEqual(['seedance_duration_below_minimum']);expect(sequentialReadiness('seedance',10,0,4)).toContain('seedance_reference_image_limit_exceeded');expect(sequentialReadiness('seedance',1,1,8)).toContain('seedance_reference_video_seconds_exceeded');
  expect(sequentialReadiness('xai',8,1)).toEqual(expect.arrayContaining(['xai_animatic_plus_identity_references_incompatible','xai_reference_limit_exceeded','combined_continuation_inputs_unverified']));
 });
 it('declares every unsent Seedance input instead of dropping it',()=>{
  const first=seedanceInputMapping(0,2,4,null);expect(first.sent.map(s=>s.field)).toEqual(['prompt','reference_videos[0]','reference_images[0]','reference_images[1]']);expect(first.not_sent.map(n=>n.input)).toEqual(['terminal_frame']);
  const blocked=seedanceInputMapping(1,1,4,null);expect(blocked.not_sent.map(n=>n.reason)).toContain('predecessor_not_validated');
  const chained=seedanceInputMapping(1,1,4,4);expect(chained.sent.find(s=>s.input==='predecessor_clip')?.field).toBe('reference_videos[1]');expect(chained.limits.reference_videos.seconds_used).toBe(8);
  expect(seedanceEstimateUsd(4,'480p',true)).toBe(0.32);expect(seedanceEstimateUsd(5,'720p',false)).toBe(0.75);
  expect(VideoSegmentDispatchSchema.safeParse({expected_segment_revision_id:id,max_cost_usd:0.5,resolution:'480p',acknowledged_unsent_inputs:['terminal_frame']}).success).toBe(true);
  expect(machineValidateClip({full_decode:true,native_audio:true,duration_delta_ticks:0,generate_audio:true,prompt_forbids_music:true,dialogue_cue_count:0,predecessor_required:false,predecessor_present:false}).continuation_eligible).toBe(true);
 });
 it('preserves canonical dialogue and ordered style/audio constraints in prompts',()=>{
  const text='Do not turn around.';const prompt=flattenVideoPrompt({style_prefix:'Graphite on paper.',narrative_direction:'Hold the tense silence.',reference_legend:[],events:[{title:'Arrival',description:'The door opens.'}],actions:[],dialogue:[{speaker:'Mira',text,voice:'Low and measured',delivery:'Whispered',start_seconds:1,end_seconds:3}],camera:'Slow push.',continuity:'Keep identity.'});
  expect(prompt.startsWith('Graphite on paper.')).toBe(true);expect(prompt).toContain(`Mira: ${JSON.stringify(text)}`);expect(prompt).toContain('1.000–3.000');expect(prompt).toContain('dialogue, sound effects and atmosphere only; no background music');
 });
 it('requires an explicit complete-master coverage review note and paired reference revisions',()=>{
  const input={master_artifact_id:id,master_artifact_revision_id:id,expected_storyboard_revision_id:id,segment_seconds:8,narrative_direction:'Keep the source performance.',coverage_reviewed:true,coverage_review_note:'',coverage:[]};expect(VideoPlanSchema.safeParse(input).success).toBe(false);
  expect(VideoPlanSchema.safeParse({...input,coverage_review_note:'Reviewed complete master including doorway entrances.'}).success).toBe(true);expect(VideoPlanSchema.safeParse({...input,coverage_reviewed:false,coverage:[{...appearance,reference_revision_id:null}]}).success).toBe(false);
 });
});
